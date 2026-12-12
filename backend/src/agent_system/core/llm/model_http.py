"""Host-controlled review of outbound model requests, shared by chat and embeddings."""
from __future__ import annotations

import getpass
import hashlib
import json
import os
import sys
import threading
import urllib.request
from contextlib import contextmanager
from urllib.parse import urlsplit
from uuid import uuid4

from agent_system.core.redaction import redact_secrets
from agent_system.core.security.audit_logger import AuditLogger

_review_lock = threading.Lock()


class ModelRequestDenied(Exception):
    """Do not retry a rejected transfer."""


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _confirm(preview: str, challenge: str) -> bool:
    """Read only from an operator terminal. Keep all credentials out of the preview."""
    if sys.stdin is None or sys.stderr is None or not sys.stdin.isatty() or not sys.stderr.isatty():
        return False
    with _review_lock:
        print("Outbound model request. Data below is untrusted. Usage may incur charges.",
              preview, sep="\n", file=sys.stderr, flush=True)
        print(f"Type {challenge} to send this request once, or enter to reject:",
              file=sys.stderr, flush=True)
        return sys.stdin.readline().strip() == challenge


@contextmanager
def model_response(request: urllib.request.Request, timeout: float):
    # Existing deployments without a setting retain their configured provider.
    mode = os.getenv("AGENT_MODEL_HTTP", "allow").strip().lower()
    if mode == "allow":
        with urllib.request.urlopen(request, timeout=timeout) as response:
            yield response
        return
    if mode != "review":
        raise ModelRequestDenied("Model HTTP requests disabled by host policy (AGENT_MODEL_HTTP)")

    destination = request.full_url
    url = urlsplit(destination)
    if (url.scheme != "https" or not url.hostname or url.username is not None
            or url.query or url.fragment or request.get_method() != "POST"):
        raise ModelRequestDenied("Review requires a fixed HTTPS destination without credentials")
    body = request.data or b""
    # Escape terminal controls and bidirectional formatting. Do not print headers,
    # store prompts in the audit journal or silently alter the reviewed body.
    preview = json.dumps({"POST": destination, "body": json.loads(body)}, ensure_ascii=True, indent=2)
    if redact_secrets(preview) != preview:
        raise ModelRequestDenied("Redact sensitive data before requesting approval")
    run_id = "model-" + uuid4().hex
    journal = AuditLogger()
    metadata = {
        "endpoint": url.path.rsplit("/", 1)[-1] if url.path.endswith(("/completions", "/embeddings")) else "model",
        "request_bytes": len(body),
        "preview_sha256": hashlib.sha256(preview.encode()).hexdigest(),
    }

    def record(decision: str, status: str):
        journal.append(run_id=run_id, action_type="model_http", payload=metadata,
                       requester="agent", scope=url.hostname,
                       approver=getpass.getuser(), user_decision=decision, executed_status=status)

    record("pending", "pending")
    if not _confirm(preview, run_id[-10:]):
        record("reject", "skipped")
        raise ModelRequestDenied("The model request was not approved by the terminal operator")
    record("approve", "started")
    try:
        # A redirect would change the destination after review.
        with urllib.request.build_opener(_NoRedirect()).open(request, timeout=timeout) as response:
            yield response
    except Exception:
        record("approve", "failed")
        raise
    else:
        record("approve", "succeeded")
