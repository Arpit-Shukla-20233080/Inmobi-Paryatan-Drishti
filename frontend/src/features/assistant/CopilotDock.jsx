import "./assistant.css";
import {Firewall} from "./Firewall";
import {VoiceInput} from "./Voice";
import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useMatch, useSearchParams } from "react-router";
import { Bot, Compass, Play, Send, ShieldAlert, Sparkles, Wand2, X } from "lucide-react";
import { useReview } from "../../context";
import { Button } from "../../components/ui";
import { runAgentTriage, triageProject } from "../../services/agentApi";
import { invalidateMonitoring, useAssistantStatus, useRead, useSystem } from "../../services/queries";
import { investigationLink } from "../investigation/navigation";
import { ActionCard } from "./ActionCard";
import { Answer } from "./Answer";
import { QUESTION_LIMIT, questionsFor, scopeKey } from "./contracts";
import { useAssistantSession } from "./session";

export function CopilotDock({ open, onClose }) {
  const { date, riskWindow, district, setDistrict, selected: mapProject, setSelected, setFilters, language="en" } = useReview();
  const routeProject=useMatch("/projects/:projectId")?.params.projectId;
  const [search]=useSearchParams();
  const selected=routeProject||search.get("project_id")||mapProject;
  const milestone=selected?search.get("milestone_id"):null;
  const session = useAssistantSession();
  const system = useSystem();
  const assistantStatus = useAssistantStatus();
  const actionsQuery = useRead("/agent/actions", { status: "PENDING_APPROVAL", limit: 12, review_date:date, project_id:selected||undefined, district:district||undefined }, { enabled: open });
  const client = useQueryClient();
  const navigate = useNavigate();

  const [triageBusy, setTriageBusy] = useState(false);
  const [triageBanner, setTriageBanner] = useState(null);
  const handledCommands = useRef(new Set());
  const logEnd = useRef(null);

  const scope = { date, riskWindow, project: selected || null, milestone };
  const scopeKeyStr = scopeKey(scope);

  useEffect(() => {
    if (open) {
      session.activate(scopeKeyStr);
    }
  }, [open, scopeKeyStr, session]);

  // Execute LLM-issued UI navigation/filter commands automatically on the live Map/Dashboard
  useEffect(() => {
    for (const turn of session.turns) {
      const cmd = turn.response?.data?.ui_command;
      if (!cmd || handledCommands.current.has(turn.id)) continue;
      handledCommands.current.add(turn.id);
      if (cmd.district !== undefined) setDistrict(cmd.district || null);
      if (cmd.project_id !== undefined) setSelected(cmd.project_id || null);
      if (cmd.category || cmd.register_status) {
        setFilters((prev) => ({
          ...prev,
          ...(cmd.category ? { category: cmd.category } : {}),
          ...(cmd.register_status ? { register: cmd.register_status } : {}),
        }));
      }
      if (cmd.route && /^\/(?:map|projects(?:\/[\w-]+)?|risks|financials|reports|assistant|data)?$/.test(cmd.route)) {
        const projectRoute=cmd.route==="/projects"&&cmd.project_id?"/projects/"+encodeURIComponent(cmd.project_id):cmd.route;
        navigate(investigationLink(projectRoute, {date,riskWindow}, {project_id:cmd.project_id,milestone_id:cmd.milestone_id,tab:["simulator","precedents"].includes(cmd.tab)?cmd.tab:undefined}));
      }
    }
  }, [session.turns, date, riskWindow, setDistrict, setSelected, setFilters, navigate]);

  useEffect(() => {
    if (open) logEnd.current?.scrollIntoView?.({ block: "nearest" });
  }, [open, session.turns.length]);

  if (!open) return null;

  const sysData = system.data || {};
  const stData = assistantStatus.data?.data || {};
  const providerLabel=[sysData.llm_provider||stData.provider,sysData.primary_model||stData.active_model].filter(Boolean).join(" · ")||"Provider unavailable";
  const pending = session.warm?.status==="pending" || session.turns.some((t) => t.status === "pending");
  const pendingActions = actionsQuery.data?.data?.items || [];
  const prompts = questionsFor({ ...scope, district });

  async function handleAutonomousTriage() {
    setTriageBusy(true);
    setTriageBanner(null);
    try {
      const res = selected
        ? await triageProject(selected, date)
        : await runAgentTriage({ district: district || undefined, review_date: date });
      const data = res.data;
      const count = selected ? data.triage?.staged_count ?? "unavailable" : data.staged_count ?? "unavailable";
      const findings = selected ? data.audit?.finding_count ?? "unavailable" : data.findings_detected ?? "unavailable";
      setTriageBanner(
        selected
          ? `Audited ${selected}: ${findings} multi-document findings, ${count} governance actions staged.`
          : `Autonomous triage audited portfolio: ${findings} findings, ${count} actions staged for officer approval.`
      );
      void client.invalidateQueries({ queryKey: ["api", "/agent/actions"] });
      invalidateMonitoring(client);
    } catch (err) {
      setTriageBanner(err?.message || "Autonomous triage could not complete.");
    } finally {
      setTriageBusy(false);
    }
  }

  return (
    <aside className="copilot-dock" aria-label="AI Assistant">
      <header className="copilot-head">
        <div className="copilot-title">
          <span className="copilot-orb" aria-hidden="true">
            <Bot size={18} />
          </span>
          <div>
            <h2>AI Assistant</h2>
            <small>{providerLabel} · MCP Tool-Calling</small>
          </div>
        </div>
        <button type="button" className="icon-button" aria-label="Close AI Assistant" onClick={onClose}>
          <X size={18} />
        </button>
      </header>

      <div className="copilot-context-bar">
        <span>
          <strong>Scope:</strong> {selected || district || "UP Portfolio"} · {date}
        </span>
        <Button disabled={triageBusy} onClick={handleAutonomousTriage}>
          <Wand2 size={14} aria-hidden="true" />
          {triageBusy ? "Scanning..." : selected ? `Triage ${selected}` : "Auto-Triage Risks"}
        </Button>
      </div>

      {triageBanner && (
        <div className="copilot-banner" role="status">
          <Sparkles size={14} aria-hidden="true" />
          <span>{triageBanner}</span>
        </div>
      )}

      <div className="copilot-quick-actions" aria-label="Agent quick workflows">
        <button
          type="button"
          className="copilot-chip"
          disabled={pending}
          onClick={() =>
            void session.submit(
              selected
                ? `Audit ${selected} across S01, S10, S11, S12 & stage an escalation notice`
                : "Audit hidden GREEN risks across UP and stage an escalation notice for the top risk",
              scope
            )
          }
        >
          <ShieldAlert size={13} aria-hidden="true" /> Escalate Top Risk
        </button>
        <button
          type="button"
          className="copilot-chip"
          disabled={pending}
          onClick={() =>
            void session.submit(
              district
                ? `Draft a DM review brief for ${district} district`
                : selected
                ? `Draft a review brief for ${selected}`
                : "Draft a portfolio DM review brief from critical handover risks",
              scope
            )
          }
        >
          <Play size={13} aria-hidden="true" /> Draft Review Brief
        </button>
        <button
          type="button"
          className="copilot-chip"
          disabled={pending}
          onClick={() =>
            void session.submit(
              "Filter the map to hidden GREEN handover risks and focus the riskiest project",
              scope
            )
          }
        >
          <Compass size={13} aria-hidden="true" /> Drive Map to Hidden Risks
        </button>
      </div>

      <div className="copilot-scroll">
        <details><summary>Firewall demo</summary><Firewall/></details>
        <Link onClick={onClose} to={investigationLink(selected?"/projects/"+encodeURIComponent(selected):"/projects",{date,riskWindow},{tab:"simulator"})}>Simulate project delay</Link>
        {selected&&<Link onClick={onClose} to={investigationLink("/projects/"+encodeURIComponent(selected),{date,riskWindow},{tab:"precedents"})}>Inspect precedents</Link>}
        {pendingActions.length > 0 && (
          <details className="copilot-pending-box" open>
            <summary>
              Pending Officer Approvals ({pendingActions.length})
            </summary>
            <div className="copilot-action-list">
              {pendingActions.slice(0, 4).map((item) => (
                <ActionCard key={item.action_id} action={item} compact />
              ))}
            </div>
          </details>
        )}

        <div className="copilot-turns">
          {!session.turns.length && (
            <div className="copilot-empty">
              <p>
                Ask anything about UP Tourism projects, click any district dot on the map, or command the AI to audit documents, drive the map, draft a DM review brief, or stage an official Clause 44 Escalation Notice PDF.
              </p>
              <div className="copilot-suggestions">
                {prompts.slice(0, 3).map((q) => (
                  <button key={q} type="button" onClick={() => session.setDraft(q)}>
                    {q}
                  </button>
                ))}
              </div>
            </div>
          )}

          {session.turns.map((turn) => (
            <div key={turn.id} className="copilot-turn">
              <div className="assistant-question">
                <small>{turn.scope.project || district || "Portfolio"}</small>
                <p>{turn.question}</p>
              </div>
              {turn.status === "pending" && <p className="copilot-thinking">Running agentic tools &amp; verification…</p>}
              {turn.response && <Answer turn={turn} retryAllowed={!pending&&turn.segment===session.segment}
                onRetry={()=>session.submit(turn.question,scope,turn)}/>}
              {turn.message && <p role="alert" className="inline-alert">{turn.message} {turn.retryable&&
                <button disabled={pending||turn.segment!==session.segment} onClick={()=>session.submit(turn.question,scope,turn)}>Retry question</button>}</p>}
            </div>
          ))}
          <div ref={logEnd} />
        </div>
      </div>

      <form
        className="copilot-composer"
        onSubmit={(e) => {
          e.preventDefault();
          if (!pending) void session.submit(session.draft, scope);
        }}
      >
        {session.warm?.status==="pending"&&<p role="status">Preparing the local model. Your question will be ready to send when warm-up finishes.</p>}
        {!pending && <VoiceInput key={language+session.segment} language={language} draft={session.draft} setDraft={session.setDraft} limit={QUESTION_LIMIT}/>}
        <div className="copilot-input-wrap">
          <textarea
            aria-label="Ask AI Assistant"
            rows="2"
            maxLength={QUESTION_LIMIT}
            value={session.draft}
            placeholder="Ask about the selected records"
            onChange={(e) => session.setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (!e.nativeEvent.isComposing && e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                if (!e.repeat) e.currentTarget.form?.requestSubmit();
              }
            }}
          />
          <button
            type="submit"
            className="button assistant-send"
            disabled={pending || !session.draft.trim()}
            aria-label="Run AI command"
          >
            <Send size={16} />
          </button>
        </div>
        <div className="copilot-foot-links">
          <Link onClick={onClose} to={investigationLink("/assistant", { date, riskWindow }, { project_id: selected || undefined, milestone_id:milestone })}>
            Open full conversation
          </Link>
        </div>
      </form>
    </aside>
  );
}
