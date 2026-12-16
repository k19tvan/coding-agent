"""Verify published artifacts and verbatim UI evidence without calling the model."""
import binascii
import hashlib
import json
import re
import struct
import zlib
from pathlib import Path
from urllib.parse import unquote

root = Path("/workspace/uit/nhom-20")
review = root / "review"
evidence = review / "evidence/fresh-ui-20261216"
published = json.loads((evidence / "published-cases.json").read_text())
manifest = json.loads((evidence / "cases.json").read_text())
errors = []
checked_images = set()


def require(condition, message):
    if not condition:
        errors.append(str(message))


def check_image(path):
    if path in checked_images:
        return
    checked_images.add(path)
    if not path.exists():
        errors.append(f"Missing image: {path}")
        return
    try:
        data = path.read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n", "PNG signature"
        offset, compressed, ended = 8, [], False
        while offset < len(data):
            length = struct.unpack(">I", data[offset:offset + 4])[0]
            kind = data[offset + 4:offset + 8]
            payload = data[offset + 8:offset + 8 + length]
            crc = struct.unpack(">I", data[offset + 8 + length:offset + 12 + length])[0]
            assert binascii.crc32(kind + payload) & 0xFFFFFFFF == crc, "PNG CRC"
            if kind == b"IHDR":
                width, height = struct.unpack(">II", payload[:8])
                assert width >= 320 and height >= 200, "Image too small"
            if kind == b"IDAT":
                compressed.append(payload)
            offset += 12 + length
            if kind == b"IEND":
                ended = True
                break
        assert ended and offset == len(data), "Truncated PNG"
        assert len(set(zlib.decompress(b"".join(compressed)))) > 5, "Blank image"
    except (AssertionError, ValueError, struct.error, zlib.error) as error:
        errors.append(f"Invalid image {path}: {error}")


def check_links(path):
    text = path.read_text()
    text = re.sub(r"(?ms)^(`{3,})[^\n]*\n.*?^\1\s*$", "", text)
    for destination in re.findall(r"!?\[[^\]\n]*\]\(([^)\n]+)\)", text):
        destination = destination.strip().split(" \"", 1)[0].strip("<>")
        if not destination or re.match(r"^(?:https?|mailto|data):", destination) or destination.startswith("#"):
            continue
        target = unquote(destination.split("#", 1)[0].split("?", 1)[0])
        if target:
            require((path.parent / target).exists(), f"Broken link {path}: {destination}")


expected_counts = {1: 20, 2: 15, 3: 12, 4: 8, 5: 11, 6: 22, 7: 5, 8: 10, 9: 5, 10: 5, 11: 21}
source_checks = 0
allowed_marker_changes = set()
for uc, count in expected_counts.items():
    cases = [row for row in published if row["uc"] == uc]
    require(len(cases) == count, f"UC{uc}: expected {count}, got {len(cases)}")
    check_image(review / f"usecase_{uc:02}/overview.png")
    for row in cases:
        folder = Path(row["folder"])
        require(re.fullmatch(r"testcase_\d{2}", folder.name), f"Noncanonical case: {folder}")
        for filename in ("readme.md", "behaviour.md"):
            file = folder / filename
            require(file.exists() and file.stat().st_size > 100, f"Missing/empty {file}")
            if file.exists():
                check_links(file)
        raw_file = folder / "fresh-result.json"
        initial_file = folder / "initial-state.json"
        if initial_file.exists():
            initial = json.loads(initial_file.read_text())
            for name, digest in initial["files_sha256"].items():
                source_path = Path(initial["repo_path"]) / name
                require(source_path.exists(), f"Initial source removed: {source_path}")
                if not source_path.exists():
                    continue
                contents = source_path.read_bytes()
                if hashlib.sha256(contents).hexdigest() != digest:
                    suffix = b'\n\ndef khoi_refresh_marker():\n    return "KHOI_REFRESH_SENTINEL"\n'
                    intentional = (
                        name == "sqlparse/__init__.py"
                        and contents.endswith(suffix)
                        and hashlib.sha256(contents[:-len(suffix)]).hexdigest() == digest
                    )
                    require(intentional, f"Original fixture unexpectedly changed: {source_path}")
                    if intentional:
                        allowed_marker_changes.add(str(source_path))
                source_checks += 1
        if raw_file.exists():
            raw = json.loads(raw_file.read_text())
            readme = (folder / "readme.md").read_text()
            behaviour = (folder / "behaviour.md").read_text()
            for message in raw["messages"]:
                require(message in readme, f"Input not verbatim: {folder}")
            for response in raw["displayed"]:
                require(response in behaviour, f"Displayed response not verbatim: {folder}")
            require(raw["model"]["llm"] == {
                "provider": "openai_compatible", "model": "gemma-4-26b", "is_offline": False,
            }, f"Wrong model: {folder}")
        if row["status"] in {"Chưa đạt", "Bị chặn"}:
            check_image(folder / "01-chat.png")
            check_image(folder / "02-result.png")
        for image in folder.glob("*.png"):
            check_image(image)

for filename in ("model-before.json", "model-after.json"):
    model = json.loads((evidence / filename).read_text())
    llm = model.get("llm", model.get("info", {}).get("llm", {}))
    require(llm.get("model") == "gemma-4-26b" and llm.get("is_offline") is False,
            f"Model proof invalid: {filename}")

for filename in ("readme.md", "coverage.md"):
    check_links(review / filename)
for uc in expected_counts:
    check_links(review / f"usecase_{uc:02}/overview.md")

bug = review / "usecase_03/testcase_08"
raw = json.loads((bug / "fresh-result.json").read_text())
source = root / raw["case"]["source"]
require(raw["messages"][0] == "/issue " + source.read_text(), "bug008 issue not complete/verbatim")
require((bug / "sandbox.diff").exists(), "Missing bug008 actual diff")
grade = json.loads((bug / "hidden-grade.json").read_text())
require(bool(grade.get("processes")), "Missing bug008 test subprocess evidence")

credential_pattern = re.compile(r"sk-uit-[A-Za-z0-9]{20,}")
for folder in [evidence, review / "evidence/fresh-live-supplemental"]:
    for path in folder.rglob("*"):
        if path.is_file() and path.suffix in {".json", ".md", ".log", ".py", ".cjs"}:
            require(not credential_pattern.search(path.read_text(errors="replace")), f"Credential found: {path}")

result = {
    "published_cases": len(published),
    "ui_cases": len(manifest) + 1,
    "validated_images": len(checked_images),
    "source_file_hash_checks": source_checks,
    "intentional_after_edit_files": sorted(allowed_marker_changes),
    "bug008_issue_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
    "errors": errors,
}
(evidence / "artifact-validation.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
print(json.dumps(result, ensure_ascii=False, indent=2))
raise SystemExit(bool(errors))
