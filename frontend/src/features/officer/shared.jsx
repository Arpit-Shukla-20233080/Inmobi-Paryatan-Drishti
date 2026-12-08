import { createContext, useContext } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useLocation, useNavigate } from "react-router";
import { LoadingState } from "../../components/ui";

export const Session = createContext(null);
export const useOfficer = () => useContext(Session);
export const label = (v) => (v == null ? "Unavailable" : String(v).replaceAll("_", " ").toLowerCase());
export const money = (v) => (v == null ? "Unavailable" : "₹" + Number(v).toLocaleString("en-IN"));
const states = {
  REVIEW: "Requires review",
  VERIFY: "Verify source",
  RECOMMEND: "Recommendation",
  ACKNOWLEDGED: "Acknowledged",
  RESOLVED: "Resolved",
};
export function stateName(state) {
  return states[state] ?? label(state);
}
export function caseReason(event) {
  const input = event.facts.inputs || {};
  if (input.explanation) return input.explanation;
  if (input.days_remaining != null)
    return [
      label(input.blocker_state) + " blocker",
      input.days_remaining + " days to deadline",
      input.deadline,
    ]
      .filter(Boolean)
      .join(" · ");
  return input.reason || event.message;
}
export function useRecord(path, options = {}) {
  const { call, date } = useOfficer();
  return useQuery({
    queryKey: ["scoped", date, path],
    queryFn: ({ signal }) => call(path, { signal }),
    ...options,
  });
}
export function useWrite(task, success, onConflict) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: task,
    onSuccess: async (data) => {
      await client.invalidateQueries({ queryKey: ["scoped"] });
      success?.(data);
    },
    onError: (error) => {
      if (error.status === 409) {
        onConflict?.();
        client.invalidateQueries({ queryKey: ["scoped"] });
      }
    },
  });
}
export function usePath() {
  const { date, riskWindow } = useOfficer();
  return (path, extra = {}) =>
    "/officer/" + path + "?" + new URLSearchParams({ review_date: date, ...(riskWindow?{risk_window_days:riskWindow}:{}), ...extra });
}
export function useGo() {
  const nav = useNavigate(),
    path = usePath();
  return (to, extra) => nav(path(to, extra));
}
export function Go({ to, children, params, ...props }) {
  const path = usePath();
  return (
    <Link {...props} to={path(to, params)}>
      {children}
    </Link>
  );
}
export function SourceLink({ id, children }) {
  const loc = useLocation();
  return (
    <Go to={"evidence/" + id} params={{ return: loc.pathname + loc.search }}>
      {children || "Evidence #" + id}
    </Go>
  );
}
export function ErrorNote({ error }) {
  if (!error) return null;
  const msg = error.code === "REPORT_MONITORING_NOT_CURRENT"
    ? "Monitoring is incomplete. Check the processing job and any evidence awaiting review, then retry when monitoring is current."
    : error.status === 403
      ? "Access denied for this assignment."
      : error.status === 409
        ? "This record changed. Review the latest saved version before continuing."
        : error.status === 404
          ? "Record unavailable in this workspace or on this date."
          : error.message;
  return (
    <p className="op-error" role="alert">
      {msg} {error.code && <small>{error.code}</small>}
    </p>
  );
}
export function Result({ query, children }) {
  if (query.isError)
    return (
      <>
        <ErrorNote error={query.error} />
        <button onClick={() => query.refetch()}>Retry</button>
      </>
    );
  if (!query.isSuccess) return <LoadingState label="Loading scoped records" />;
  return children(query.data);
}
export function Values({ rows }) {
  return (
    <dl className="op-facts">
      {rows.map(([key, value]) => (
        <div key={key}>
          <dt>{key}</dt>
          <dd>{value ?? "Unavailable"}</dd>
        </div>
      ))}
    </dl>
  );
}
export function Sources({ refs = [] }) {
  const unique = [...new Map(refs.filter((r) => r?.evidence_id).map((r) => [r.evidence_id, r])).values()];
  return unique.length ? (
    <ul className="op-sources">
      {unique.map((r) => (
        <li key={r.evidence_id}>
          <SourceLink id={r.evidence_id}>
            {r.filename ?? r.source_filename ?? "Evidence"} #{r.evidence_id}{r.fields?.milestone_id && " · "+r.fields.milestone_id}
            {r.ordinal
              ? " · " +
                (r.source_type === "PDF_PAGE" ? "page " : r.source_type === "CSV_ROW" ? "row " : "record ") +
                r.ordinal
              : ""}
          </SourceLink>
        </li>
      ))}
    </ul>
  ) : (
    <p>No linked sources on this date.</p>
  );
}
