import builtins
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from task_router import detect


class DetectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1] / '.dev')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for mocker in (
            patch('task_router.detect.Path.home', return_value=self.root),
            patch('task_router.detect.shutil.which', return_value=None),
            patch.dict(os.environ, {'LOCALAPPDATA': str(self.root / 'local')}),
            patch('tempfile.tempdir', str(self.root)),
        ):
            mocker.start()
            self.addCleanup(mocker.stop)

    def test_detect_none_installed(self):
        result = detect.detect()
        self.assertEqual(result['claude'], {
            'installed': True, 'path': None, 'version': None, 'signed_in': True,
            'models': ['haiku', 'sonnet', 'opus'], 'reset_info': False,
        })
        for tool in ('agy', 'codex'):
            self.assertEqual(result[tool], {
                'installed': False, 'path': None, 'version': None, 'signed_in': None,
                'models': None, 'reset_info': False,
            })

    def test_agy_models_parsed(self):
        def run(command, **kwargs):
            self.assertEqual(list(Path(kwargs['cwd']).iterdir()), [])
            self.assertEqual(kwargs['encoding'], 'utf-8')
            self.assertEqual(kwargs['errors'], 'replace')
            self.assertEqual(kwargs['env']['PYTHONIOENCODING'], 'utf-8')
            self.assertFalse(kwargs.get('shell', False))
            output = {
                '--version': 'agy 1.0\n',
                'models': 'Fetching...\ngemini-4-neon-high\tGemini 4 Neon (High)\n',
                'usage': 'Gemini Models\t5h\t70%\t2026-01-01T05:00:00Z\n',
            }[command[1]]
            return subprocess.CompletedProcess(command, 0, output, '')
        with patch('task_router.detect.find_agy', return_value='agy'), \
                patch('task_router.detect.subprocess.run', side_effect=run):
            result = detect.detect()['agy']
        self.assertEqual(result['models'], ['gemini-4-neon-high'])
        self.assertTrue(result['signed_in'])
        self.assertTrue(result['reset_info'])
        self.assertEqual(result['version'], 'agy 1.0')

    def test_codex_signed_in_by_file_exists_only(self):
        auth = self.root / '.codex' / 'auth.json'
        auth.parent.mkdir()
        auth.write_text('', encoding='utf-8')
        original_open = Path.open

        def guarded_open(path, *args, **kwargs):
            self.assertNotEqual(path, auth, 'Authentication content must never be opened.')
            return original_open(path, *args, **kwargs)

        with patch('task_router.detect.find_codex', return_value='codex'), \
                patch('task_router.detect.subprocess.run', return_value=subprocess.CompletedProcess(['codex'], 0, 'codex 1.0', '')), \
                patch('builtins.open', wraps=builtins.open) as opened, \
                patch('pathlib.Path.open', new=guarded_open):
            result = detect.detect()['codex']
        self.assertTrue(result['signed_in'])
        for call in opened.call_args_list:
            self.assertNotEqual(Path(call.args[0]), auth)

    def test_codex_models_cache_slugs(self):
        folder = self.root / '.codex'
        folder.mkdir()
        cache = folder / 'models_cache.json'
        cache.write_text(json.dumps({'models': [
            {'slug': 'model-a', 'nested': {'id': 'model-b'}},
            {'id': 'model-a'}, {'slug': 3}, {'other': [{'slug': 'model-c'}]},
        ]}), encoding='utf-8')
        with patch('task_router.detect.find_codex', return_value='codex'), \
                patch('task_router.detect.subprocess.run', side_effect=OSError('unavailable')):
            self.assertEqual(detect.detect()['codex']['models'], ['model-a', 'model-b', 'model-c'])
            cache.write_text('bad', encoding='utf-8')
            self.assertIsNone(detect.detect()['codex']['models'])

    def test_suggest_model_prefix(self):
        self.assertEqual(detect.suggest_model('gemini-neon', ['gemini-neon-high', 'gemini-neon']), 'gemini-neon')
        self.assertEqual(detect.suggest_model('gemini-neon-low', ['other', 'gemini-neon-high', 'gemini-neon-medium']), 'gemini-neon-high')
        self.assertEqual(detect.suggest_model('unknown', ['first', 'second']), 'first')
        self.assertEqual(detect.suggest_model('wanted', []), 'wanted')

    def test_find_agy_fallback_and_path_precedence(self):
        fallback = self.root / 'local' / 'agy' / 'bin' / 'agy.exe'
        fallback.parent.mkdir(parents=True)
        fallback.touch()
        self.assertEqual(detect.find_agy(), str(fallback))
        with patch('task_router.detect.shutil.which', return_value='path-agy'):
            self.assertEqual(detect.find_agy(), 'path-agy')

    def test_detect_cli_timeout_does_not_raise(self):
        with patch('task_router.detect.find_agy', return_value='agy'), \
                patch('task_router.detect.find_codex', return_value='codex'), \
                patch('task_router.detect.subprocess.run', side_effect=subprocess.TimeoutExpired(['cli'], 60)):
            result = detect.detect()
        self.assertTrue(result['agy']['installed'])
        self.assertFalse(result['agy']['signed_in'])
        self.assertIsNone(result['agy']['models'])
        self.assertIsNone(result['codex']['version'])
