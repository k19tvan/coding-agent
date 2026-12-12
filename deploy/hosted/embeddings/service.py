"""Internal, isolated batch embedding service. No request bodies or tokens in logs."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import BoundedSemaphore
import json
import os
import torch
from sentence_transformers import SentenceTransformer

MODEL = "Qwen/Qwen3-Embedding-0.6B"
if not torch.cuda.is_available():
    raise RuntimeError("GPU not mounted")
torch.cuda.set_per_process_memory_fraction(0.15, 0)
encoder = SentenceTransformer("/models/qwen", local_files_only=True, device="cuda", model_kwargs={"torch_dtype": torch.bfloat16}, trust_remote_code=False)
encoder.max_seq_length = 1024
if encoder.get_embedding_dimension() != 1024:
    raise RuntimeError("Unexpected embedding dimensions")
slots = BoundedSemaphore(1)
print("Ready", MODEL, os.environ["MODEL_REVISION"], "cuda 1024", flush=True)


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, data):
        payload = json.dumps(data, allow_nan=False, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.path == "/health":
            return self.reply(200, {"model": MODEL, "dimensions": 1024, "revision": os.environ["MODEL_REVISION"]})
        self.reply(404, {})

    def do_POST(self):
        if self.path != "/v1/embeddings":
            return self.reply(404, {})
        try:
            self.connection.settimeout(10)
            length = int(self.headers.get("Content-Length", 0))
            if not 0 < length <= 25_000_000:
                return self.reply(413, {})
            body = json.loads(self.rfile.read(length))
            items = body["input"]
            if (body["model"] != MODEL or not isinstance(items, list) or not 1 <= len(items) <= 8
                    or not all(isinstance(item, str) for item in items)):
                return self.reply(400, {})
        except Exception:
            return self.reply(400, {})
        if not slots.acquire(timeout=14):
            return self.reply(503, {})
        try:
            with torch.inference_mode():
                vectors = encoder.encode([item[:32768] for item in items], batch_size=4,
                                         normalize_embeddings=True, show_progress_bar=False)
            output = [{"index": i, "embedding": v.tolist()} for i, v in enumerate(vectors)]
        except Exception as exc:
            print("Embedding failure", type(exc).__name__, flush=True)
            return self.reply(500, {})
        finally:
            slots.release()
        self.reply(200, {"data": output, "model": MODEL})


ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()
