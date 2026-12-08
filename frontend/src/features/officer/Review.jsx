import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import { useMutation } from "@tanstack/react-query";
import { Card } from "../../components/ui";
import { OriginalRow } from "../investigation/Evidence";
import { Assistant } from "./Assistant";
import { AuditLevels } from "../reports/AuditLevels";
import { GenerateReport } from "./ReportAction";
import { caseReason, stateName } from "./shared";
import {
  ErrorNote,
  Go,
  Result,
  SourceLink,
  Sources,
  Values,
  label,
  money,
  useOfficer,
  useRecord,
  useWrite,
} from "./shared";

const PdfPage = lazy(()=>import("../investigation/PdfPage"));

function FieldSource({ id }) {
  const q = useRecord("evidence/" + id);
  return (
    <Result query={q}>
      {(s) => (
        <>
          <blockquote>{s.text}</blockquote>
          <SourceLink id={id}>Open filed evidence #{id}</SourceLink>
        </>
      )}
    </Result>
  );
}
export function CaseDetail() {
  const { id } = useParams(),
    q = useRecord("cases/" + encodeURIComponent(id), { refetchInterval: 20000 });
  return <Result query={q}>{(data) => <CaseView key={id} id={id} data={data} />}</Result>;
}
function CaseView({ id, data }) {
  const { call } = useOfficer(),
    latest = data.history.at(-1),
    f = latest.facts,
    input = f.inputs || {};
  const filing = [...data.history]
    .reverse()
    .map((e) => e.facts.filing || e.facts.inputs)
    .find((i) => i?.draft && i.evidence_id);
  const [note, setNote] = useState(""),
    [params] = useSearchParams();
  const eventId=params.get("event");
  useEffect(()=>{if(eventId) document.getElementById("op-event-"+eventId)?.scrollIntoView({block:"nearest"});},[eventId]);
  const act = useWrite(
    (action) =>
      call("cases/" + id + "/action", {
        body: { action, note: note.trim(), expected_event: latest.event_id, ...(action==="refer"?{confirmed:true}:{}) },
      }),
    () => setNote(""),
  );
  const delivery=useRecord("delivery",{refetchInterval:20000});
  const provisional = data.condition.startsWith("draft/");
  return (
    <>
      {params.get("return")?.startsWith("/officer/") &&
        <Link to={params.get("return")}>{params.get("return").includes("/assistant")?"Return to conversation":"Return to investigation"}</Link>}
      <Go to="inbox">Officer inbox</Go>
      <header>
        <p>
          {data.project} · Case {id}
        </p>
        <h1>{data.category}</h1>
        <span className={"op-badge " + latest.state}>
          {stateName(latest.state)} · {label(f.severity)}
        </span>
      </header>
      {!provisional && <GenerateReport context={{case_id:id}}/>}
      <Card>
        <h2>Policy decision</h2>
        <p>{caseReason(latest)}</p>
        <Values
          rows={[
            ["Responsible office", latest.recipient || "Vacant"],
            ["Assignment", f.routing?.level],
            ["Routing reason", f.routing?.reason],
            ["Next eligible office", data.routing?.next_owner || "No higher eligible assignment"],
            ["Action authorization", data.routing?.authority],
            ["Policy", f.policy],
            ["Effective", latest.effective],
            ["Handover deadline", input.deadline],
            ["Policy window", input.window_days == null ? null : input.window_days + " days"],
            ["Acknowledge by", f.ack_due || "No active timer"],
            ["Next action", label(f.next_action)],
          ]}
        />
        {data.routing?.chain && <details><summary>Active assignments for {data.category}</summary>
          <ol>{data.routing.chain.map(a=><li key={a.level}>{a.level} · {a.jurisdiction || "Jurisdiction unrecorded"} · {a.eligible || "No eligible active assignment"}</li>)}</ol>
        </details>}
        <Go to={"audits/project/" + encodeURIComponent(data.project)}>Open dated project audit</Go>
      </Card>
      <Card>
        <h2>
          {provisional ? "Provisional field report" : filing ? "Confirmed field report" : "Decision sources"}
        </h2>
        {provisional && <blockquote>{data.original_report}</blockquote>}
        {filing && (
          <>
            <FieldSource id={filing.evidence_id} />
            <Values
              rows={[
                ["Reported amount", money(filing.reported_amount_rupees)],
                ["Filed form", filing.form],
              ]}
            />
          </>
        )}
        <Sources
          refs={[
            ...(input.citations || []),
            ...(input.evidence || []),
            ...(filing?.reviewed_evidence || []).map((evidence_id) => ({ evidence_id })),
          ]}
        />
      </Card>
      <Card>
        <h2>Officer review</h2>
        {data.actionable ? (
          <form onSubmit={(e) => e.preventDefault()}>
            <label>
              Review note
              <textarea maxLength={240} value={note} onChange={(e) => setNote(e.target.value)} />
            </label>
            <div className="op-actions">
              {latest.state !== "ACKNOWLEDGED" && (
                <button
                  type="button"
                  disabled={!note.trim() || act.isPending}
                  onClick={() => act.mutate("acknowledge")}
                >
                  Acknowledge case
                </button>
              )}
              <button
                type="button"
                disabled={!note.trim() || act.isPending}
                onClick={() => act.mutate("resolve")}
              >
                Resolve case
              </button>
            </div>
            <ErrorNote error={act.error} />
          </form>
        ) : (
          <p>Read-only at this event and assignment.</p>
        )}
        {data.actionable && data.routing?.can_refer && <button disabled={act.isPending || !note.trim()}
          onClick={()=>act.mutate("refer")}>Confirm verification handoff to {data.routing.next_owner}</button>}
        <h3>Officer Telegram delivery</h3>
        <Result query={delivery}>{d=>{
          const ids=new Set(data.history.map(e=>e.event_id)), rows=d.recent.filter(r=>ids.has(r.event_id));
          return <div>{d.transport==="TEST_MOCK"&&<small>Synthetic transport mock</small>}<p>{rows.length?rows.map(r=>"Event "+r.event_id+" · "+r.status+" ("+r.attempts+" attempts)").join(" · "):
            !d.enabled?"Delivery disabled":!d.enrolled?"No enrolled chat for this officer":"No recorded delivery for this officer"}</p></div>;
        }}</Result>
        <h3>Case history</h3>
        <ol className="op-history">
          {data.history.map((e) => (
            <li key={e.event_id} id={"op-event-"+e.event_id} data-selected={Number(params.get("event")) === e.event_id}>
              <strong>{stateName(e.state)}</strong> · {label(e.kind)} · {e.effective}
              <small>
                Event {e.event_id} · {e.actor}
                {e.facts.note ? " · " + e.facts.note : ""}
              </small>
              {e.kind === "CONFIRMED" && e.facts.filing?.evidence_id && (
                <SourceLink id={e.facts.filing.evidence_id}>Filed statement at event {e.event_id}</SourceLink>
              )}
              {e.kind === "BRIEF_CREATED" && (
                <Go to={"briefs/" + e.facts.revision_id} params={{ case: id }}>
                  Open revision {e.facts.revision_id}
                </Go>
              )}
            </li>
          ))}
        </ol>
      </Card>
      {!provisional && (
        <Assistant level="project" scopeKey={data.project} caseId={Number(id)} milestone={data.milestone} />
      )}
    </>
  );
}
export function Evidence() {
  const { id } = useParams(),
    [params] = useSearchParams(),
    q = useRecord("evidence/" + encodeURIComponent(id));
  const { date,call } = useOfficer();
  const [showPdf,setShowPdf]=useState(false);
  const fetchSource=useCallback((eid,signal)=>call("evidence/"+eid+"/pdf",{pdf:true,signal}),[call]);
  const origin = params.get("return");
  const back = origin?.startsWith("/officer/") ? new URL(origin, window.location.origin) : null;
  back?.searchParams.set("review_date", date);
  return (
    <>
      {back && <Link to={back.pathname + back.search}>Return to investigation</Link>}
      <h1>Source evidence #{id}</h1>
      <Result query={q}>
        {(s) => (
          <Card>
            <h2>{s.filename}</h2>
            <Values
              rows={[
                ["Source type", label(s.type)],
                ["Source date", s.date],
                [s.type === "CSV_ROW" ? "Register row" : "Page or record", s.ordinal],
                ["Validation", label(s.status)],
              ]}
            />
            {s.review_candidates?.map((c,i)=><p key={i}>Unconfirmed observation · {label(c.proposed)} · {label(c.reason)}</p>)}
            {s.type==="PDF_PAGE"&&<div>
              <button aria-expanded={showPdf} onClick={()=>setShowPdf(v=>!v)}>{showPdf?"Close original inspection":"Open original inspection page"}</button>
              {showPdf&&<Suspense fallback={<p>Loading inspection…</p>}>
                <PdfPage documentId={s.evidence_id} citedPage={s.ordinal} fetchDocument={fetchSource} label="Inspection PDF"/>
              </Suspense>}
            </div>}
            {s.row ? (
              <OriginalRow source={{ fields: s.row, ordinal: s.ordinal }} />
            ) : (
              <blockquote>{s.text || "Source text unavailable."}</blockquote>
            )}
          </Card>
        )}
      </Result>
    </>
  );
}
const levels = ["project", "city", "district", "state"];

