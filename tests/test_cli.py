import contextlib
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from task_router import cli, config
from task_router.runner import RunResult


def detected(codex=False, agy=False):
    return {name: {'installed': installed, 'path': name if installed else None,
                   'models': None, 'signed_in': installed, 'version': None, 'reset_info': False}
            for name, installed in [('claude', True), ('codex', codex), ('agy', agy)]}


class CliTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        env = patch.dict(os.environ, TASK_ROUTER_HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        for name, value in [('detect', detected()), ('read_quotas', {})]:
            mock = patch.object(cli, name, return_value=value)
            mock.start()
            self.addCleanup(mock.stop)

    def invoke(self, args, stdin='task'):
        output = io.StringIO()
        with patch('sys.stdin', io.StringIO(stdin)), contextlib.redirect_stdout(output), \
                contextlib.redirect_stderr(output):
            code = cli.main(args)
        return code, output.getvalue()

    def route(self, *extra):
        return self.invoke(['route', '--kind', 'code', '--level', 'simple',
                            '--dir', str(self.directory), '--task', '-', *extra])

    def test_route_without_config_exits_3(self):
        code, output = self.route()
        self.assertEqual(3, code)
        self.assertIn('Run /task-router:route-setup first.', output)

    def test_explain_runs_nothing(self):
        config.save(config.default_config())
        with patch.object(cli, 'run') as run:
            code, output = self.route('--explain')
        self.assertEqual(0, code)
        run.assert_not_called()
        self.assertIn('Review:', output)

    def test_route_delegates_to_claude_exit_10(self):
        config.save(config.default_config())
        code, output = self.route()
        self.assertEqual(10, code)
        self.assertIn('DELEGATE tool=claude model=haiku kind=code level=simple', output)

    def test_setup_rejects_uninstalled_tool(self):
        code, _ = self.invoke(['setup', '--answers', '-'], '{"tools":{"codex":{"enabled":true}}}')
        self.assertEqual(2, code)
        self.assertIsNone(config.load())

    def test_setup_writes_config(self):
        code, _ = self.invoke(['setup', '--answers', '-'], '{"tools":{"claude":{"enabled":true}},"review":"never"}')
        self.assertEqual(0, code)
        self.assertEqual('never', config.load()['review'])

    def test_check_no_config_prints_hint(self):
        code, output = self.invoke(['check'])
        self.assertEqual(0, code)
        self.assertIn('route-setup', json.loads(output)['systemMessage'])

    def test_check_reports_vanished_tool_once(self):
        cfg = config.default_config()
        cfg['tools']['codex']['installed'] = True
        config.save(cfg)
        with patch.object(cli, 'installed_tools', return_value={'claude': True, 'agy': False, 'codex': False}):
            self.assertIn('Codex CLI is no longer found', self.invoke(['check'])[1])
            self.assertEqual((0, ''), self.invoke(['check']))

    def test_check_never_raises(self):
        config.save(config.default_config())
        with patch.object(cli, 'installed_tools', side_effect=RuntimeError('unavailable')):
            self.assertEqual(0, self.invoke(['check'])[0])

    def test_setup_validates_enums_and_boolean(self):
        for answers in ({'review': 'bad'}, {'tools': {'claude': {'enabled': 'yes'}}},
                        {'tools': {'claude': {'strengths': ['bad']}}},
                        {'tools': {'claude': {'value': 'bad'}}}):
            self.assertEqual(2, self.invoke(['setup', '--answers', '-'], json.dumps(answers))[0])

    def test_setup_maps_agy_models(self):
        info = detected(agy=True)
        info['agy']['models'] = ['gemini-available']
        with patch.object(cli, 'detect', return_value=info):
            code, output = self.invoke(['setup', '--answers', '-'], '{"tools":{"agy":{"enabled":true}}}')
        self.assertEqual(0, code)
        self.assertIn('gemini-available', output)
        self.assertEqual(['gemini-available'], config.load()['tools']['agy']['models']['simple'])

    def test_route_refreshes_installation(self):
        cfg = config.default_config()
        cfg['tools']['codex'].update(enabled=True, installed=True)
        config.save(cfg)
        with patch.object(cli, 'run') as run:
            code, output = self.route('--explain')
        self.assertEqual(0, code)
        self.assertIn('not installed', output)
        run.assert_not_called()

    def test_review_delegates_readonly(self):
        config.save(config.default_config())
        report = self.directory / 'report.md'
        report.write_text('done', encoding='utf-8')
        code, output = self.invoke(['review', '--kind', 'code', '--level', 'simple',
                                    '--dir', str(self.directory), '--report', str(report), '--worker', 'codex'])
        self.assertEqual(10, code)
        self.assertIn('model=sonnet', output)

    def enable_workers(self, agy=False):
        cfg = config.default_config()
        cfg['tools']['codex'].update(enabled=True, installed=True)
        cfg['tools']['agy'].update(enabled=agy, installed=agy, strengths=['code', 'small'])
        config.save(cfg)
        return detected(codex=True, agy=agy)

    def result(self, tool, code=0, reason='', report='done'):
        return RunResult(tool, 'model', code, reason, report, self.directory / 'report.md',
                         self.directory / 'report.md.log', 'none', 0.1)

    def test_route_summary_and_conditional_review(self):
        info = self.enable_workers()
        with patch.object(cli, 'detect', return_value=info), \
                patch.object(cli, 'run', return_value=self.result('codex')), \
                patch.object(cli, 'mechanical_checks', return_value=[]):
            code, output = self.route()
        self.assertEqual(0, code)
        for text in ('worker=codex', 'tried: codex: ok', 'checks: ok', 'review: no'):
            self.assertIn(text, output)

    def test_route_tries_next_candidate_once(self):
        info = self.enable_workers(agy=True)
        with patch.object(cli, 'detect', return_value=info), \
                patch.object(cli, 'run', side_effect=[self.result('agy', 1, 'exit code 1'),
                                                     self.result('codex')]) as run, \
                patch.object(cli, 'mechanical_checks', return_value=[]):
            code, output = self.route()
        self.assertEqual(0, code)
        self.assertEqual(2, run.call_count)
        self.assertIn('tried: agy: exit code 1; codex: ok', output)

    def test_failed_checks_request_review_without_rerunning_worker(self):
        info = self.enable_workers()
        with patch.object(cli, 'detect', return_value=info), \
                patch.object(cli, 'run', return_value=self.result('codex')) as run, \
                patch.object(cli, 'mechanical_checks', return_value=['tests failed (exit 1)']):
            code, output = self.route()
        self.assertEqual(2, code)
        self.assertEqual(1, run.call_count)
        self.assertIn('review: yes reviewer=claude:sonnet', output)

    def test_show_config_missing_is_success(self):
        self.assertEqual((0, 'No setup saved yet.\n'), self.invoke(['show-config']))

    def test_check_new_tool_reports_once(self):
        config.save(config.default_config())
        with patch.object(cli, 'installed_tools', return_value={'claude': True, 'agy': False, 'codex': True}):
            self.assertIn('is now available', self.invoke(['check'])[1])
            self.assertEqual((0, ''), self.invoke(['check']))

    def test_check_does_not_run_full_detection(self):
        # Session start must stay fast: no model listing, no usage reading.
        cfg = config.default_config()
        config.save(cfg)
        with patch.object(cli, 'detect', side_effect=AssertionError('full detection at session start')),                 patch.object(cli, 'installed_tools', return_value={'claude': True, 'agy': False, 'codex': False}):
            self.assertEqual((0, ''), self.invoke(['check']))

    def test_check_prints_one_json_object(self):
        cfg = config.default_config()
        cfg['tools']['codex']['installed'] = True
        config.save(cfg)
        with patch.object(cli, 'installed_tools', return_value={'claude': True, 'agy': True, 'codex': False}):
            code, output = self.invoke(['check'])
        self.assertEqual(0, code)
        message = json.loads(output)['systemMessage']
        self.assertIn('Codex CLI is no longer found', message)
        self.assertIn('Antigravity CLI is now available', message)

    def test_setup_invalid_json(self):
        self.assertEqual(2, self.invoke(['setup', '--answers', '-'], '{')[0])

