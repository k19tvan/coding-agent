import { useEffect, useId, useRef, useState } from "react";
import type { ApprovalRequest, DecisionType } from "../types";

export interface ApprovalModalProps {
  approval: ApprovalRequest | null;
  open: boolean;
  submitting?: boolean;
  error?: string | null;
  onRespond: (decision: DecisionType, editedPayload?: Record<string, unknown>) => Promise<void> | void;
  onDismiss?: () => void;
}

function parseJsonObject(raw: string): {
  ok: true;
  value: Record<string, unknown>;
} | {
  ok: false;
  error: string;
} {
  const trimmed = raw.trim();
  if (!trimmed) {
    return { ok: false, error: "Payload cannot be empty. Provide a valid JSON object (e.g. {})." };
  }
  try {
    const parsed: unknown = JSON.parse(trimmed);
    if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) {
      return {
        ok: false,
        error: "Payload must be a JSON object ({ ... }), not an array or primitive value.",
      };
    }
    return { ok: true, value: parsed as Record<string, unknown> };
  } catch (e) {
    const detail = e instanceof Error ? e.message : String(e);
    return { ok: false, error: `Invalid JSON syntax: ${detail}` };
  }
}

export function ApprovalModal({
  approval,
  open,
  submitting = false,
  error = null,
  onRespond,
  onDismiss,
}: ApprovalModalProps) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  const titleId = useId();
  const payloadInputId = useId();
  const payloadHelpId = useId();
  const payloadErrorId = useId();

  const [isEditing, setIsEditing] = useState(false);
  const [payloadText, setPayloadText] = useState("{}");
  const [hasEditedField, setHasEditedField] = useState(false);
  const [payloadError, setPayloadError] = useState<string | null>(null);

  const canEdit =
    approval !== null &&
    approval.can_edit !== false &&
    (!approval.allowed_decisions || approval.allowed_decisions.includes("edit"));

  // Synchronize payload editor when approval changes
  useEffect(() => {
    if (!approval) return;
    const initialObj = approval.editable_input ?? approval.payload ?? {};
    setPayloadText(JSON.stringify(initialObj, null, 2));
    setIsEditing(false);
    setHasEditedField(false);
    setPayloadError(null);
  }, [approval?.approval_id, approval]);

  // Synchronize native <dialog> modal state via showModal() / close()
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    const shouldBeOpen = Boolean(open && approval);
    if (shouldBeOpen && !dialog.open) {
      try {
        dialog.showModal();
      } catch {
        // Fallback if already open
      }
    } else if (!shouldBeOpen && dialog.open) {
      dialog.close();
    }
  }, [open, approval]);

  const handleDialogClose = () => {
    const dialog = dialogRef.current;
    if (dialog) {
      dialog.returnValue = "";
    }
    if (!submitting) {
      onDismiss?.();
    }
  };

  const handlePayloadBlur = () => {
    if (!hasEditedField) return;
    const check = parseJsonObject(payloadText);
    if (!check.ok) {
      setPayloadError(check.error);
    }
  };

  const handleEditAndApprove = () => {
    if (!isEditing) {
      setIsEditing(true);
      setPayloadError(null);
      setTimeout(() => {
        textareaRef.current?.focus();
      }, 0);
      return;
    }

    const check = parseJsonObject(payloadText);
    if (!check.ok) {
      setPayloadError(check.error);
      textareaRef.current?.focus();
      return;
    }
    setPayloadError(null);
    void onRespond("edit", check.value);
  };

  const riskUpper = (approval?.risk_level || "high").toUpperCase();
  const formattedPreviewJson = approval
    ? JSON.stringify(approval.editable_input ?? approval.payload ?? {}, null, 2)
    : "{}";

  return (
    <dialog
      ref={dialogRef}
      className="approval-dialog"
      aria-labelledby={titleId}
      onCancel={(e) => {
        if (submitting) {
          e.preventDefault();
        }
      }}
      onClose={handleDialogClose}
    >
      {approval && (
        <div className="approval-modal-card">
          <header className="approval-modal-header">
            <div className="approval-header-badges">
              <span className="risk-badge high-risk">
                <svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="2.2" aria-hidden="true">
                  <path d="M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z" />
                  <line x1="12" y1="9" x2="12" y2="13" strokeLinecap="round" />
                  <line x1="12" y1="17" x2="12.01" y2="17" strokeLinecap="round" />
                </svg>
                {riskUpper.includes("RISK") ? riskUpper : `${riskUpper} RISK`}
              </span>
              <span className="tool-chip">
                <code>{approval.tool_name}</code>
              </span>
              {approval.action_type && (
                <span className="action-type-chip">{approval.action_type}</span>
              )}
            </div>
            <button
              type="button"
              className="approval-dismiss-btn"
              onClick={() => dialogRef.current?.close()}
              disabled={submitting}
              aria-label="Dismiss approval dialog for now"
              title="Dismiss (Esc)"
            >
              ×
            </button>
          </header>

          <div className="approval-modal-body">
            <h2 id={titleId} className="approval-modal-title">
              Human-in-the-Loop Approval Required
            </h2>

            <p className="approval-reason">{approval.reason}</p>

            <dl className="approval-meta-grid">
              <div className="approval-meta-item">
                <dt>Approval ID</dt>
                <dd>
                  <code>{approval.approval_id}</code>
                </dd>
              </div>
              {approval.run_id && (
                <div className="approval-meta-item">
                  <dt>Run ID</dt>
                  <dd>
                    <code>{approval.run_id}</code>
                  </dd>
                </div>
              )}
              {approval.session_id && (
                <div className="approval-meta-item">
                  <dt>Session</dt>
                  <dd>
                    <code>{approval.session_id}</code>
                  </dd>
                </div>
              )}
              <div className="approval-meta-item">
                <dt>Status</dt>
                <dd>
                  <span className={`approval-status-pill status-${approval.status}`}>
                    {approval.status === "pending" ? "Waiting for approval" : approval.status}
                  </span>
                </dd>
              </div>
            </dl>

            {approval.command_preview && (
              <div className="approval-preview-section">
                <span className="preview-label">Command Preview</span>
                <pre className="approval-code-block command-preview">
                  <code>{approval.command_preview}</code>
                </pre>
              </div>
            )}

            {approval.diff_preview && (
              <div className="approval-preview-section">
                <span className="preview-label">Diff Preview</span>
                <pre className="approval-code-block diff-preview">
                  <code>{approval.diff_preview}</code>
                </pre>
              </div>
            )}

            {!isEditing && (
              <div className="approval-preview-section">
                <div className="preview-header-row">
                  <span className="preview-label">Tool Parameters (Payload)</span>
                  {canEdit && (
                    <button
                      type="button"
                      className="toggle-edit-inline-btn"
                      onClick={() => {
                        setIsEditing(true);
                        setPayloadError(null);
                      }}
                      disabled={submitting}
                    >
                      Modify parameters
                    </button>
                  )}
                </div>
                <pre className="approval-code-block payload-preview">
                  <code>{formattedPreviewJson}</code>
                </pre>
              </div>
            )}

            {isEditing && canEdit && (
              <div className="approval-edit-section">
                <div className="edit-label-row">
                  <label htmlFor={payloadInputId} className="edit-payload-label">
                    Edit tool parameters (JSON object)
                  </label>
                  <button
                    type="button"
                    className="toggle-edit-inline-btn"
                    onClick={() => {
                      setIsEditing(false);
                      setPayloadError(null);
                    }}
                    disabled={submitting}
                  >
                    Cancel edit
                  </button>
                </div>
                <span id={payloadHelpId} className="edit-payload-help">
                  Provide a valid JSON object (`{"{ ... }"}`) to override the tool parameters before execution.
                </span>
                <textarea
                  ref={textareaRef}
                  id={payloadInputId}
                  name="edited_payload"
                  className="edit-payload-textarea"
                  rows={7}
                  value={payloadText}
                  disabled={submitting}
                  spellCheck={false}
                  autoCapitalize="none"
                  autoCorrect="off"
                  aria-invalid={payloadError ? "true" : undefined}
                  aria-describedby={
                    payloadError ? `${payloadHelpId} ${payloadErrorId}` : payloadHelpId
                  }
                  onChange={(e) => {
                    setPayloadText(e.target.value);
                    setHasEditedField(true);
                    if (payloadError) {
                      setPayloadError(null);
                    }
                  }}
                  onBlur={handlePayloadBlur}
                />
                {payloadError && (
                  <div id={payloadErrorId} className="approval-error-alert" role="alert">
                    {payloadError}
                  </div>
                )}
              </div>
            )}

            {error && (
              <div className="approval-error-alert" role="alert">
                {error}
              </div>
            )}
          </div>

          <footer className="approval-modal-footer">
            <button
              type="button"
              className="approval-btn btn-reject"
              autoFocus
              disabled={submitting}
              onClick={() => void onRespond("reject")}
            >
              Reject
            </button>

            <div className="approval-primary-actions">
              {canEdit && (
                <button
                  type="button"
                  className={`approval-btn ${isEditing ? "btn-edit-confirm" : "btn-edit-toggle"}`}
                  disabled={submitting}
                  onClick={handleEditAndApprove}
                >
                  {submitting && isEditing ? (
                    <>
                      <span className="spinner" aria-hidden="true" /> Submitting Edit…
                    </>
                  ) : isEditing ? (
                    "Submit Edited & Approve"
                  ) : (
                    "Edit & Approve"
                  )}
                </button>
              )}

              {!isEditing && (
                <button
                  type="button"
                  className="approval-btn btn-approve"
                  disabled={submitting}
                  onClick={() => void onRespond("approve")}
                >
                  {submitting ? (
                    <>
                      <span className="spinner" aria-hidden="true" /> Executing…
                    </>
                  ) : (
                    "Approve & Execute"
                  )}
                </button>
              )}
            </div>
          </footer>
        </div>
      )}
    </dialog>
  );
}
