import {languages} from "../../lib/workspaceLanguage";
import {Meter} from "../../components/VerificationMeter";

export function ToolTimeline({answer}) {
  return <details className="officer-trace"><summary>Tool timeline and verification</summary>
    <p>Rendered language · {languages[answer.rendered_language]??"Unavailable"}</p>
    {answer.agent_trace?.length?<ol>{answer.agent_trace.map(step=><li key={step.step}><strong>{step.tool}</strong> · {step.status} · {step.duration_ms} ms · {step.records_inspected} records<p>{step.summary}</p></li>)}</ol>:<p>No tool events reported.</p>}
    <Meter meter={answer.verification_meter}/></details>;
}
