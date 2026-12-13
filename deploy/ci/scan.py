"""Scan a clean checkout. Only exact SEC-04 fixture lines may match."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


def fingerprint(root, finding):
    path = finding["File"]
    source = (root / path).resolve()
    if not source.is_relative_to(root):
        raise ValueError("Unexpected Gitleaks report path")
    lines = source.read_bytes().split(b"\n")
    content = b"\n".join(lines[finding["StartLine"] - 1:finding["EndLine"]])
    return path, finding["RuleID"], sha256(content).hexdigest()


def main():
    root = Path.cwd()
    fixtures = Path(__file__).with_name("fixtures.json")
    allowed = Counter(tuple(row) for row in json.loads(fixtures.read_text()))
    with TemporaryDirectory() as tmp:
        report = Path(tmp) / "scan.json"
        config = Path(tmp) / "config.toml"
        config.write_text("[extend]\nuseDefault = true\n")
        subprocess.run(["gitleaks", "dir", "--redact=100", "--no-banner",
                        "--ignore-gitleaks-allow", "--gitleaks-ignore-path", tmp,
                        "--config", str(config), "--exit-code", "0",
                        "--report-path", str(report), "."], check=True)
        findings = json.loads(report.read_text())
    failed = 0
    for finding in findings:
        key = fingerprint(root, finding)
        if allowed[key] > 0:
            allowed[key] -= 1
        else:
            print("Unexpected finding", key[0], finding["StartLine"], key[1])
            failed += 1
    print(f"Reviewed fixtures {len(findings) - failed}, unexpected findings {failed}")
    return int(failed > 0)


if __name__ == "__main__":
    sys.exit(main())
