import { useEffect, useState } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Navigate, Route, Routes, useLocation, useNavigate } from "react-router";
import { ClipboardList, FileText, Landmark, MapPinned, LogOut, MessageSquare, Upload } from "lucide-react";
import { Card, DateFilter, PageHeader } from "../../components/ui";
import { scopedOperation } from "../../services/api";
import { useReview } from "../../context";
import {
  Session,
  ErrorNote,
  Go,
  Result,
  useOfficer,
  usePath,
  useRecord,
  label,
  stateName,
  caseReason,
} from "./shared";
import { Filing, ReceiptList, Draft } from "./Filing";
import { CaseDetail, Brief, Briefs, NewAuditReport, Evidence } from "./Review";
import { AssistantPage } from "./Assistant";
import { OperatorUpload } from "./OperatorUpload";
import { Audit } from "./Audit";
import "./officer.css";

function JurisdictionSummary() {
  const { grant } = useOfficer();
  const route = grant ? "audits/" + grant.level + "/" + encodeURIComponent(grant.key) : "";
  const query = useRecord(route, { enabled: !!grant });
  if (!grant) return null;
  return (
    <Card>
      <h2>{grant.key} · jurisdiction review</h2>
      <Result query={query}>
        {(a) => (
          <p>
            {a.projects.length} eligible projects · {a.metrics.upcoming_milestones} upcoming milestones ·{" "}
            {a.metrics.open_cases} open cases
          </p>
        )}
      </Result>
      <Go to={route}>Inspect projects and audit evidence</Go>
    </Card>
  );
}
function Inbox() {
  const q = useRecord("inbox", { refetchInterval: 20000 });
  const [filter, setFilter] = useState("");
  return (
    <>
      <header>
        <h1>Officer inbox</h1>
        <p>Assigned cases on the selected review date</p>
      </header>
      <Result query={q}>
        {(events) => {
          const rank = { REVIEW: 0, VERIFY: 1, ACKNOWLEDGED: 2, RECOMMEND: 3 };
          const ordered = events
            .filter((e) => !filter || e.state === filter)
            .sort(
              (a, b) =>
                rank[a.state] - rank[b.state] ||
                (a.facts.ack_due || "z").localeCompare(b.facts.ack_due || "z") ||
                a.case_id - b.case_id,
            );
          return (
            <>
              <div className="op-metrics">
                {[
                  ["", "Assigned cases"],
                  ["REVIEW", "Require review"],
                  ["VERIFY", "Verify source"],
                  ["RECOMMEND", "Recommendations"],
                ].map(([key, title]) => (
                  <button key={key} aria-pressed={filter === key} onClick={() => setFilter(key)}>
                    <strong>{events.filter((e) => !key || e.state === key).length}</strong>
                    {title}
                  </button>
                ))}
              </div>
              <Card>
                <div className="op-row">
                  <h2>Work queue</h2>
                  <button onClick={() => q.refetch()}>Refresh inbox</button>
                </div>
                {ordered.length ? (
                  <ul className="op-queue">
                    {ordered.map((e) => (
                      <li key={e.case_id}>
                        <div>
                          <span className={"op-badge " + e.state}>
                            {stateName(e.state)} · {label(e.facts.severity)}
                          </span>
                          <h3>
                            <Go to={"cases/" + e.case_id}>
                              Case {e.case_id} · {e.category}
                            </Go>
                          </h3>
                          <p>{caseReason(e)}</p>
                          <small>
                            {e.project} · {e.district}
                          </small>
                        </div>
                        <div>
                          <strong>{e.recipient}</strong>
                          <small>
                            {e.facts.ack_due
                              ? "Acknowledge by " + e.facts.ack_due
                              : "Effective " + e.effective}
                          </small>
                        </div>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p>No assigned cases match this view.</p>
                )}
              </Card>
            </>
          );
        }}
      </Result>
      <JurisdictionSummary />
    </>
  );
}
function SignedIn({ user, token, conversations, end, embedded }) {
  const { date, setDate, riskWindow } = useReview(),
    location = useLocation();
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: { retry: false, staleTime: 10000, networkMode: "always" },
          mutations: { networkMode: "always" },
        },
      }),
  );
  const [controller] = useState(() => new AbortController());
  useEffect(
    () => () => {
      client.clear();
    },
    [client],
  );
  const close = () => {
    controller.abort();
    client.clear();
    conversations.threads.clear();
    conversations.last=null;
    end();
  };
  const call = async (path, opts = {}) => {
    try {
      return await scopedOperation(path, token, {
        ...opts,
        params: { review_date: date, ...opts.params },
        signal: opts.signal ? AbortSignal.any([controller.signal, opts.signal]) : controller.signal,
      });
    } catch (e) {
      if (e.status === 401 && !controller.signal.aborted) close();
      throw e;
    }
  };
  const grant = user.assignments[0],
    contractor = user.role === "contractor";
  const nav = contractor
    ? [
        ["file", "File report", ClipboardList],
        ["receipts", "My receipts", FileText],
      ]
    : [
        ["inbox", "Inbox", ClipboardList],
        ["audits", "Audits", MapPinned],
        ["briefs", "Reports", FileText],
        ["assistant", "AI Assistant", MessageSquare],
        ["uploads", "Operator uploads", Upload],
      ];
  const Content=embedded?"section":"main";
  return (
    <QueryClientProvider client={client}>
      <Session.Provider value={{ user, call, date, grant, conversations, riskWindow:embedded?riskWindow:null }}>
        <div className={embedded?"op-app op-integrated":"op-app"}>
          {!embedded&&<a className="skip" href="#officer-content">
            Skip to work
          </a>}
          <header className="op-bar">
            {!embedded&&<div className="op-brand">
              <img src="/brand.svg" alt="" />
              <div>
                ParyatanDrishti <small>Uttar Pradesh Tourism</small>
              </div>
            </div>}
            <nav aria-label="Officer workspace">
              {nav.map(([to, text, Icon]) => (
                <Go key={to} to={to} aria-current={location.pathname.endsWith("/" + to) ? "page" : undefined}>
                  <Icon size={17} />
                  {text}
                </Go>
              ))}
            </nav>
            <button onClick={close}>
              <LogOut size={15} /> Switch identity
            </button>
          </header>
          <div className="op-scope">
            <div>
              <strong>{user.principal}</strong> · {label(user.role)}
              <small>
                {user.assignments.map((a) => a.key + " (" + a.level + ")").join(", ") ||
                  "No active assignment"}
              </small>
            </div>
            {!embedded&&<DateFilter value={date} onChange={setDate} />}
          </div>
          <Content id="officer-content" tabIndex={-1} className="op-main" key={date}>
            <Routes>
              <Route index element={<Home contractor={contractor} statewide={grant?.level==="state"} />} />
              {contractor ? (
                <>
                  <Route path="file" element={<Filing />} />
                  <Route path="receipts" element={<ReceiptList />} />
                  <Route path="drafts/:id" element={<Draft />} />
                </>
              ) : (
                <>
                  <Route path="assistant" element={<AssistantPage/>}/>
                  <Route path="uploads" element={<OperatorUpload/>}/>
                  <Route path="inbox" element={<Inbox />} />
                  <Route path="cases/:id" element={<CaseDetail />} />
                  <Route path="audits" element={<Audit />} />
                  <Route path="audits/:level/:key" element={<Audit />} />
                  <Route path="evidence/:id" element={<Evidence />} />
                  <Route path="briefs" element={<Briefs />} />
                  <Route path="briefs/new/:level" element={<NewAuditReport />} />
                  <Route path="briefs/:id" element={<Brief />} />
                </>
              )}
              <Route
                path="*"
                element={
                  <>
                    <h1>Outside this role’s workspace</h1>
                    <Go to={nav[0][0]}>Open my workspace</Go>
                  </>
                }
              />
            </Routes>
          </Content>
        </div>
      </Session.Provider>
    </QueryClientProvider>
  );
}
function Home({ contractor, statewide }) {
  const path = usePath();
  return <Navigate replace to={path(contractor ? "file" : statewide ? "audits" : "inbox")} />;
}
export default function OfficerWorkspace({embedded=false,session:dashboardSession,onSession}) {
  const [localSession, setLocalSession] = useState(null),
    [credential, setCredential] = useState(""),
    [busy, setBusy] = useState(false),
    [error, fail] = useState(null);
  const session=embedded?dashboardSession:localSession;
  const login=embedded?onSession:setLocalSession;
  const nav = useNavigate(),
    { date,riskWindow } = useReview();
  async function enter(e) {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    fail(null);
    try {
      const token = credential.trim();
      const user = await scopedOperation("session", token);
      setCredential("");
      login({ user, token, conversations:{threads:new Map(),last:null} });
    } catch (err) {
      fail(err);
    } finally {
      setBusy(false);
    }
  }
  if (session)
    return (
      <SignedIn
        {...session}
        embedded={embedded}
        end={() => {
          login(null);
          nav("/officer?review_date=" + date + (embedded?"&risk_window_days="+riskWindow:""), { replace: true });
        }}
      />
    );
  return (
    <section className={embedded?"op-app op-integrated op-access":"op-login op-app"}>
      {embedded&&<PageHeader title="Officer inbox" description="Sign in to review assigned cases, open jurisdiction audits, or file a field report."/>}
      <Card>
        {!embedded&&<><Landmark size={32} /><p>Directorate of Tourism · Uttar Pradesh</p><h1>Officer workspace</h1></>}
        <form onSubmit={enter}>
          <label>
            Session credential
            <input
              type="password"
              autoComplete="off"
              required
              value={credential}
              onChange={(e) => setCredential(e.target.value)}
            />
          </label>
          <p>Use the credential issued for your contractor or officer assignment.</p>
          <button className="op-primary" disabled={busy}>
            {busy ? "Checking assignment…" : embedded?"Sign in":"Open workspace"}
          </button>
          <ErrorNote error={error} />
        </form>
      </Card>
    </section>
  );
}
