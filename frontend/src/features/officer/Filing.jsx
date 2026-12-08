import { useRef, useState } from "react";
import { useParams } from "react-router";
import { Card } from "../../components/ui";
import { languages } from "../../lib/workspaceLanguage";
import {
  ErrorNote,
  Go,
  Result,
  Values,
  label,
  money,
  useGo,
  useOfficer,
  useRecord,
  useWrite,
} from "./shared";

const forms = {
  S01: ["Progress Update", "Structural QA"],
  S11: ["Utility Shifting", "Heritage NOC"],
  S12: ["Budget Overrun"],
};
const signals = ["PROGRESS", "OPEN_BLOCKER", "RESOLVED"];
function Language({ value, set }) {
  return (
    <label>
      Report language
      <select value={value} onChange={(e) => set(e.target.value)}>
        {Object.entries(languages).map(([k, v]) => (
          <option key={k} value={k}>
            {v}
          </option>
        ))}
      </select>
    </label>
  );
}
function Fields({ value, set }) {
  const edit = (k, v) => set({ ...value, [k]: v });
  function select(k, title, choices) {
    return (
      <label>
        {title}
        <select
          value={value[k] || ""}
          onChange={(e) =>
            set({ ...value, [k]: e.target.value, ...(k === "form" ? { category: "", signal: "" } : {}) })
          }
        >
          <option value="">Choose…</option>
          {choices.map((v) => (
            <option key={v} value={v}>
              {v}
            </option>
          ))}
        </select>
      </label>
    );
  }
  return (
    <div className="op-grid">
      {select("form", "Form type", Object.keys(forms))}
      {select("category", "Issue category", forms[value.form] ?? Object.values(forms).flat())}
      {select("signal", "Work status", signals)}
      <label>
        Milestone ID
        <input value={value.milestone || ""} onChange={(e) => edit("milestone", e.target.value.trim())} />
      </label>
      <label>
        Observation date
        <input
          type="date"
          value={value.effective || ""}
          onChange={(e) => edit("effective", e.target.value)}
        />
      </label>
      <label>
        Reported amount (₹)
        <input
          type="number"
          min="0"
          max="9007199254740991"
          step="1"
          value={value.reported_amount_rupees ?? ""}
          onChange={(e) => edit("reported_amount_rupees", e.target.value)}
        />
      </label>
      <label>
        Evidence IDs (comma separated)
        <input
          pattern="[0-9 ,]*"
          value={Array.isArray(value.evidence_ids) ? value.evidence_ids.join(", ") : value.evidence_ids || ""}
          onChange={(e) => edit("evidence_ids", e.target.value)}
        />
      </label>
    </div>
  );
}
function payload(f) {
  return {
    ...Object.fromEntries(Object.entries(f).filter(([, v]) => v !== "" && v != null)),
    reported_amount_rupees:
      f.reported_amount_rupees == null || f.reported_amount_rupees === ""
        ? null
        : Number(f.reported_amount_rupees),
    evidence_ids: Array.isArray(f.evidence_ids)
      ? f.evidence_ids
      : String(f.evidence_ids || "")
          .split(",")
          .map((x) => x.trim())
          .filter(Boolean)
          .map(Number),
  };
}
export function Filing() {
  const { call, user } = useOfficer(),
    go = useGo(),
    projects = useRecord("projects");
  const [lang, setLang] = useState(user.language),
    [project, setProject] = useState(""),
    [text, setText] = useState(""),
    [manual, setManual] = useState(false),
    [fields, setFields] = useState({}),
    [urgent, setUrgent] = useState(false);
  const attempt = useRef({});
  const save = useWrite(
    (body) => call("drafts", { body }),
    (d) => go("drafts/" + d.draft_id),
  );
  function submit(e) {
    e.preventDefault();
    const body = {
      text,
      language: lang,
      project: project || projects.data?.[0]?.project,
      urgent_verification: urgent,
      ...(manual ? { fields: payload(fields) } : {}),
    };
    const key = JSON.stringify(body);
    if (attempt.current.key !== key) attempt.current = { key, id: crypto.randomUUID() };
    save.mutate({ ...body, submission_key: attempt.current.id });
  }
  return (
    <>
      <h1>File a field report</h1>
      <Result query={projects}>
        {(items) =>
          items.length ? (
            <Card>
              <form onSubmit={submit}>
                <fieldset disabled={save.isPending}>
                  <div className="op-grid">
                    <label>
                      Assigned project
                      <select
                        aria-describedby="selected-project-name"
                        value={project || items[0].project}
                        onChange={(e) => setProject(e.target.value)}
                      >
                        {items.map((p) => (
                          <option key={p.project} value={p.project}>
                            {p.project} · {p.district}
                          </option>
                        ))}
                      </select>
                    </label>
                    <Language value={lang} set={setLang} />
                  </div>
                  <p id="selected-project-name" className="op-project-name">
                    {items.find((p) => p.project === (project || items[0].project))?.name}
                  </p>
                  <label>
                    Original field report
                    <textarea
                      required
                      maxLength={900}
                      lang={lang}
                      value={text}
                      onChange={(e) => setText(e.target.value)}
                    />
                  </label>
                  <label>
                    Filing method
                    <select
                      value={manual ? "manual" : "guided"}
                      onChange={(e) => setManual(e.target.value === "manual")}
                    >
                      <option value="guided">Guided field extraction</option>
                      <option value="manual">Choose a form manually</option>
                    </select>
                  </label>
                  {manual ? (
                    <Fields value={fields} set={setFields} />
                  ) : (
                    <p>
                      The intake service proposes fields from your wording. You can correct them before
                      filing.
                    </p>
                  )}
                  <label className="op-check">
                    <input type="checkbox" checked={urgent} onChange={(e) => setUrgent(e.target.checked)} />{" "}
                    Request urgent provisional verification
                  </label>
                  <button className="op-primary">Review draft</button>
                </fieldset>
                <ErrorNote error={save.error} />
              </form>
            </Card>
          ) : (
            <p>No project assigned.</p>
          )
        }
      </Result>
    </>
  );
}
export function ReceiptList() {
  const q = useRecord("drafts");
  return (
    <>
      <h1>My reports and receipts</h1>
      <Card>
        <Result query={q}>
          {(rows) =>
            rows.length ? (
              <ul>
                {rows.map((r) => (
                  <li key={r.draft_id}>
                    <Go to={"drafts/" + r.draft_id}>
                      {r.project} · {r.case_id ? "Receipt for case " + r.case_id : "Open draft"} ·{" "}
                      {r.draft_id.slice(0, 8)}
                    </Go>{" "}
                    · revision {r.revision}
                  </li>
                ))}
              </ul>
            ) : (
              <p>No reports filed.</p>
            )
          }
        </Result>
        <Go to="file">File a report</Go>
      </Card>
    </>
  );
}
export function Draft() {
  const { id } = useParams(),
    q = useRecord("drafts/" + encodeURIComponent(id));
  const [conflict, setConflict] = useState(null);
  return (
    <>
      {conflict === id && (
        <p role="alert" className="op-error">
          Another session saved this draft. Review the latest fields and reapply your changes.
        </p>
      )}
      <Result query={q}>
        {(draft) => (
          <DraftView
            key={id + "/" + draft.revision + "/" + !!draft.receipt}
            d={draft}
            saved={() => setConflict(null)}
            stale={() => setConflict(id)}
          />
        )}
      </Result>
    </>
  );
}
function DraftView({ d, saved, stale }) {
  const { call } = useOfficer(),
    [fields, setFields] = useState(d.fields),
    [lang, setLang] = useState(d.language);
  const edit = useWrite(
    () =>
      call("drafts/" + d.draft_id + "/correct", {
        body: { fields: payload(fields), revision: d.revision, language: lang },
      }),
    saved,
    stale,
  );
  const confirm = useWrite(
    () => call("drafts/" + d.draft_id + "/confirm", { body: { revision: d.revision, confirmed: true } }),
    saved,
    stale,
  );
  const dirty = JSON.stringify(payload(fields)) !== JSON.stringify(payload(d.fields)) || lang !== d.language;
  return (
    <>
      <Go to="receipts">My reports and receipts</Go>
      <h1>{d.receipt ? "Filing receipt" : "Review field report"}</h1>
      <Card>
        <p>
          {d.project} · Revision {d.revision}
        </p>
        <h2>Original statement</h2>
        <blockquote lang={d.source_language}>{d.original}</blockquote>
        <p lang={d.language}>{d.message}</p>
        {d.receipt ? (
          <>
            <Values
              rows={[
                ["Receipt", d.draft_id],
                ["Filing status", d.receipt.status],
                ["Case", d.case_id],
                ["Field evidence", d.receipt.evidence_id],
                ["Reported amount", money(d.fields.reported_amount_rupees)],
                ["Case status", label(d.status?.state)],
                ["Effective date", d.status?.effective],
              ]}
            />
            <p lang={d.language}>{d.status?.message}</p>
          </>
        ) : (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              edit.mutate();
            }}
          >
            <fieldset disabled={edit.isPending || confirm.isPending}>
              <h2>Proposed form and fields</h2>
              {d.original_proposal && (
                <details>
                  <summary>Original proposal</summary>
                  <Values
                    rows={Object.entries(d.original_proposal).map(([k, v]) => [
                      label(k),
                      Array.isArray(v) ? v.join(", ") : typeof v === "object" ? JSON.stringify(v) : v,
                    ])}
                  />
                </details>
              )}
              {d.missing.length > 0 && (
                <ul>
                  {d.missing.map((k) => (
                    <li key={k}>
                      {k} · {d.clarifications[k]}
                    </li>
                  ))}
                </ul>
              )}
              <Language value={lang} set={setLang} />
              <Fields value={fields} set={setFields} />
              <button disabled={!dirty}>Save corrections</button>
              <h2>Statement for confirmation</h2>
              <p lang={d.language}>
                {d.reviewed_statement || "Complete the missing fields to review the statement."}
              </p>
              <button
                type="button"
                className="op-primary"
                disabled={dirty || d.missing.length > 0}
                onClick={() => confirm.mutate()}
              >
                Confirm and file
              </button>
            </fieldset>
            <ErrorNote error={edit.error || confirm.error} />
          </form>
        )}
      </Card>
    </>
  );
}
