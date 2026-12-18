"""Scan a clean checkout. Only exact, reviewed lines may match."""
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
    return sha256(content).hexdigest(), path, finding["RuleID"]


def reviewed_findings(directory):
    fixtures = json.loads((directory / "fixtures.json").read_text())
    allowed = Counter(tuple(row) for row in fixtures)
    # Archived evidence repeats identical hash maps across many cases.
    # Expand only the exact path/line pairs, never a directory or regex.
    groups = json.loads((directory / "review_fixtures.json").read_text())
    for group in groups:
        for path in group["paths"]:
            if not path.startswith("review/") or ".." in Path(path).parts:
                raise ValueError("Invalid review evidence path")
            for digest in group["line_sha256"]:
                key = (digest, path, "generic-api-key")
                if key in allowed:
                    raise ValueError("Duplicate review fixture")
                allowed[key] = 1
    return allowed


def main():
    root = Path.cwd()
    allowed = reviewed_findings(Path(__file__).parent)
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
            print("Unexpected finding", key[1], finding["StartLine"], key[2])
            failed += 1
    print(f"Reviewed fixtures {len(findings) - failed}, unexpected findings {failed}")
    return int(failed > 0)


if __name__ == "__main__":
    sys.exit(main())
