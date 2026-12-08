import { lazy, Suspense, useState } from "react";
import { Assistant } from "./Assistant";
import { GenerateReport } from "./ReportAction";
import { useParams } from "react-router";
import { Card } from "../../components/ui";
import { useLocation } from "react-router";
import { useLocalGeography } from "../dashboard/Geography";
import { canonicalDistrict } from "../../components/mapModel";
import { Go, Result, Sources, Values, label, money, useGo, useOfficer, useRecord } from "./shared";

const MapView = lazy(() => import("../../components/ProjectMap"));
const levels = ["state", "district", "city", "project"];
const auditPath = (level, key) => "audits/" + level + "/" + encodeURIComponent(key);
function AuditMap({ projects, open }) {
  const geo = useLocalGeography();
  return (
    <Result query={geo}>
      {([state, districts, placements]) => {
        const names = new Set(projects.map((p) => canonicalDistrict(p.district)));
        const groups = [...names]
          .filter((n) => placements[n])
          .map((id) => ({
            id,
            ...placements[id],
            items: projects.filter((p) => canonicalDistrict(p.district) === id),
            counts: {},
            tone: "teal",
          }));
        return (
          <Suspense fallback={<p>Loading map…</p>}>
            <MapView
              state={state}
              districts={districts}
              placements={placements}
              groups={groups}
              ready
              onSelect={(d) => {
                if (names.has(d)) open(d);
              }}
              onReset={() => {}}
            />
          </Suspense>
        );
      }}
    </Result>
  );
}
export function Audit() {
  const { level, key } = useParams(),
    { grant, user } = useOfficer();
  if (!grant) return <p>No active jurisdiction.</p>;
  return (
    <>
      <h1>Jurisdiction audit</h1>
      <nav className="op-actions" aria-label="Assigned audits">
        {user.assignments.map((a) => (
          <Go key={a.level + a.key + a.category} to={auditPath(a.level, a.key)}>
            {a.key} · {a.level}
          </Go>
        ))}
      </nav>
      <AuditScope
        key={(level || grant.level) + "/" + (key || grant.key)}
        level={level || grant.level}
        scopeKey={key || grant.key}
      />
    </>
  );
}
function AuditScope({ level, scopeKey }) {
  const location=useLocation();
  const {grant}=useOfficer();
  const [allEvents,setAllEvents]=useState(false);
  const [financeOpen,setFinanceOpen]=useState(false);
  const figure=value=><a href="#audit-finance-inputs" onClick={()=>setFinanceOpen(true)}>{value}</a>;
  const go = useGo(),
    [map, showMap] = useState(false);
  const q = useRecord(auditPath(level, scopeKey) + (level === "project" ? "?detail=true" : ""));
  return (
    <Result query={q}>
      {(a) => {
        const m = a.metrics,
          f = m.financial_totals,
          rate = m.upcoming_rate,
          next = levels[levels.indexOf(level) + 1];
        const keys = [...new Set(a.projects.map((p) => p[next]).filter(Boolean))].sort();
        return (
          <>
            <nav className="op-actions" aria-label="Audit hierarchy">
              {levels.slice(levels.indexOf(grant.level), levels.indexOf(level)).map(parent=>{
                const labels=[...new Set(a.projects.map(p=>p[parent]).filter(Boolean))];
                return labels.map(k=><Go key={parent+k} to={auditPath(parent,k)}>{k} · {parent}</Go>);
              })}
            </nav>
            <Card>
              <h2>
                {a.scope.key} · {a.scope.level}
              </h2>
              <GenerateReport context={{level,key:scopeKey}}/>
              <Values
                rows={[
                  ["Projects", a.projects.length],
                  ["Approved", figure(money(f.approved_rupees))],
                  ["Spent", figure(money(f.spent_rupees))],
                  ["Remaining", figure(money(f.remaining_rupees))],
                  ["Utilization", figure(f.utilization_pct == null ? "Comparable register amounts unavailable" : f.utilization_pct+"%")],
                  ["Overrun", figure(money(f.overrun_rupees))],
                  ["Coverage", label(f.totals_scope)],
                  ["Upcoming milestones", rate.numerator + " of " + rate.denominator + " evaluated"],
                  ["Upcoming rate", rate.percent == null ? "Unavailable" : rate.percent + "%"],
                  ["Open cases", m.open_cases],
                  ["Provisional verifications", a.provisional_verifications],
                  ["Eligible inspections", m.inspections],
                ]}
              />
              {a.open_events?.length > 0 && (
                <details open>
                  <summary>Open decisions ({a.open_events.length})</summary>
                  <ul>
                    {a.open_events.slice(0,allEvents?undefined:8).map((e) => (
                      <li key={e.event_id}>
                        <Go to={"cases/" + e.case_id} params={{ event: e.event_id, return: location.pathname+location.search }}>
                          Case {e.case_id} · {e.category} · {e.project} · {label(e.state)}
                        </Go>
                        <small>{e.owner || "Vacant"} · {e.ack_due ? "Acknowledge by "+e.ack_due : "Effective event "+e.event_id}{e.deadline && " · Deadline "+e.deadline}</small>
                      </li>
                    ))}
                  </ul>
                  {a.open_events.length>8 && <button onClick={()=>setAllEvents(!allEvents)}>{allEvents?"Show highest priority":"Show all "+a.open_events.length+" decisions"}</button>}
                </details>
              )}
              {a.case_ids.length > 0 && (
                <details>
                  <summary>Case histories ({a.case_ids.length})</summary>
                  <div className="op-actions">
                    {a.case_ids.map((id) => (
                      <Go to={"cases/" + id} key={id}>
                        Case {id}
                      </Go>
                    ))}
                  </div>
                </details>
              )}
              {next && (
                <>
                  <h3>{label(next)} breakdown</h3>
                  <div className="op-links">
                    {keys.map((k) => (
                      <Go key={k} to={auditPath(next, k)}>
                        {k}
                      </Go>
                    ))}
                  </div>
                </>
              )}
              {level === "district" && a.projects.some((p) => !p.city) && (
                <p>City unrecorded · open the project directly below.</p>
              )}
              {level !== "project" && (
                <details>
                  <summary>All eligible projects ({a.projects.length})</summary>
                  <ul>
                    {a.projects.map((p) => (
                      <li key={p.project}>
                        <Go to={auditPath("project", p.project)}>
                          {p.project} · {p.city || "City unrecorded"} · {p.district}
                        </Go>
                      </li>
                    ))}
                  </ul>
                </details>
              )}
              {level === "state" && (
                <>
                  <button onClick={() => showMap(!map)} aria-expanded={map}>
                    District map
                  </button>
                  {map && <AuditMap projects={a.projects} open={(d) => go(auditPath("district", d))} />}
                </>
              )}
            </Card>
            {level!=="project" && financeOpen && <Card><h2 id="audit-finance-inputs">Projects behind these figures</h2>
              <ul>{a.projects.map(p=><li key={p.project}><Go to={auditPath("project",p.project)}>{p.project} · {p.district} · register inputs</Go></li>)}</ul>
            </Card>}
            {level === "project" && (
              <Card>
                <h2>Audit evidence</h2>
                <h3 id="audit-finance-inputs">Approved and spent amounts</h3>
                {a.finances.map(f=><p key={f.project_id}>{f.project_id} · {label(f.coverage)}
                  {f.missing_information?.length>0 && " · "+f.missing_information.join(" · ")}</p>)}
                <Sources refs={a.finances.flatMap((f) => f.citations || [])} />
                <p>Overrun compares registered expenditure with approval. A spending plan through the review date is unavailable.</p>
                <details>
                  <summary>Milestone decisions ({a.milestones.length})</summary>
                  {a.milestones.map((m) => (
                    <section key={m.milestone_id}>
                      <h3>
                        {m.milestone_id} · {m.milestone_name}
                      </h3>
                      <p>
                        {label(m.decision_status)} · {m.effective_due_date ?? "Deadline unavailable"}
                      </p>
                      <Sources refs={m.citations} />
                    </section>
                  ))}
                </details>
                <details>
                  <summary>Risk findings ({a.alerts.length})</summary>
                  {a.alerts.map((r, i) => (
                    <section key={i}>
                      <h3>{label(r.classification)}</h3>
                      <p>{r.explanation}</p>
                      <Sources refs={r.evidence} />
                    </section>
                  ))}
                </details>
                <details>
                  <summary>Eligible inspection pages ({a.inspection_pages.length})</summary>
                  <Sources
                    refs={a.inspection_pages.map((p) => ({
                      ...p,
                      ordinal: p.page,
                      source_type: "PDF_PAGE",
                      filename: "Inspection",
                    }))}
                  />
                </details>
              </Card>
            )}
            <Assistant level={level} scopeKey={scopeKey} />
          </>
        );
      }}
    </Result>
  );
}
