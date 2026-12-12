"""Audit explicit web decisions and outgoing model calls without retaining content."""
from contextlib import contextmanager
import hashlib
import os
import sys
from urllib.parse import urlsplit
from uuid import uuid4

from .audit_logger import AuditLogger, redact_payload


@contextmanager
def audited_action(action, *, requester, scope, payload, approver, run_id=None, audit=None):
    journal = audit or AuditLogger()
    fields = dict(run_id=run_id or uuid4().hex, action_type=action, payload=payload,
                  requester=requester, scope=scope, approver=approver,
                  user_decision=("configured" if approver == "provider-config" else
                                 "approve" if approver else "reject"))
    if not approver:
        journal.append(**fields, executed_status="denied")
        raise PermissionError(f"Approval required for {action}")
    journal.append(**fields, executed_status="started")
    try:
        yield
    except BaseException:
        journal.append(**fields, executed_status="failed")
        raise
    journal.append(**fields, executed_status="succeeded")


@contextmanager
def model_transfer(request, model: str, action: str):
    """A strict host requires a fresh operator decision for every outbound POST."""
    url = urlsplit(request.full_url)
    body = request.data or b""
    scope = f"{url.scheme}://{url.hostname}:{url.port or (443 if url.scheme == 'https' else 80)}"
    payload = {"model": model, "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()}
    mode = os.getenv("AGENT_MODEL_APPROVAL", "configured")
    approver = None
    if mode == "configured":
        # Compatibility mode records the configured provider, not human consent.
        approver = "provider-config"
    elif mode == "interactive" and sys.stdin.isatty():
        # repr escapes control characters from untrusted model inputs.
        print(f"{action} {scope!r} {payload!r} (may incur charges)", file=sys.stderr)
        print(repr(redact_payload(body.decode("utf-8", errors="replace"))), file=sys.stderr)
        if input("Approve this request [yes/no]? ").strip() == "yes":
            approver = "terminal-operator"
    with audited_action(action, requester="agent", scope=scope, payload=payload, approver=approver):
        yield
