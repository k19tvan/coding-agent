import json
import subprocess
import time
from pathlib import Path

root = Path("/workspace/uit/nhom-20")
manifest = json.loads((root / "review/evidence/fresh-ui-20261216/cases.json").read_text())
others = [c for c in manifest if not (c["uc"] == 1 and c["id"] == "uc01-case-01")]
deadline = time.monotonic() + 4 * 3600
while any(not (Path(c["case_dir"]) / "fresh-result.json").exists() for c in others):
    if time.monotonic() > deadline:
        raise TimeoutError("Main UI cases did not finish; never-submitted retry not started.")
    time.sleep(10)
time.sleep(3)
subprocess.run(["node", str(Path(__file__).with_name("run_fresh_browser.cjs")), "1"], check=True)
