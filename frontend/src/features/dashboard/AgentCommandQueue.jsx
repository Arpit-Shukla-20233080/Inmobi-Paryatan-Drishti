import {useState} from "react";
import {useQueryClient} from "@tanstack/react-query";
import {Bot, Wand2} from "lucide-react";
import {runAgentTriage, updateFollowUpTask} from "../../services/agentApi";
import {useRead} from "../../services/queries";
import {Button, Card, InlineAlert, LoadingState, SectionHeader, StatusBadge} from "../../components/ui";
import {ActionCard} from "../assistant/ActionCard";

export function AgentCommandQueue({date,district,onOpenCopilot}) {
  const client=useQueryClient();
  const [scanning,setScanning]=useState(false);
  const [scanNote,setScanNote]=useState(null);
  const actions=useRead("/agent/actions",{status:"PENDING_APPROVAL",district:district||undefined,review_date:date,limit:100});
  const tasks=useRead("/agent/tasks",{district:district||undefined,review_date:date,limit:4});
  const items=actions.data?.data?.items||[];
  const pending=items.filter(a=>a.status==="PENDING_APPROVAL");
  const visibleActions=pending.filter(a=>!(a.action_type==="REVIEW_BRIEF_DRAFT"&&a.payload?.critical_count===0&&a.payload?.high_count===0&&a.summary?.startsWith("AI Triage Brief ("))&&(!a.review_date||a.review_date===date));
  const taskItems=tasks.data?.data?.items||[];

  async function scan() {
    setScanning(true);
    setScanNote(null);
    try {
      const res=await runAgentTriage({district:district||undefined,review_date:date});
      const data=res.data;
      setScanNote(`AI audited ${data.projects_audited} projects, detected ${data.findings_detected} cross-document findings, and staged ${data.staged_count} actions.`);
      void client.invalidateQueries({queryKey:["api","/agent/actions"]});
      void client.invalidateQueries({queryKey:["api","/agent/tasks"]});
    } catch(err) {
      setScanNote(err?.message||"Autonomous AI scan failed.");
    } finally {
      setScanning(false);
    }
  }

  async function markTask(id,status) {
    try {
      await updateFollowUpTask(id,status);
      void client.invalidateQueries({queryKey:["api","/agent/tasks"]});
    } catch { /* ignore */ }
  }

  return <Card className="agent-command-card" aria-label="Autonomous AI Action Queue">
    <SectionHeader
      title="Autonomous AI Action Queue"
      description="Review staged notices, briefs and verification tasks."
      action={<div className="filter-bar">
        <Button disabled={scanning} onClick={scan}><Wand2 size={14}/> {scanning?"Auditing portfolio…":"Run Autonomous AI Scan"}</Button>
        {onOpenCopilot&&<Button onClick={onOpenCopilot}><Bot size={14}/> Open AI Assistant</Button>}
      </div>}
    />
    {scanNote&&<InlineAlert>{scanNote}</InlineAlert>}
    {actions.isError?<p role="alert">{actions.error.message}</p>:actions.isPending?<LoadingState label="Loading pending approvals"/>:visibleActions.length>0?<div className="agent-command-grid">
      {visibleActions.map(action=><ActionCard key={action.action_id} action={action} compact/>)}
    </div>:<p className="muted" style={{marginTop:"8px"}}>
      Click <strong>Run Autonomous AI Scan</strong> to audit hidden GREEN contradictions, financial overruns, and stage escalation notices &amp; review briefs automatically.
    </p>}
    {taskItems.length>0&&<div className="agent-tasks-strip">
      <strong>Tracked AI Verification Tasks ({taskItems.length})</strong>
      {taskItems.slice(0,3).map(t=><div key={t.task_id} className="agent-task-row">
        <span><strong>{t.project_id}</strong> {t.title} <small className="muted">({t.owner_role} · due {t.due_date||"TBD"})</small></span>
        <div className="filter-bar">
          <StatusBadge status={t.status==="VERIFIED"||t.status==="CLOSED"?"RESOLVED":"OPEN"} label={t.status}/>
          {t.status==="OPEN"&&<Button onClick={()=>markTask(t.task_id,"VERIFIED")}>Mark Verified</Button>}
        </div>
      </div>)}
    </div>}
  </Card>;
}
