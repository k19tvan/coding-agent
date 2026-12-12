"""Checkpointable approval node and tool workflow.

Approval and execution are separate nodes. Resume with Command(resume=...) and
the same thread_id/checkpointer, never by submitting the original input again.
Rejection switches the run to read-only: no automatic retry or alternative
mutation is allowed. The fallback is a side-effect-free skipped result.
"""

from __future__ import annotations

from typing import Any, Callable, Literal, TypedDict
from uuid import uuid4

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.errors import GraphBubbleUp
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from agent_system.core.security.audit_logger import AuditLogger, redact_payload
from agent_system.core.security.fingerprint import compute_action_fingerprint
from agent_system.core.security.policy import Action, PolicyDecision, RiskLevel, SecurityPolicy


class ApprovalRequest(BaseModel):
    request_id: str
    run_id: str
    action_type: str
    tool_name: str
    payload: dict[str, Any]
    reason: str
    allowed_decisions: list[str] = Field(default_factory=lambda: ["approve", "reject", "edit"])
    thread_id: str | None = None


class ApprovalDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    decision: Literal["approve", "reject", "edit"]
    request_id: str | None = None
    payload: dict[str, Any] | None = None
    approver: str | None = None

    @model_validator(mode="after")
    def check_edit(self) -> ApprovalDecision:
        if (self.decision == "edit") != (self.payload is not None):
            raise ValueError("Only an edit decision must include a complete replacement payload")
        return self


class ApprovalRequired(RuntimeError):
    """A standalone call cannot resume; use a graph with a checkpointer instead."""

    def __init__(self, request: dict[str, Any]) -> None:
        self.request = request
        super().__init__("Approval required. Invoke a checkpointed tool graph and resume the same thread.")


class SecurityState(TypedDict, total=False):
    action: dict[str, Any]
    run_id: str
    thread_id: str
    request_id: str
    approver: str
    requester: str
    approved_action: dict[str, Any] | None
    user_decision: str
    user_modifications: dict[str, Any] | None
    error: str
    result: Any
    classification: dict[str, Any]
    needs_approval: bool


