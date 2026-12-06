import json
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from agent_system.interfaces.server import Handler


def test_rag_endpoint_with_real_agent():
    repo = Path(__file__).resolve().parents[1] / "fixtures/sample_repo"
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()

        def post(**body):
            request = Request(
                f"http://127.0.0.1:{server.server_port}/api/rag/query",
                data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json"},
            )
            with urlopen(request, timeout=20) as response:
                assert response.status == 200
                return json.load(response)

        try:
            answer = post(query="divide", repo_path=str(repo))
            assert answer["grounded"]
            assert any(c["file_path"] == "calculator.py" and c["snippet"] for c in answer["citations"])
            absent = post(query="Ethereum cryptocurrency blockchain", repo_path=str(repo))
            assert absent["insufficient_evidence"] and "không tìm thấy" in absent["answer"].lower()
            stats = next(s for s in absent["trace"] if s["step"] == "rag_index_stats")
            assert stats["indexed_files"] == 0
            with pytest.raises(HTTPError) as error:
                post(query="divide")
            assert error.value.code == 400
        finally:
            server.shutdown()
            worker.join()
