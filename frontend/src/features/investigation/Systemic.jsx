import {Link} from "react-router";
import {Card} from "../../components/ui";
import {useRead} from "../../services/queries";
import {RequestState} from "../../components/RequestState";
import {projectPath, useInvestigation} from "./navigation";
import {exactMoney} from "./shared";

export function Systemic({compact=false}){
  const view=useInvestigation();
  const q=useRead("/analytics/systemic-patterns",{review_date:view.date});
  const d=q.data?.data;
  return <Card><h2>Systemic Pattern Radar</h2><RequestState query={q}/>{d&&<>
    <p>{d.headline_insight||"No systemic insight for this review."}</p>
    {compact?<Link to={view.link("/risks",{tab:"systemic"})}>Inspect systemic patterns</Link>:<>
      <h3>Responsibility scorecards</h3>{!d.agency_scorecards.length&&<p>No scored entities.</p>}
      <ul className="officer-grid">{d.agency_scorecards.map(row=><li key={row.entity_type+row.entity_name}><strong>{row.entity_name}</strong> · {row.entity_type} · {row.risk_tier}
        <p>{row.projects_count} projects · {row.hidden_green_count} Hidden GREEN ({row.hidden_green_rate_pct}%) · {row.overdue_count} overdue</p>
        <p>{exactMoney(row.rupees_at_risk)} at risk · {row.affected_districts.join(", ")}</p></li>)}</ul>
      <h3>Bottleneck clusters</h3>{!d.bottleneck_clusters.length&&<p>No clusters reported.</p>}
      {d.bottleneck_clusters.map(row=><details className="pattern-theme" key={row.category}><summary>{row.category} · {row.open_blockers} open blockers</summary><p>{row.open_blockers} open blockers across {row.projects_affected} projects · {exactMoney(row.rupees_stalled)} stalled</p>
        <p>{row.districts.join(", ")}</p>{row.sample_project_ids.map(id=><Link className="button" key={id} to={view.link(projectPath(id))}>{id}</Link>)}</details>)}</>}</>}</Card>;
}