export function NewAuditReport() {
  const {level} = useParams();
  const {user} = useOfficer();
  const projects = useRecord("projects");
  const [selected, setSelected] = useState("");
  if (!["state","district","city"].includes(level)) return <p>Unknown audit level.</p>;
  const title = level[0].toUpperCase() + level.slice(1);
  const grants = user.assignments.filter(a => levels.indexOf(a.level) >= levels.indexOf(level));
  return <>
    <Go to="briefs">Saved audit reports</Go>
    <h1>{title} audit</h1>
    <Result query={projects}>{rows => {
      const eligible = rows.filter(row => grants.some(a => row[a.level] === a.key));
      const keys = [...new Set(eligible.map(row => row[level]).filter(Boolean))].sort();
      const key = keys.includes(selected) ? selected : keys.length === 1 ? keys[0] : "";
      return <Card>{keys.length ? <>
        <label>{title}<select value={key} onChange={e=>setSelected(e.target.value)}>
          <option value="">Choose {level}</option>
          {keys.map(name=><option key={name}>{name}</option>)}
        </select></label>
        {key && <><p>{eligible.filter(row=>row[level] === key).length} projects in this audit</p>
          <GenerateReport key={level + key} context={{level,key}}/></>}
      </> : <p>Your assignment does not cover a {level} audit.</p>}</Card>;
    }}</Result>
  </>;
}

