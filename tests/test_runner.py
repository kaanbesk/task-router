import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from task_router.route import Candidate
from task_router import runner


def candidate(tool='agy'):
    return Candidate(tool, 'model', 'low', tool, 2, 'plentiful', 'plentiful', True, '')


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(self.tmp.cleanup)
        self.directory = Path(self.tmp.name)
        env = patch.dict(os.environ, TASK_ROUTER_HOME=str(self.directory / 'data'))
        env.start()
        self.addCleanup(env.stop)

    def command(self, tool, write):
        return runner.build_command(candidate(tool), self.directory, write, 30,
                                    self.directory / 'report.md', False, 'task', 'agy', 'codex')

    def test_forbidden_flags_never_present(self):
        for tool in ('agy', 'codex'):
            for write in (False, True):
                command = self.command(tool, write)
                self.assertFalse(any('dangerously' in arg for arg in command))

    def test_readonly_vs_write_flags(self):
        self.assertIn('read-only', self.command('codex', False))
        self.assertIn('workspace-write', self.command('codex', True))
        self.assertNotIn('--mode', self.command('agy', False))
        self.assertIn('accept-edits', self.command('agy', True))
        self.assertIn('--skip-git-repo-check', self.command('codex', False))

    def test_header_has_no_personal_paths(self):
        header = runner.task_header(Path('/project'), False)
        self.assertNotIn('C:/Users', header)
        self.assertNotIn('Python:', header)
        self.assertIn('Do not create, edit or delete files', header)

    def execute(self, report='', stderr='', code=0, tool='agy'):
        def fake(command, **kwargs):
            kwargs['stdout'].write(report if tool == 'agy' else '')
            kwargs['stderr'].write(stderr)
            if tool == 'codex':
                Path(command[command.index('-o') + 1]).write_text(report, encoding='utf-8')
            return subprocess.CompletedProcess(command, code)
        with patch.object(runner, 'is_git_repo', return_value=False), \
                patch.object(runner.subprocess, 'run', side_effect=fake):
            return runner.run(candidate(tool), 'secret task', self.directory, False, 30, 'agy', 'codex')

    def test_run_marks_quota_marker_as_failure(self):
        result = self.execute(stderr='quota exhausted', code=1)
        self.assertIn('quota', result.reason)
        self.assertIn('error marker: quota', runner.mechanical_checks(result, self.directory, None))

    def test_run_empty_report_fails(self):
        self.assertIn('empty report', self.execute().reason)

    def test_report_mentioning_quota_is_not_a_failure(self):
        for tool in ('agy', 'codex'):
            result = self.execute('Successfully implemented quota readers.', 'quota notice', tool=tool)
            self.assertEqual('', result.reason)
            self.assertEqual([], runner.mechanical_checks(result, self.directory, None))

    def test_checks_detect_failed_tests(self):
        result = self.execute('done')
        with patch.object(runner.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1)) as run:
            self.assertEqual(['tests failed (exit 1)'], runner.mechanical_checks(result, self.directory, 'python -c "import sys; sys.exit(1)"'))
            self.assertTrue(run.call_args.kwargs['shell'])

    def test_checks_ok(self):
        result = self.execute('done')
        self.assertEqual([], runner.mechanical_checks(result, self.directory, None))
        self.assertTrue(result.report_path.is_file())

    def test_codex_stdin_and_log_privacy(self):
        self.execute('done', tool='codex')
        self.assertNotIn('secret task', (runner.home() / 'log.jsonl').read_text(encoding='utf-8'))

    def test_timeout(self):
        with patch.object(runner, 'is_git_repo', return_value=False), \
                patch.object(runner.subprocess, 'run', side_effect=subprocess.TimeoutExpired('agy', 30)):
            result = runner.run(candidate(), 'task', self.directory, False, 30, 'agy', None)
        self.assertEqual(124, result.exit_code)

