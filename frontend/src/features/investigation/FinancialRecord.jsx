import {Card,EmptyState,SectionHeader,StatusBadge,formatPercent} from "../../components/ui";
import {Facts,Money,SourceLink,SourceList,readable} from "./shared";

export function FinancialRecord({record,title}) {
  if(!record) return <Card><EmptyState title="Project financial data unavailable"/></Card>;
  return <Card aria-label={record.project_id+" financial details"}>
    <SectionHeader title={title||"Project financial snapshot"} description={record.project_id}
      action={record.financial_anomaly?<StatusBadge status="FINANCIAL_ANOMALY"/>:null}/>
    <Facts values={[["Approved budget",<Money value={record.approved_rupees}/>],["Expenditure",<Money value={record.spent_rupees}/>],
      ["Remaining budget",<Money value={record.remaining_rupees}/>],["Budget utilization",formatPercent(record.utilization_pct)],
      ["Overrun",<Money value={record.overrun_rupees}/>],["Financial snapshot date",record.source_date],
      ["Financial coverage",readable(record.coverage)],["Recorded owner",record.responsible_owner_role]]}/>
    {record.physical_progress?.length>0&&<section className="invest-progress"><h3>Source-reported physical progress</h3>
      {record.physical_progress.map((item,index)=><div key={index}><p><strong>{formatPercent(item.percent)}</strong> physical progress · {readable(item.scope)} scope</p>
        <SourceLink source={item.citation} project={record.project_id} milestone={item.citation?.fields?.milestone_id} label="View progress evidence"/></div>)}</section>}
    <h3>Financial sources</h3><SourceList refs={record.citations} project={record.project_id}/>
  </Card>;
}

