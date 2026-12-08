import {Link} from "react-router";
import {EvidenceReference,StatusBadge} from "../../components/ui";
import {positiveId} from "../investigation/navigation";

export function reportPath(report,revision) {
  if(!positiveId(report)||!positiveId(revision)) throw new TypeError("Invalid report revision");
  return "/reports/"+report+"/revisions/"+revision;
}

export function reportTime(value) {
  return value?new Intl.DateTimeFormat(undefined,{dateStyle:"medium",timeStyle:"short"}).format(new Date(value)):"Unrecorded";
}

export function status(row) {
  const approved=!!row.approved_at;
  const text=approved?"Approved":row.needs_refresh?"Needs refresh":row.state==="ARCHIVED"?"Archived":"Draft";
  return <><StatusBadge label={text} status={approved?"CURRENT":row.needs_refresh?"STALE":"UNKNOWN"}/>
    {row.superseded&&<small>Earlier revision</small>}</>;
}

export function EvidenceLink({source,record,context,compact=false}) {
  const {evidence_id,source_type,filename,source_date,ordinal,project_id,milestone_ids}=source;
  const fields={report:record.report_id,report_revision:record.revision_id,source_ref:source.number,
    review_date:record.review_date,risk_window_days:record.risk_window_days,project_id,
    milestone_id:milestone_ids.length===1?milestone_ids[0]:null};
  return <Link to={context.link("/evidence/"+evidence_id,fields)} aria-label={compact?"Open source "+source.number+" "+filename+
    (source_type==="PDF_PAGE"?" page ":" row ")+ordinal:undefined}>
    {compact?"["+source.number+"]":<EvidenceReference label={"["+source.number+"]"} source={{source_type,source_filename:filename,
      source_effective_date:source_date,ordinal,evidence_id,project_id,applicable_milestone_ids:milestone_ids}}/>}
  </Link>;
}

export function reportError(error) {
  const hints={
    LOCAL_OPERATOR_REQUIRED:"Enter the configured local operator token.",
    LOCAL_REPORT_ACCESS_REQUIRED:"Open Reports from the configured loopback workspace.",
    REPORT_REVISION_CONFLICT:"The reviewed revision changed. Open the newest revision before trying again.",
    REPORT_DRAFT_STALE:"Monitoring has changed. Refresh this brief and review its new findings before approval.",
    REPORT_MONITORING_NOT_CURRENT:"Monitoring is still processing or incomplete. Check Data Centre before generating a brief.",
    REPORT_ONE_PAGE_LIMIT:"This brief exceeds one readable page. Choose a narrower scope, fewer priority findings or shorter commentary.",
    REPORT_ARTIFACT_UNAVAILABLE:"The approved PDF is missing or damaged. Generate it again from the same approved revision.",
    REPORT_ARTIFACT_WRITE_FAILED:"The approved revision is saved. Check local report storage and retry PDF generation.",
    REPORT_SCOPE_NOT_FOUND:"The requested project, district or milestone does not match the current register.",
    REPORT_RISK_OUT_OF_SCOPE:"The selected alert does not match this review date and monitoring window.",
    REPORT_PDF_UNSUPPORTED_TEXT:"The PDF font cannot render some of this text. Review the source or shorten the officer commentary.",
  };
  return hints[error?.code]||error?.message||"The report request failed.";
}
