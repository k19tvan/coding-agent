import json
import subprocess
import time
from pathlib import Path

root = Path("/workspace/uit/nhom-20")
manifest_file = root / "review/evidence/fresh-ui-20261216/cases.json"
manifest = json.loads(manifest_file.read_text())
originals = [c for c in manifest if c["uc"] == 8 and not c.get("repeat_memory")]
first = originals[0]
folder = root / "review/usecase_08/testcase_repeat-memory"
folder.mkdir(exist_ok=True)
extra = dict(first, id="repeat-memory", case_dir=str(folder), repeat_memory=True)
if not any(c.get("repeat_memory") for c in manifest):
    manifest.append(extra)
    manifest_file.write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
deadline = time.monotonic() + 4 * 3600
while any(not (Path(c["case_dir"]) / "fresh-result.json").exists() for c in originals):
    if time.monotonic() > deadline:
        raise TimeoutError("Original CI cases did not complete.")
    time.sleep(8)
subprocess.run(["node", str(Path(__file__).with_name("run_fresh_browser.cjs")), "8"], check=True)
