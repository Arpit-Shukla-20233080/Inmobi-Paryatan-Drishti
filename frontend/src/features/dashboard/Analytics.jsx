import {useState} from "react";
import {useQuery} from "@tanstack/react-query";
import {Cell,Pie,PieChart,ResponsiveContainer,Tooltip} from "recharts";
import {read} from "../../services/api";
import {Button,Card,ErrorState,InlineAlert,LoadingState,SectionHeader,formatMoney,formatPercent} from "../../components/ui";
import {budgetSlices,decisionSlices,districtFinances} from "./model";
import {Money} from "../investigation/shared";

function Ring({items,center,label,money=false}) {
  return <div className="analytics-ring-grid">
    <div className="metric-ring" aria-hidden="true"><ResponsiveContainer width="100%" height={145}>
      <PieChart accessibilityLayer={false}><Pie data={items} dataKey="value" innerRadius={48} outerRadius={67} stroke="none" isAnimationActive={false}>
        {items.map(item=><Cell key={item.name} fill={item.color}/>)}</Pie>
        <Tooltip formatter={number=>money?"₹"+Number(number).toLocaleString("en-IN"):number}/></PieChart>
    </ResponsiveContainer><div className="ring-center"><strong>{center}</strong><small>{label}</small></div></div>
    <ul className="chart-summary" aria-label={label+" values"}>{items.map(item=><li key={item.name}>
      <span aria-hidden="true" style={{background:item.color}}/>{item.name}<b>{money?<Money value={item.value}/>:item.value}</b>
    </li>)}</ul>
  </div>;
}

export function Budget({totals,anomalies,alertRecords=false}) {
  const slices=budgetSlices(totals);
  return <Card className="analytics-card" id="financial-analytics">
    <SectionHeader title="Budget overview" description="Portfolio-wide · project-level rupee totals"/>
    {slices?<Ring items={slices} center={formatPercent(totals.utilization_pct)} label="Budget utilization" money/>:
      <div className="budget-fallback"><strong>{formatPercent(totals?.utilization_pct)}</strong><p>Budget utilization</p>
        {totals?.overrun_rupees>0?<InlineAlert>Budget overrun · {formatMoney(totals.overrun_rupees)}</InlineAlert>:
          <p className="muted">A budget proportion is unavailable for these values.</p>}</div>}
    {!alertRecords&&<p className="budget-approved">Approved allocation <strong><Money value={totals?.approved_rupees}/></strong></p>}
    <p className="muted">Financial coverage · {totals?.valid_projects??"—"} of {totals?.total_projects??"—"} projects
      {totals?.totals_scope==="KNOWN_DATA"?" · known data only":""} · {anomalies??"—"} {alertRecords?"financial alert records":"projects over budget"}</p>
  </Card>;
}

export function Decisions({summary}) {
  const slices=decisionSlices(summary);
  return <Card className="analytics-card" id="decision-distribution">
    <SectionHeader title="Milestone decisions" description="Portfolio-wide · one decision per milestone"/>
    {slices?.length?<ul className="decision-bars">{slices.map(item=><li key={item.name}><span>{item.name}</span><div><i style={{width:(100*item.value/summary.total_milestones)+"%",background:item.color}}/></div><b>{item.value}</b></li>)}</ul>:
      <p className="panel-empty">{slices?"No applicable decisions in this review.":"Complete decision distribution unavailable."}</p>}
    <p className="muted">Insufficient-evidence decisions are separate from extraction review candidates.</p>
  </Card>;
}

export function DistrictComparison({projects,reference,geographyKnown,handoverRisks,financialRows,financialOnly=false}) {
  const [expanded,setExpanded]=useState(false);
  const ids=projects.map(p=>p.project_id);
  const query=useQuery({enabled:!financialRows&&expanded&&geographyKnown&&!!reference&&ids.length>0&&ids.length<=50,
    queryKey:["api","/financials/district-comparison",reference?.review_date,reference?.data_revision,ids],
    staleTime:30000,queryFn:async({signal})=>{
      const collected=[];
      for(let start=0;start<ids.length;start+=4) {
        const batch=await Promise.all(ids.slice(start,start+4).map(id=>read(
          "/financials/projects/"+encodeURIComponent(id),{review_date:reference.review_date},signal)));
        if (batch.some((item,i)=>item.review_date!==reference.review_date||item.data.project_id!==ids[start+i]||
            item.meta.source_revision!==reference.meta.source_revision)) throw new Error("District financial inputs are updating.");
        collected.push(...batch.map(item=>item.data));
      }
      return collected;
    }});
  const records=financialRows??query.data;
  const rows=records&&districtFinances(projects,records,handoverRisks);
  return <Card className="analytics-card district-finance">
    <SectionHeader title="District budget comparison" description="Portfolio-wide · one financial record per project"
      action={<Button aria-expanded={expanded} disabled={!reference||!geographyKnown} onClick={()=>setExpanded(!expanded)}>{expanded?"Hide comparison":"Compare districts"}</Button>}/>
    {!geographyKnown&&<p className="panel-empty">District coverage is required for this comparison.</p>}
    {expanded&&geographyKnown&&(!financialRows&&ids.length>50?<InlineAlert>District comparison is unavailable for more than 50 projects.</InlineAlert>:
      !ids.length?<p className="panel-empty">No project records for this comparison.</p>:!financialRows&&query.isPending?<LoadingState label="Loading complete district financial records"/>:
      query.isError?<ErrorState error={query.error} retry={()=>query.refetch()}/>:rows?.length?
        <div className="table-wrap"><table><caption>District financial coverage and weighted utilization</caption><thead><tr>
          {["District","Financial coverage",...(!financialOnly?["Milestones","Confirmed handovers"]:[]),"Approved","Expenditure","Utilization"].map(label=><th scope="col" key={label}>{label}</th>)}</tr></thead>
          <tbody>{rows.map(row=><tr key={row.district}><th scope="row">{row.district}</th>
            <td>{row.complete} of {row.projects} projects</td>{!financialOnly&&<><td>{row.milestones??"Unavailable"}</td><td>{row.confirmed??"Unavailable"}</td></>}
            <td>{row.complete?formatMoney(row.approved):"—"}</td>
            <td>{row.complete?formatMoney(row.spent):"—"}</td><td>{row.utilization==null?"Unavailable":formatPercent(row.utilization)}</td>
          </tr>)}</tbody></table></div>:<p className="panel-empty">Comparable district records unavailable.</p>)}
  </Card>;
}
