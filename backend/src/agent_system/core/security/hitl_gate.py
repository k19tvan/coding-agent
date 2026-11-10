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
from agent_system.core.security.policy import Action, PolicyDecision, RiskLevel, SecurityPolicy


class ApprovalRequest(BaseModel):
    request_id: str
    run_id: str
    action_type: str
    tool_name: str
    payload: dict[str, Any]
    reason: str
    allowed_decisions: list[str] = Field(default_factory=lambda: ["approve", "reject", "edit"])


class ApprovalDecision(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    decision: Literal["approve", "reject", "edit"]
    request_id: str | None = None
    payload: dict[str, Any] | None = None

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
    request_id: str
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

    def _record(self, state: SecurityState, event: str, decision: str, status: str,
                modifications: dict[str, Any] | None = None) -> None:
        action = Action.model_validate(state["action"])
        self.audit.append(
            run_id=state["run_id"], action_type=action.action_type,
            payload={"tool_name": action.tool_name, **action.payload},
            user_decision=decision, user_modifications=modifications,
            executed_status=status, event_id=f"{state['request_id']}:{event}",
        )

    def _stop(self, state: SecurityState, decision: str, reason: str,
              modifications: dict[str, Any] | None = None) -> dict[str, Any]:
        status = "prohibited" if decision == "prohibited" else "skipped"
        self._record(state, "decision", decision, status, modifications)
        return {"approved_action": None, "user_decision": decision,
                "user_modifications": modifications, "error": reason, "needs_approval": False}

    def __call__(self, state: SecurityState) -> dict[str, Any]:
        """LangGraph approval node: hard deny -> read-only latch -> interrupt."""
        action = Action.model_validate(state["action"])
        classification = PolicyDecision.model_validate(state["classification"])
        if classification.risk == RiskLevel.PROHIBITED:
            return self._stop(state, "prohibited", classification.reason)
        if self.audit.has_rejection(state["run_id"]) and not self.policy.is_read_only(action):
            return self._stop(state, "suppressed", "An action was rejected in this run; continue with read-only analysis. Do not retry or bypass it.")
        if classification.risk == RiskLevel.SAFE:
            return {"approved_action": action.model_dump(mode="json"),
                    "user_decision": "not_required", "user_modifications": None, "needs_approval": False}

        request = ApprovalRequest(
            request_id=state["request_id"], run_id=state["run_id"],
            action_type=action.action_type, tool_name=action.tool_name,
            payload=redact_payload(action.payload), reason=classification.reason,
        )
        # This event is idempotent because prepare's request_id is checkpointed.
        self._record(state, "requested", "pending", "pending")
        response = interrupt(request.model_dump(mode="json"))
        try:
            decision = ApprovalDecision.model_validate(response)
        except ValidationError:
            return self._stop(state, "invalid", "Invalid approval response; action skipped. Continue with read-only analysis.")
        if decision.request_id is not None and decision.request_id != state["request_id"]:
            return self._stop(state, "invalid", "Approval request ID does not match; action skipped.")
        if decision.decision == "reject":
            return self._stop(state, "reject", "User rejected this action. Continue with read-only analysis; do not retry or bypass it.")

        modifications = decision.payload
        if modifications is not None:
            action = Action(action_type=action.action_type, tool_name=action.tool_name,
                            payload=modifications)
            try:
                action = self.normalize_action(action)
            except (ValueError, TypeError):
                self._record(state, "response", "edit", "invalid", modifications)
                return self._stop(state, "invalid", "Edited tool input is invalid; action skipped.", modifications)
        # Re-resolve paths on resume (symlinks may have changed while paused).
        checked = self.policy.classify(action)
        if checked.risk == RiskLevel.PROHIBITED:
            self._record(state, "response", decision.decision, "prohibited", modifications)
            return self._stop(state, "prohibited", checked.reason, modifications)
        self._record(state, "decision", decision.decision, "authorized", modifications)
        return {"approved_action": action.model_dump(mode="json"),
                "user_decision": decision.decision, "user_modifications": modifications, "needs_approval": False}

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
            if not state.get("run_id"):
                raise ValueError("A stable run_id is required")
            action = Action.model_validate(state["action"])
            action = approval.normalize_action(action)
            return {"action": action.model_dump(mode="json"), "request_id": str(uuid4()),
                    "classification": self.policy.classify(action).model_dump(mode="json"),
                    "approved_action": None, "user_modifications": None, "error": "", "result": None,
                    "needs_approval": False}

        def execute(state: SecurityState) -> dict[str, Any]:
            action = Action.model_validate(state["approved_action"])
            checked = self.policy.classify(action)
            if checked.risk == RiskLevel.PROHIBITED:
                self._record(state, "execution", state["user_decision"], "prohibited", state["user_modifications"])
                return {"result": {"success": False, "error": checked.reason}}
            if self.audit.has_rejection(state["run_id"]) and not self.policy.is_read_only(action):
                self._record(state, "execution", "suppressed", "skipped", state["user_modifications"])
                return {"result": {"success": False, "error": "Run is read-only after rejection."}}
            if checked.risk == RiskLevel.REQUIRES_APPROVAL and state["user_decision"] == "not_required":
                # The filesystem may change between classification and execution.
                # A newly risky target must return to the approval node.
                self._record(state, "reclassified", "pending", "pending_review")
                return {"approved_action": None, "classification": checked.model_dump(mode="json"),
                        "needs_approval": True}
            # Fail closed before side effects if logging is unavailable.
            self._record(state, "execution_started", state["user_decision"], "started", state["user_modifications"])
            try:
                result = executor(action)
            except GraphBubbleUp:
                raise
            except Exception:
                self._record(state, "execution", state["user_decision"], "failed", state["user_modifications"])
                raise
            success = result.get("success", True) if isinstance(result, dict) else getattr(result, "success", True)
            self._record(state, "execution", state["user_decision"], "succeeded" if success else "failed", state["user_modifications"])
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
