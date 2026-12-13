import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


class ScanTests(unittest.TestCase):
    def test_exact_fixture_boundary(self):
        from scan import fingerprint

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root / "scan.py"
            shutil.copy(Path(__file__).with_name("scan.py"), script)
            target = root / "fixture.py"
            line = "token = ghp_" + "abc012DEF" * 4 + "\n"
            target.write_text(line)
            finding = dict(File=target.name, StartLine=1, EndLine=1, RuleID="github-pat")
            allowed = fingerprint(root, finding)
            (root / "fixtures.json").write_text(json.dumps([allowed]))
            for text, expected in ((line, 0), (line * 2, 1), (line.replace("abc", "xyz"), 1)):
                with self.subTest(expected=expected):
                    target.write_text(text)
                    result = subprocess.run([sys.executable, script], cwd=root,
                                            text=True, capture_output=True)
                    self.assertEqual(result.returncode, expected)
                    self.assertIn(f"unexpected findings {expected}", result.stdout)
                    self.assertNotIn("abc012DEF" * 4, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
