import ast
from pathlib import Path
import unittest


class CompatibilityTests(unittest.TestCase):
    def test_all_sources_parse_as_py310(self):
        root = Path(__file__).resolve().parents[1]
        for folder in ('task_router', 'tests'):
            for path in (root / folder).rglob('*.py'):
                with self.subTest(path=str(path.relative_to(root))):
                    ast.parse(path.read_text(encoding='utf-8'), feature_version=(3, 10))