class HITLGate:
    def __init__(self, policy: SecurityPolicy, audit_logger: AuditLogger | None = None,
                 normalize_action: Callable[[Action], Action] | None = None) -> None:
        self.policy = policy
        self.audit = audit_logger if audit_logger is not None else AuditLogger()
        self.normalize_action = normalize_action or (lambda action: action)
        self._rejected_fingerprints: dict[str, set[str]] = {}

    def get_rejected_fingerprints(self, run_id: str) -> set[str]:
        fps = set(self._rejected_fingerprints.get(run_id, set()))
        if self.audit:
            for r in self.audit.get_rejected_records(run_id):
                action_type = r.get("action_type", "")
                payload = r.get("payload", {})
                if action_type:
                    fp = compute_action_fingerprint(
                        Action(action_type=action_type, payload=payload),
                        self.policy.workspace_root
                    )
                    if fp:
                        fps.add(fp)
        return fps

    def record_rejected_fingerprint(self, run_id: str, fingerprint: str) -> None:
        if not run_id or not fingerprint:
            return
        if run_id not in self._rejected_fingerprints:
            self._rejected_fingerprints[run_id] = set()
        self._rejected_fingerprints[run_id].add(fingerprint)

    def _record(self, state: SecurityState, event: str, decision: str, status: str,
                modifications: dict[str, Any] | None = None,
                approver: str | None = None,
                thread_id: str | None = None) -> None:
        effective = state.get("approved_action") if event.startswith("execution") else None
        action = Action.model_validate(effective or state["action"])
        self.audit.append(
            run_id=state["run_id"], action_type=action.action_type,
            payload={**action.payload, "tool_name": action.tool_name},
            requester=state.get("requester") or "agent",
            scope=str(self.policy.workspace_root),
            user_decision=decision, user_modifications=modifications,
            executed_status=status, event_id=f"{state['request_id']}:{event}",
            approver=approver or state.get("approver"),
            thread_id=thread_id or state.get("thread_id"),
        )

    def _stop(self, state: SecurityState, decision: str, reason: str,
              modifications: dict[str, Any] | None = None,
              approver: str | None = None,
              thread_id: str | None = None) -> dict[str, Any]:
        status = "prohibited" if decision == "prohibited" else "skipped"
        self._record(state, "decision", decision, status, modifications, approver=approver, thread_id=thread_id)
        return {"approved_action": None, "user_decision": decision,
                "user_modifications": modifications, "error": reason, "needs_approval": False}

    def __call__(self, state: SecurityState) -> dict[str, Any]:
        """LangGraph approval node: hard deny -> read-only latch -> interrupt."""
        run_id = state.get("run_id", "")
        thread_id = state.get("thread_id")
        action = Action.model_validate(state["action"])
        classification = PolicyDecision.model_validate(state["classification"])

        # Check bypass of previously rejected action
        fingerprint = compute_action_fingerprint(action, self.policy.workspace_root)
        if fingerprint and fingerprint in self.get_rejected_fingerprints(run_id):
            return self._stop(
                state, "prohibited",
                "Attempted bypass of previously rejected action is prohibited.",
                approver=state.get("approver"),
                thread_id=thread_id,
            )

        if classification.risk == RiskLevel.PROHIBITED:
            return self._stop(state, "prohibited", classification.reason, approver=state.get("approver"), thread_id=thread_id)
        if self.audit.has_rejection(run_id) and not self.policy.is_read_only(action):
            return self._stop(
                state, "suppressed",
                "An action was rejected in this run; continue with read-only analysis. Do not retry or bypass it.",
                approver=state.get("approver"),
                thread_id=thread_id,
            )
        if classification.risk == RiskLevel.SAFE:
            return {"approved_action": action.model_dump(mode="json"),
                    "user_decision": "not_required", "user_modifications": None, "needs_approval": False}

        request = ApprovalRequest(
            request_id=state["request_id"], run_id=run_id,
            action_type=action.action_type, tool_name=action.tool_name,
            payload=redact_payload(action.payload), reason=classification.reason,
            thread_id=thread_id,
        )
        # This event is idempotent because prepare's request_id is checkpointed.
        self._record(state, "requested", "pending", "pending", approver=state.get("approver"), thread_id=thread_id)
        response = interrupt(request.model_dump(mode="json"))
        try:
            decision = ApprovalDecision.model_validate(response)
        except ValidationError:
            return self._stop(
                state, "invalid",
                "Invalid approval response; action skipped. Continue with read-only analysis.",
                approver=state.get("approver"),
                thread_id=thread_id,
            )
        if decision.request_id is not None and decision.request_id != state["request_id"]:
            return self._stop(state, "invalid", "Approval request ID does not match; action skipped.", approver=decision.approver, thread_id=thread_id)

        approver = decision.approver or state.get("approver")
        if decision.approver:
            state["approver"] = decision.approver

        if decision.decision == "reject":
            if fingerprint:
                self.record_rejected_fingerprint(run_id, fingerprint)
            return self._stop(
                state, "reject",
                "User rejected this action. Continue with read-only analysis; do not retry or bypass it.",
                approver=approver,
                thread_id=thread_id,
            )

        modifications = decision.payload
        if modifications is not None:
            action = Action(action_type=action.action_type, tool_name=action.tool_name,
                            payload=modifications)
            try:
                action = self.normalize_action(action)
            except (ValueError, TypeError):
                self._record(state, "response", "edit", "invalid", modifications, approver=approver, thread_id=thread_id)
                return self._stop(state, "invalid", "Edited tool input is invalid; action skipped.", modifications, approver=approver, thread_id=thread_id)

        # Re-resolve paths on resume (symlinks may have changed while paused).
        checked = self.policy.classify(action)
        if checked.risk == RiskLevel.PROHIBITED:
            self._record(state, "response", decision.decision, "prohibited", modifications, approver=approver, thread_id=thread_id)
            return self._stop(state, "prohibited", checked.reason, modifications, approver=approver, thread_id=thread_id)
        self._record(state, "decision", decision.decision, "authorized", modifications, approver=approver, thread_id=thread_id)
        return {"approved_action": action.model_dump(mode="json"),
                "user_decision": decision.decision, "user_modifications": modifications,
                "approver": approver, "needs_approval": False}

    def build_graph(
        self, executor: Callable[[Action], Any], *,
        checkpointer: BaseCheckpointSaver | None = None,
        prepare_action: Callable[[Action], Action] | None = None,
    ):
        """Build prepare -> approval -> execute/fallback; no automatic retries.

        Supply a checkpointer for top-level use. A graph invoked from another
        LangGraph node inherits the parent's checkpointer.
        """
        approval = HITLGate(self.policy, self.audit, prepare_action or self.normalize_action)

        def prepare(state: SecurityState) -> dict[str, Any]:
            run_id = state.get("run_id")
            if not run_id:
                raise ValueError("A stable run_id is required")
            action = Action.model_validate(state["action"])
            action = approval.normalize_action(action)
            thread_id = state.get("thread_id")

            # Check if this action matches a previously rejected fingerprint
            fp = compute_action_fingerprint(action, approval.policy.workspace_root)
            if fp and fp in approval.get_rejected_fingerprints(run_id):
                classification = PolicyDecision(
                    risk=RiskLevel.PROHIBITED,
                    reason="Attempted bypass of previously rejected action is prohibited."
                )
            else:
                classification = self.policy.classify(action)

            return {
                "action": action.model_dump(mode="json"),
                "request_id": str(uuid4()),
                "classification": classification.model_dump(mode="json"),
                "approved_action": None,
                "user_modifications": None,
                "error": "",
                "result": None,
                "needs_approval": False,
                "run_id": run_id,
                "thread_id": thread_id,
                "approver": state.get("approver"),
            }

        def execute(state: SecurityState) -> dict[str, Any]:
            action = Action.model_validate(state["approved_action"])
            approver = state.get("approver")
            thread_id = state.get("thread_id")
            checked = self.policy.classify(action)
            if checked.risk == RiskLevel.PROHIBITED:
                self._record(state, "execution", state["user_decision"], "prohibited", state["user_modifications"], approver=approver, thread_id=thread_id)
                return {"result": {"success": False, "error": checked.reason}}
            if self.audit.has_rejection(state["run_id"]) and not self.policy.is_read_only(action):
                self._record(state, "execution", "suppressed", "skipped", state["user_modifications"], approver=approver, thread_id=thread_id)
                return {"result": {"success": False, "error": "Run is read-only after rejection."}}
            if checked.risk == RiskLevel.REQUIRES_APPROVAL and state["user_decision"] == "not_required":
                # The filesystem may change between classification and execution.
                # A newly risky target must return to the approval node.
                self._record(state, "reclassified", "pending", "pending_review", approver=approver, thread_id=thread_id)
                return {"approved_action": None, "classification": checked.model_dump(mode="json"),
                        "needs_approval": True}
            # Fail closed before side effects if logging is unavailable.
            self._record(state, "execution_started", state["user_decision"], "started", state["user_modifications"], approver=approver, thread_id=thread_id)
            try:
                result = executor(action)
            except GraphBubbleUp:
                raise
            except Exception:
                self._record(state, "execution", state["user_decision"], "failed", state["user_modifications"], approver=approver, thread_id=thread_id)
                raise
            success = result.get("success", True) if isinstance(result, dict) else getattr(result, "success", True)
            self._record(state, "execution", state["user_decision"], "succeeded" if success else "failed", state["user_modifications"], approver=approver, thread_id=thread_id)
            return {"result": result}

        def fallback(state: SecurityState) -> dict[str, Any]:
            return {"result": {"success": False, "error": state["error"],
                               "executed_status": "skipped", "safe_alternative": "continue_read_only"}}

        graph = StateGraph(SecurityState)
        graph.add_node("prepare", prepare)
        graph.add_node("approval", approval)
        graph.add_node("execute", execute)
        graph.add_node("fallback", fallback)
        graph.add_edge(START, "prepare")
        graph.add_edge("prepare", "approval")
        graph.add_conditional_edges("approval", lambda s: "execute" if s.get("approved_action") is not None else "fallback")
        graph.add_conditional_edges("execute", lambda s: "approval" if s.get("needs_approval") else END)
        graph.add_edge("fallback", END)
        return graph.compile(checkpointer=checkpointer)
