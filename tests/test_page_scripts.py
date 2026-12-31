"""Run the page tests written for Node.js."""
from pathlib import Path
import shutil
import subprocess
import unittest

TESTS = Path(__file__).resolve().parent
STARTED_ELSEWHERE = {'test_i18n.cjs', 'test_ui_regressions.cjs', 'test_attribute_report.cjs'}


class PageScriptTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('node'), 'Node.js is needed for UI regression checks')
    def test_every_script(self):
        for script in sorted(TESTS.glob('test_*.cjs')):
            if script.name not in STARTED_ELSEWHERE:
                with self.subTest(script.name):
                    result = subprocess.run(['node', str(script)], cwd=TESTS.parent, capture_output=True, text=True, encoding='utf8')
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
