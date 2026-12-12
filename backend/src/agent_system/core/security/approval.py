"""Audit explicit web decisions without retaining patch content."""
from contextlib import contextmanager
from uuid import uuid4

from .audit_logger import AuditLogger


@contextmanager
def audited_action(action, *, requester, scope, payload, approver, run_id=None, audit=None):
    journal = audit or AuditLogger()
    fields = dict(run_id=run_id or uuid4().hex, action_type=action, payload=payload,
                  requester=requester, scope=scope, approver=approver,
                  user_decision="approve" if approver else "reject")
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
