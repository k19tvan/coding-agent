import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


class ScanTests(unittest.TestCase):
    def test_review_evidence_requires_exact_path_line_and_rule(self):
        from scan import fingerprint, reviewed_findings

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "review" / "initial-state.json"
            target.parent.mkdir()
            line = '"sqlparse/tokens.py": "' + "abcd1234" * 8 + '"'
            target.write_text(line)
            finding = dict(File="review/initial-state.json", StartLine=1, EndLine=1,
                           RuleID="generic-api-key")
            key = fingerprint(root, finding)
            manifest = root / "review_fixtures.json"
            (root / "fixtures.json").write_text("[]")
            group = dict(line_sha256=[key[0]], paths=[key[1]])
            manifest.write_text(json.dumps([group]))
            allowed = reviewed_findings(root)
            self.assertEqual(allowed[key], 1)
            self.assertEqual(allowed[(key[0], "review/copy.json", key[2])], 0)
            self.assertEqual(allowed[(key[0], key[1], "github-pat")], 0)
            target.write_text(line.replace("abcd", "dcba"))
            self.assertEqual(allowed[fingerprint(root, finding)], 0)
            for bad in ([group, group], [dict(group, paths=["review/../app.py"])],
                        [dict(group, paths=["backend/app.py"])]):
                manifest.write_text(json.dumps(bad))
                with self.assertRaises(ValueError):
                    reviewed_findings(root)

    def test_exact_fixture_boundary(self):
        from scan import fingerprint

        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root / "scan.py"
            shutil.copy(Path(__file__).with_name("scan.py"), script)
            (root / "review_fixtures.json").write_text("[]")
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
