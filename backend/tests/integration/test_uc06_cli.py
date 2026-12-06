"""Exercise the UC-06 CLI through the regular OpenAI-compatible HTTP transport."""

import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer
import subprocess
import sys
from threading import Thread


def test_cli_reviews_a_coder_revision_over_http(tmp_path):
    submitted = []

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            submitted.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            verdict = {"verdict": "approve", "findings": []}
            data = json.dumps({"model": "local-review-fixture",
                               "choices": [{"message": {"content": json.dumps(verdict)}}],
                               "usage": {"prompt_tokens": 12, "completion_tokens": 5}}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *args):
            pass

    def write_diff(name, expression):
        path = tmp_path / name
        path.write_text("--- a/cost.py\n+++ b/cost.py\n@@ -1 +1 @@\n-price = total\n"
                        f"+price = {expression}\n", encoding="utf-8")
        return str(path)

    initial = write_diff("initial.diff", "total / 0")
    revision = write_diff("revision.diff", "total / quantity if quantity else 0")
    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "agent_system.subagents.reviewer_agent", "--repo", str(tmp_path),
                 "--diff", initial, "--revised-diff", revision], capture_output=True, text=True,
                timeout=45, env={**os.environ, "LLM_PROVIDER": "openai_compatible", "LLM_API_KEY": "",
                                 "LLM_MODEL": "local-review-fixture",
                                 "LLM_BASE_URL": f"http://127.0.0.1:{server.server_port}/v1",
                                 "NO_PROXY": "127.0.0.1"})
        finally:
            server.shutdown()
            thread.join()
    assert proc.returncode == 0, proc.stderr
    output = json.loads(proc.stdout)
    assert output["status"] == "approved"
    assert [r["verdict"] for r in output["reports"]] == ["request_changes", "approve"]
    assert [path for path, _ in submitted] == ["/v1/chat/completions"] * 2
    assert all(body["response_format"] == {"type": "json_object"} for _, body in submitted)
    assert [s["model"] for s in output["trace"] if s["step"] == "llm_call"] == ["local-review-fixture"] * 2
