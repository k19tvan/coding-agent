import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


class ScanTests(unittest.TestCase):
    def test_review_checksum_is_pinned_to_its_original_file_and_rule(self):
        from hashlib import sha256
        from scan import fingerprint

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root / "scan.py"
            shutil.copy(Path(__file__).with_name("scan.py"), script)
            target = root / "review" / "initial-state.json"
            target.parent.mkdir()
            digest = sha256(b"example file contents").hexdigest()
            target.write_text(json.dumps({"sqlparse/tokens.py": digest}))
            finding = dict(File="review/initial-state.json", StartLine=1, EndLine=1,
                           RuleID="generic-api-key")
            key = fingerprint(root, finding)
            manifest = root / "fixtures.json"
            manifest.write_text(json.dumps([key]))

            def scan_checkout(expected):
                result = subprocess.run([sys.executable, script], cwd=root,
                                        text=True, capture_output=True)
                self.assertEqual(result.returncode, int(expected > 0), result.stdout)
                self.assertIn(f"unexpected findings {expected}", result.stdout)
                self.assertNotIn(digest, result.stdout + result.stderr)

            scan_checkout(0)
            shutil.copy(target, target.with_name("copy.json"))
            scan_checkout(1)
            manifest.write_text(json.dumps([[key[0], key[1], "github-pat"]]))
            scan_checkout(2)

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
