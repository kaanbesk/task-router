from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from task_router.quota import (
    Quota, effective_remaining, parse_agy_usage, parse_codex_events,
    read_codex_quota, read_quotas,
)

NOW = datetime(2026, 1, 1, tzinfo=timezone.utc)


def event(used, reset, timestamp=None):
    record = {'payload': {'rate_limits': {'primary': {'used_percent': used, 'resets_at': reset}}}}
    if timestamp is not None:
        record['timestamp'] = timestamp
    return json.dumps(record)


class QuotaTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1] / '.dev')
        self.addCleanup(temporary.cleanup)
        temporary_root = patch('tempfile.tempdir', temporary.name)
        temporary_root.start()
        self.addCleanup(temporary_root.stop)

    def test_agy_parse_min_and_reset(self):
        quotas = parse_agy_usage(
            'Fetching usage...\n'
            'Gemini Models\t5h\t1%\t2026-01-01T05:00:00Z\n'
            'Gemini Models\tweek\t100%\t2026-01-08T00:00:00Z\n'
            'Gemini Models\tother\tdisabled\t-\n'
            'Claude and GPT models\t5h\t80%\t2026-01-01T07:00:00+02:00\n'
            'Claude and GPT models\tweek\t20%\t2026-01-08T00:00:00Z\n')
        self.assertEqual(quotas['agy:gemini'], Quota('agy:gemini', 1, NOW + timedelta(hours=5)))
        self.assertEqual(quotas['agy:claude-gpt'], Quota('agy:claude-gpt', 20, NOW + timedelta(days=7)))
        self.assertEqual(parse_agy_usage('Gemini Models\t5h\t80%\t2026-01-01T07:00:00+02:00')['agy:gemini'].resets_at,
                         NOW + timedelta(hours=5))

    def test_agy_parse_garbage_returns_none_values(self):
        for text in ('garbage', 'Gemini Models\t5h\tdisabled\t-',
                     'Gemini Models\t5h\t101%\tbad'):
            with self.subTest(text=text):
                self.assertEqual(parse_agy_usage(text), {
                    'agy:gemini': Quota('agy:gemini', None, None),
                    'agy:claude-gpt': Quota('agy:claude-gpt', None, None),
                })

    def test_codex_parse_newest_event(self):
        reset = (NOW + timedelta(hours=5)).timestamp()
        latest = json.dumps({'timestamp': '2026-01-01T02:00:00Z', 'payload': {'rate_limits': {
            'primary': {'used_percent': 20, 'resets_at': reset},
            'secondary': {'used_percent': 70, 'resets_at': reset + 100},
        }}})
        result = parse_codex_events([latest, 'bad json', event(99, reset, '2026-01-01T01:00:00Z')], NOW)
        self.assertEqual(result, Quota('codex', 30, NOW + timedelta(hours=5, seconds=100)))

    def test_codex_events_without_timestamps_use_order(self):
        reset = (NOW + timedelta(hours=1)).timestamp()
        self.assertEqual(parse_codex_events([event(90, reset), event(10, reset)], NOW).remaining, 90)

    def test_codex_stale_window_counts_as_reset(self):
        reset = (NOW - timedelta(seconds=1)).timestamp()
        self.assertEqual(parse_codex_events([event(99, reset)], NOW),
                         Quota('codex', 100, NOW - timedelta(seconds=1)))

    def test_codex_no_events_unknown(self):
        for lines in ([], ['bad', '{}', 'null'],
                      ['{"payload":{"rate_limits":{"primary":{"used_percent":"bad"}}}}']):
            with self.subTest(lines=lines):
                self.assertEqual(parse_codex_events(lines, NOW), Quota('codex', None, None))
        self.assertEqual(effective_remaining(Quota('codex', None, None)), 50)
        self.assertEqual(effective_remaining(Quota('codex', 0, None)), 0)

    def test_read_quotas_agy_timeout_is_unknown(self):
        with patch('task_router.quota.subprocess.run', side_effect=subprocess.TimeoutExpired(['agy'], 60)), \
                patch('task_router.quota.read_codex_quota', return_value=Quota('codex', None, None)):
            result = read_quotas('agy', NOW)
        self.assertEqual(set(result), {'claude', 'codex', 'agy:gemini', 'agy:claude-gpt'})
        self.assertTrue(all(q.remaining is None for q in result.values()))

    def test_read_quotas_garbage_and_nonzero_are_unknown(self):
        for code in (0, 1):
            with self.subTest(code=code), \
                    patch('task_router.quota.subprocess.run', return_value=subprocess.CompletedProcess(['agy'], code, 'garbage', '')), \
                    patch('task_router.quota.read_codex_quota', return_value=Quota('codex', None, None)):
                self.assertIsNone(read_quotas('agy', NOW)['agy:gemini'].remaining)

    def test_quota_query_runs_in_empty_directory_with_utf8(self):
        def run(command, **kwargs):
            self.assertEqual(command, ['agy', 'usage'])
            self.assertEqual(list(Path(kwargs['cwd']).iterdir()), [])
            self.assertEqual(kwargs['timeout'], 60)
            self.assertEqual((kwargs['encoding'], kwargs['errors']), ('utf-8', 'replace'))
            self.assertEqual(kwargs['env']['PYTHONIOENCODING'], 'utf-8')
            self.assertFalse(kwargs.get('shell', False))
            return subprocess.CompletedProcess(command, 0, 'Gemini Models\t5h\t70%\t-', '')
        with patch('task_router.quota.subprocess.run', side_effect=run), \
                patch('task_router.quota.read_codex_quota', return_value=Quota('codex', 40, None)):
            self.assertEqual(read_quotas('agy', NOW)['agy:gemini'].remaining, 70)

    def test_read_codex_quota_newest_file_with_hit_and_cutoff(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1] / '.dev') as directory:
            root = Path(directory)
            sessions = root / '.codex' / 'sessions' / 'nested'
            sessions.mkdir(parents=True)
            reset = (NOW + timedelta(hours=1)).timestamp()
            for name, content, age in (
                ('empty.jsonl', '{}\n', 0),
                ('new.jsonl', event(30, reset), 1),
                ('old.jsonl', event(90, reset), 2),
                ('expired.jsonl', event(99, reset), 4 * 86400),
            ):
                path = sessions / name
                path.write_text(content, encoding='utf-8')
                os.utime(path, (NOW.timestamp() - age, NOW.timestamp() - age))
            with patch('task_router.quota.Path.home', return_value=root):
                self.assertEqual(read_codex_quota(NOW).remaining, 70)
                (sessions / 'new.jsonl').unlink()
                (sessions / 'old.jsonl').unlink()
                self.assertIsNone(read_codex_quota(NOW).remaining)
