import copy
from datetime import datetime, timedelta, timezone
import unittest

from task_router.config import default_config
from task_router.quota import Quota
from task_router.route import Task, decide, explain, next_level

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


class RoutingTests(unittest.TestCase):
    def setUp(self):
        self.cfg = default_config()
        self.quotas = {
            'claude': Quota('claude', None, None),
            'codex': Quota('codex', 80, None),
            'agy:gemini': Quota('agy:gemini', 80, None),
            'agy:claude-gpt': Quota('agy:claude-gpt', 80, None),
        }

    def enable(self, tool, strengths=None, value=None):
        record = self.cfg['tools'][tool]
        record.update(enabled=True, installed=True)
        if strengths is not None:
            record['strengths'] = strengths
        if value is not None:
            record['value'] = value

    def candidate(self, decision, tool):
        return next(c for c in decision.candidates if c.tool == tool)

    def test_valuable_claude_gets_code_when_best_fit(self):
        self.enable('codex', ['writing'])
        result = decide(Task('code', 'medium'), self.cfg, self.quotas, NOW)
        self.assertEqual(result.worker.tool, 'claude')
        self.assertIn('not a strength', self.candidate(result, 'codex').reason)

    def test_simple_task_not_given_to_valuable(self):
        self.enable('codex', ['code'])
        result = decide(Task('code', 'simple'), self.cfg, self.quotas, NOW)
        self.assertEqual(result.worker.tool, 'codex')
        self.assertIn('plentiful option exists', self.candidate(result, 'claude').reason)

    def test_valuable_used_when_plentiful_below_floor(self):
        self.enable('codex')
        self.quotas['codex'] = Quota('codex', 5, None)
        result = decide(Task('code', 'simple'), self.cfg, self.quotas, NOW)
        self.assertEqual(result.worker.tool, 'claude')
        self.assertIn('below floor 5% < 10%', self.candidate(result, 'codex').reason)

    def test_reset_relax_makes_valuable_plentiful(self):
        self.enable('codex', ['code', 'small'], 'valuable')
        self.enable('agy', ['small'])
        self.quotas['codex'] = Quota('codex', 80, NOW + timedelta(hours=3))
        result = decide(Task('code', 'simple'), self.cfg, self.quotas, NOW)
        self.assertEqual(result.worker.tool, 'codex')
        self.assertEqual(result.worker.effective_value, 'plentiful')
        self.assertIn('resets in 3h, used freely', result.worker.reason)

    def test_reset_never_relaxes_fit(self):
        self.enable('codex', ['writing'], 'valuable')
        self.enable('agy', ['code'])
        self.quotas['codex'] = Quota('codex', 80, NOW + timedelta(hours=3))
        result = decide(Task('code', 'medium'), self.cfg, self.quotas, NOW)
        self.assertEqual(result.worker.tool, 'agy')
        self.assertFalse(self.candidate(result, 'codex').eligible)
        self.assertIn('not a strength', self.candidate(result, 'codex').reason)

    def test_work_never_waits_when_only_strong_tool_is_below_floor(self):
        # Only agy lists research and it is below floor: another tool must take it.
        self.enable('agy', ['research'])
        self.enable('codex', ['code'])
        self.quotas['agy:claude-gpt'] = Quota('agy:claude-gpt', 0, None)
        self.quotas['agy:gemini'] = Quota('agy:gemini', 1, None)
        result = decide(Task('research', 'medium'), self.cfg, self.quotas, NOW)
        self.assertIsNotNone(result.worker)
        self.assertEqual(result.worker.tool, 'codex')
        self.assertIn('no available tool lists this strength', result.worker.reason)
        self.assertIn('below floor', self.candidate(result, 'agy').reason)

    def test_explain_says_when_nothing_is_available(self):
        self.cfg['tools']['claude']['enabled'] = False
        result = decide(Task('code', 'medium'), self.cfg, self.quotas, NOW)
        self.assertIsNone(result.worker)
        self.assertIn('No tool is available for this task.', explain(result))

    def test_only_claude_installed_routes_everything_to_claude(self):
        self.cfg['tools']['claude']['installed'] = False
        for kind in ('code', 'research', 'writing', 'visual', 'architecture'):
            for level, model in (('simple', 'haiku'), ('medium', 'sonnet'), ('high', 'opus'), ('long', 'sonnet')):
                with self.subTest(kind=kind, level=level):
                    result = decide(Task(kind, level), self.cfg, self.quotas, NOW)
                    self.assertEqual((result.worker.tool, result.worker.model), ('claude', model))
                    self.assertTrue(result.worker.reason)
                    if kind not in ('code', 'architecture'):
                        self.assertIn('no tool lists this strength', explain(result))

    def test_uninstalled_tool_skipped(self):
        self.enable('codex')
        self.cfg['tools']['codex']['installed'] = False
        result = decide(Task('code', 'medium'), self.cfg, self.quotas, NOW)
        self.assertEqual(result.worker.tool, 'claude')
        self.assertEqual(self.candidate(result, 'codex').reason, 'not installed')

    def test_agy_falls_to_gemini_when_claude_gpt_group_low(self):
        self.enable('agy', ['code'])
        self.quotas['agy:claude-gpt'] = Quota('agy:claude-gpt', 0, None)
        result = decide(Task('code', 'medium'), self.cfg, self.quotas, NOW)
        self.assertEqual((result.worker.tool, result.worker.model, result.worker.quota_key),
                         ('agy', 'gemini-4-neon-medium', 'agy:gemini'))
        self.assertIn('plentiful', result.worker.reason)

    def test_visual_uses_visual_models(self):
        self.enable('agy')
        result = decide(Task('visual', 'simple'), self.cfg, self.quotas, NOW)
        self.assertEqual((result.worker.tool, result.worker.model), ('agy', 'gemini-4-carbon-low'))
        self.assertIn('strength', result.worker.reason)

    def test_reviewer_is_one_level_up_and_different_tool(self):
        self.enable('codex')
        result = decide(Task('code', 'medium'), self.cfg, self.quotas, NOW)
        self.assertEqual((result.worker.tool, result.worker.model), ('codex', 'gpt-6.1-sol'))
        self.assertEqual((result.reviewer.tool, result.reviewer.model), ('claude', 'opus'))
        reviewed = decide(Task('code', 'high'), self.cfg, self.quotas, NOW, exclude_tool='codex')
        self.assertIn('same tool as worker', self.candidate(reviewed, 'codex').reason)

    def test_review_policy_medium_up_simple_is_if_checks_fail(self):
        result = decide(Task('code', 'simple'), self.cfg, self.quotas, NOW)
        self.assertEqual(result.review, 'if_checks_fail')
        self.assertEqual(result.reviewer.model, 'sonnet')

    def test_no_candidate_returns_none(self):
        self.cfg['tools']['claude']['enabled'] = False
        result = decide(Task('code', 'medium'), self.cfg, self.quotas, NOW)
        self.assertIsNone(result.worker)
        self.assertIsNone(result.reviewer)
        self.assertTrue(all(c.reason == 'disabled' for c in result.candidates))

    def test_explain_lists_every_candidate(self):
        result = decide(Task('code', 'medium'), self.cfg, self.quotas, NOW)
        output = explain(result)
        self.assertEqual(len(output.splitlines()), 4)
        for candidate in result.candidates:
            self.assertIn(f'{candidate.tool} {candidate.model or "-"}', output)
            self.assertIn(candidate.reason, output)
        self.assertIn('✓ claude sonnet —', output)
        self.assertIn('✗', output)
        self.assertIn('Review: yes', output)
        self.assertIn('unknown', output)

    def test_agy_both_groups_below_floor(self):
        self.enable('agy', ['code'])
        for key in ('agy:gemini', 'agy:claude-gpt'):
            self.quotas[key] = Quota(key, 0, None)
        result = decide(Task('code', 'medium'), self.cfg, self.quotas, NOW)
        agy = self.candidate(result, 'agy')
        self.assertEqual(result.worker.tool, 'claude')
        self.assertEqual(agy.model, 'claude-sonnet-5-5-medium')
        self.assertIn('below floor 0% < 10%', agy.reason)

    def test_reset_boundaries(self):
        self.enable('codex', ['code'], 'valuable')
        for hours, remaining, expected in ((24, 50, 'plentiful'), (25, 80, 'valuable'),
                                           (-1, 80, 'valuable'), (3, 49, 'valuable')):
            with self.subTest(hours=hours, remaining=remaining):
                self.quotas['codex'] = Quota('codex', remaining, NOW + timedelta(hours=hours))
                result = decide(Task('code', 'medium'), self.cfg, self.quotas, NOW)
                self.assertEqual(self.candidate(result, 'codex').effective_value, expected)

    def test_floor_boundary_and_unknown(self):
        self.enable('codex', ['code'])
        for remaining, tool in ((10, 'codex'), (9, 'claude'), (None, 'codex')):
            with self.subTest(remaining=remaining):
                self.quotas['codex'] = Quota('codex', remaining, None)
                self.assertEqual(decide(Task('code', 'medium'), self.cfg, self.quotas, NOW).worker.tool, tool)

    def test_tool_order_and_fit_order(self):
        self.enable('agy', ['code'])
        self.enable('codex', ['code'])
        result = decide(Task('code', 'medium'), self.cfg, self.quotas, NOW)
        self.assertEqual([c.tool for c in result.candidates if c.eligible], ['agy', 'codex', 'claude'])
        self.cfg['tools']['codex']['strengths'].append('small')
        result = decide(Task('code', 'simple'), self.cfg, self.quotas, NOW)
        self.assertEqual(result.worker.tool, 'codex')
        self.assertEqual(result.worker.fit, 3)

    def test_review_policies_and_next_level(self):
        for policy, level, expected in (('always', 'simple', 'yes'), ('medium_up', 'high', 'yes'),
                                         ('on_failure', 'high', 'if_checks_fail'), ('never', 'high', 'no')):
            with self.subTest(policy=policy):
                self.cfg['review'] = policy
                result = decide(Task('code', level), self.cfg, self.quotas, NOW)
                self.assertEqual(result.review, expected)
                self.assertEqual(result.reviewer is None, expected == 'no')
        self.assertEqual([next_level(level) for level in ('simple', 'medium', 'high', 'long')],
                         ['medium', 'high', 'high', 'high'])

    def test_decide_does_not_mutate_inputs(self):
        self.enable('agy')
        self.enable('codex')
        original = copy.deepcopy((self.cfg, self.quotas))
        decide(Task('code', 'simple'), self.cfg, self.quotas, NOW)
        self.assertEqual((self.cfg, self.quotas), original)
