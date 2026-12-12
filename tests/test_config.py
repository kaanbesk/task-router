import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from task_router import config


class ConfigTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1] / '.dev')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, {'TASK_ROUTER_HOME': str(self.root)})
        env.start()
        self.addCleanup(env.stop)

    def test_default_config_has_three_tools_and_defaults(self):
        cfg = config.default_config()
        self.assertEqual(set(cfg['tools']), {'claude', 'agy', 'codex'})
        self.assertEqual(cfg['floors'], {'valuable': 30, 'plentiful': 10})
        self.assertEqual(cfg['review'], 'medium_up')
        self.assertTrue(cfg['tools']['claude']['installed'])
        self.assertEqual((cfg['reset_window_hours'], cfg['reset_min_remaining'], cfg['timeout']), (24, 50, 900))
        cfg['tools']['claude']['strengths'].clear()
        self.assertEqual(config.default_config()['tools']['claude']['strengths'], ['code', 'architecture'])

    def test_save_then_load_roundtrip(self):
        cfg = config.default_config()
        cfg['review'] = 'never'
        self.assertEqual(config.home(), self.root)
        self.assertEqual(config.save(cfg), self.root / 'config.json')
        self.assertEqual(config.load(), cfg)
        self.assertEqual(list(self.root.iterdir()), [self.root / 'config.json'])

    def test_load_missing_returns_none(self):
        self.assertIsNone(config.load())

    def test_load_invalid_raises_config_error(self):
        for content in (b'{bad', b'\xff'):
            with self.subTest(content=content):
                (self.root / 'config.json').write_bytes(content)
                with self.assertRaises(config.ConfigError):
                    config.load()

    def test_agy_group(self):
        self.assertEqual(config.agy_group('gemini-4-neon-medium'), 'gemini')
        self.assertEqual(config.agy_group('claude-opus-5-5-high'), 'claude-gpt')

    def test_save_failure_preserves_existing_config(self):
        config.save({'version': 1})
        with patch('task_router.config.os.replace', side_effect=OSError('write failed')):
            with self.assertRaises(OSError):
                config.save({'version': 2})
        self.assertEqual(config.load(), {'version': 1})
        self.assertEqual(len(list(self.root.iterdir())), 1)
