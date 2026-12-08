import {TranslatedText} from "../../components/TranslatedText";
import { useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link } from "react-router";
import { CheckCircle2, ClipboardCheck, FileDown, FileText, ShieldAlert, XCircle } from "lucide-react";
import { Button } from "../../components/ui";
import { approveAgentAction, dismissAgentAction, openNoticePdf } from "../../services/agentApi";
import { invalidateMonitoring } from "../../services/queries";

const TYPE_META = {
  ESCALATION_NOTICE: { label: "Escalation Notice", Icon: ShieldAlert, tone: "red" },
  REVIEW_BRIEF_DRAFT: { label: "DM Review Brief", Icon: FileText, tone: "blue" },
  VERIFICATION_TASK: { label: "Verification Task", Icon: ClipboardCheck, tone: "amber" },
};

const STATUS_META = {
  PENDING_APPROVAL: { label: "Awaiting Officer Approval", tone: "amber" },
  EXECUTED: { label: "Approved & Executed", tone: "teal" },
  DISMISSED: { label: "Dismissed", tone: "gray" },
};

export function ActionCard({ action: initialAction, onUpdated, compact = false }) {
  const client = useQueryClient();
  const [action, setAction] = useState(initialAction);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [expanded, setExpanded] = useState(false);

  const meta = TYPE_META[action.action_type] || { label: action.action_type, Icon: ShieldAlert, tone: "gray" };
  const statusMeta = STATUS_META[action.status] || { label: action.status, tone: "gray" };
  const TypeIcon = meta.Icon;
  const payload = action.payload || {};
  const result = action.result_data || {};

  function refreshAll(updated) {
    setAction(updated);
    void client.invalidateQueries({ queryKey: ["api", "/agent/actions"] });
    void client.invalidateQueries({ queryKey: ["api", "/agent/tasks"] });
    void client.invalidateQueries({ queryKey: ["api", "/reports"] });
    invalidateMonitoring(client);
    onUpdated?.(updated);
  }

  async function handleApprove() {
    setBusy(true);
    setError(null);
    try {
      const res = await approveAgentAction(action.action_id, { approver_label: "UP Tourism Monitoring Officer" });
      refreshAll(res.data);
    } catch (err) {
      setError(err?.message || "Could not execute action.");
    } finally {
      setBusy(false);
    }
  }

  async function handleDismiss() {
    setBusy(true);
    setError(null);
    try {
      const res = await dismissAgentAction(action.action_id, { reviewer_label: "UP Tourism Monitoring Officer" });
      refreshAll(res.data);
    } catch (err) {
      setError(err?.message || "Could not dismiss action.");
    } finally {
      setBusy(false);
    }
  }

  async function handlePdf() {
    setError(null);
    try {
      await openNoticePdf(action.action_id);
    } catch (err) {
      setError(err?.message || "Notice PDF unavailable.");
    }
  }

  return (
    <article className={"agent-action-card tone-" + meta.tone + (compact ? " compact" : "")} aria-label={action.title}>
      <header className="agent-action-head">
        <div className="agent-action-badges">
          <span className={"badge tone-" + meta.tone}>
            <TypeIcon size={13} aria-hidden="true" />
            {meta.label}
          </span>
          <span className={"badge tone-" + (action.priority === "CRITICAL" ? "red" : action.priority === "HIGH" ? "amber" : "blue")}>
            {action.priority}
          </span>
          <span className={"badge tone-" + statusMeta.tone}>{statusMeta.label}</span>
        </div>
        <small className="agent-action-scope">
          {[action.project_id, action.milestone_id, action.district].filter(Boolean).join(" · ") || "Portfolio"}
        </small>
      </header>

      <h4>{action.title}</h4>
      <div className="agent-action-summary"><TranslatedText text={action.summary}/></div>

      {action.owner_role && (
        <p className="agent-action-owner">
          <strong>Target owner:</strong> {action.owner_role}
        </p>
      )}

      {action.clause_excerpt&&<blockquote><TranslatedText text={action.clause_excerpt}/></blockquote>}
      {(payload.memo_text || payload.clauses?.length > 0 || payload.executive_commentary) && (
        <div className="agent-action-preview">
          <button type="button" className="link-button" onClick={() => setExpanded((v) => !v)}>
            {expanded ? "Hide AI-drafted governance text" : "Inspect AI-drafted provisions & memo"}
          </button>
          {expanded && (
            <div className="agent-memo-box">
              {payload.clauses?.length > 0 && (
                <p>
                  <strong>Provisions:</strong> {payload.clauses.join(" · ")}
                </p>
              )}
              {payload.memo_text && <TranslatedText text={payload.memo_text}/>}
              {payload.executive_commentary && <TranslatedText text={payload.executive_commentary}/>}
            </div>
          )}
        </div>
      )}

      {action.status === "EXECUTED" && (
        <div className="agent-executed-bar">
          <CheckCircle2 size={15} aria-hidden="true" />
          <span>
            {result.dispatch_reference && <>Dispatched <strong>{result.dispatch_reference}</strong></>}
            {result.report_id && <>Created Draft Brief <strong>#{result.report_id}</strong> (v{result.version})</>}
            {result.task_id && <>Verification Task <strong>#{result.task_id}</strong> due {result.due_date}</>}
          </span>
          {result.reports_url && (
            <Link className="button" to={`/reports?report=${result.report_id}&revision=${result.revision_id}`}>
              Open Brief in Reports
            </Link>
          )}
        </div>
      )}

      {error && <p className="agent-action-error" role="alert">{error}</p>}

      <footer className="agent-action-controls">
        {action.status === "PENDING_APPROVAL" && (
          <>
            <Button className="agent-approve-btn" disabled={busy} onClick={handleApprove}>
              <CheckCircle2 size={14} aria-hidden="true" />
              {busy ? "Executing..." : "Approve & Execute"}
            </Button>
            <Button className="agent-dismiss-btn" disabled={busy} onClick={handleDismiss}>
              <XCircle size={14} aria-hidden="true" />
              Dismiss
            </Button>
          </>
        )}
        {action.action_type === "ESCALATION_NOTICE" && (
          <Button onClick={handlePdf}>
            <FileDown size={14} aria-hidden="true" />
            {action.status === "EXECUTED" ? "Download Official Notice PDF" : "Preview Draft Notice PDF"}
          </Button>
        )}
      </footer>
    </article>
  );
}