export function Briefs() {
  const q = useRecord("briefs");
  return (
    <>
      <h1>Saved audit reports</h1>
      <AuditLevels/>
      <Card>
        <Result query={q}>
          {(rows) =>
            rows.length ? (
              <ul>
                {rows.map((r) => (
                  <li key={r.revision_id}>
                    <Go to={"briefs/" + r.revision_id} params={r.case_id?{case:r.case_id}:{}}>
                      {r.case_id ? "Case "+r.case_id : label(r.level)+" audit · "+r.key} · Revision {r.revision_id}
                    </Go>
                  </li>
                ))}
              </ul>
            ) : (
              <p>No case briefs created on this review date.</p>
            )
          }
        </Result>
        <Go to="inbox">Open inbox to review a case</Go>
      </Card>
    </>
  );
}
export function Brief() {
  const { id } = useParams(),
    q = useRecord("briefs/" + encodeURIComponent(id));
  return <Result query={q}>{(b) => <BriefView key={id} b={b} />}</Result>;
}
function BriefView({ b }) {
  const { call, date } = useOfficer(),
    [params] = useSearchParams(),
    facts = b.snapshot.facts,
    base = "briefs/" + b.revision_id;
  const [preview,setPreview]=useState(false);
  const fetchPdf=useCallback((rid,signal)=>call("briefs/"+rid+"/preview",{pdf:true,signal}),[call]);
  const approve = useWrite(() =>
    call(base + "/approve", { body: { expected_sha256: b.sha256, confirmed: true } }),
  );
  const pdf = useMutation({
    mutationFn: () => call(base + "/export", { body: {}, pdf: true }),
    onSuccess: (blob) => {
      const url = URL.createObjectURL(blob),
        a = document.createElement("a");
      a.href = url;
      a.download = "ParyatanDrishti-brief-" + b.revision_id + ".pdf";
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
    },
  });
  if (b.review_date !== date)
    return (
      <Card>
        <h1>Brief revision {b.revision_id}</h1>
        <p>This snapshot belongs to the {b.review_date} review.</p>
        <Go to={base} params={{ review_date: b.review_date }}>
          Open at the saved review date
        </Go>
      </Card>
    );
  return (
    <>
      <Go to="briefs">All case briefs</Go>
      <h1>Weekly Project Review Brief</h1>
      {b.snapshot.officer&&<p>{label(b.snapshot.officer.persona)} officer · {b.snapshot.officer.jurisdiction}
        {" · "+label(b.snapshot.officer.level)+" audit · "+b.snapshot.officer.key}{b.snapshot.officer.case_id && " · Case "+b.snapshot.officer.case_id+" · Event "+b.snapshot.officer.event_id}</p>}
      <Card>
        <h2>{b.scope_label}</h2>
        <Values
          rows={[
            ["Revision", b.revision_id],
            ["State", b.state],
            ["Review date", b.review_date],
            ["Approved by", b.approver_label || "Awaiting approval"],
            ["Milestones", facts.milestones],
            ["Upcoming", facts.upcoming],
          ]}
        />
        <p>{b.snapshot.commentary}</p>
        {b.snapshot.officer?.finding&&<section><h3>{b.snapshot.officer.finding}</h3>
          <p>{b.snapshot.officer.owner} · {label(b.snapshot.officer.next_action)} · {b.snapshot.officer.ack_due || "No active acknowledgement deadline"}</p>
          <Sources refs={b.snapshot.officer.evidence_ids.map(evidence_id=>({evidence_id}))}/></section>}
        <Values
          rows={[
            ["Approved allocation", money(facts.totals.approved_rupees)],
            ["Expenditure", money(facts.totals.spent_rupees)],
          ]}
        />
        {facts.findings.map((f) => (
          <p key={f.key}>
            {f.milestone_id} · {f.issue} · {label(f.classification)}
          </p>
        ))}
        <details>
          <summary>Brief sources ({facts.sources.length})</summary>
          <Sources refs={facts.sources} />
        </details>
        <p>{b.state==="DRAFT"?"Preview the draft and approve this revision when ready.":"Approved revision ready for PDF download."}</p>
        <button onClick={()=>setPreview(v=>!v)} aria-expanded={preview}>{preview?"Close preview":"Preview PDF"}</button>
        {preview&&<Suspense fallback={<p>Loading PDF preview…</p>}><PdfPage key={b.revision_id+b.state}
          documentId={b.revision_id} citedPage={1} fetchDocument={fetchPdf} label="Audit report PDF"/></Suspense>}
        {b.state === "DRAFT" && (
          <button
            disabled={approve.isPending || b.review_date !== date || b.superseded}
            className="op-primary"
            onClick={() => approve.mutate()}
          >
            Approve this revision
          </button>
        )}
        {b.state === "APPROVED" && (
          <button disabled={pdf.isPending} className="op-primary" onClick={() => pdf.mutate()}>
            Download approved PDF
          </button>
        )}
        <ErrorNote error={approve.error || pdf.error} />
        {/^\/(officer|projects)\//.test(params.get("return")||"") && <Link to={params.get("return")}>Return to investigation</Link>}
        {params.get("case") && <Go to={"cases/" + params.get("case")}>Return to case</Go>}
      </Card>
    </>
  );
}
