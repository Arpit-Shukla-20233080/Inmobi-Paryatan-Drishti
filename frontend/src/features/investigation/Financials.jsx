import {lazy,Suspense} from "react";
import {Link} from "react-router";
import {Button,Card,EmptyState,InlineAlert,LoadingState,PageHeader,Pagination,SectionHeader,StatusBadge,Table,formatPercent} from "../../components/ui";
import {useMapData,useRead,useProjectFinancial} from "../../services/queries";
import {UNMAPPED,projectFacets} from "../../components/mapModel";
import {useLocalGeography} from "../dashboard/Geography";
import {Budget,DistrictComparison} from "../dashboard/Analytics";
import "./investigation.css";
import {investigationsLimit,pageSlice,useRecordBatch} from "./data";
import {projectPath,useInvestigation} from "./navigation";
import {FinancialRecord} from "./FinancialRecord";
import {Money,Utilization,QueryState,SourceLink,WorkspaceMeta,freshTogether,readable} from "./shared";
import {assistantHref} from "../assistant/contracts";

const FinanceChart=lazy(()=>import("./FinanceChart"));

export default function Financials() {
  const {date,riskWindow,params,search,set,link}=useInvestigation();
  const term=search.get("q")||"", district=search.get("district")||"",selected=search.get("project_id");
  const onlyAnomaly=search.get("anomaly")==="yes";
  const geography=useLocalGeography();
  const portfolio=useRead("/financials/summary",{review_date:date});
  const inventory=useMapData("/projects",params);
  const anomalies=useMapData("/risks",{...params,risk_type:"FINANCIAL_ANOMALY"});
  const all=inventory.data?.data.items||[];
  const summaryRows=portfolio.data?.data.projects;
  const hydrated=Array.isArray(summaryRows);
  const legacy=portfolio.isSuccess&&!hydrated;
  const query=useRecordBatch("financials/projects",all.map(p=>p.project_id),{review_date:date},inventory.data,legacy);
  const selectedQuery=useProjectFinancial(selected,date,inventory.data?.data_revision);
  const anomalyIds=new Set((anomalies.data?.data.items||[]).map(row=>row.project_id));
  const aligned=freshTogether(portfolio.data,inventory.data);
  const records=hydrated?new Map(summaryRows.map(row=>[row.project_id,{...row,coverage:row.coverage_status,financial_anomaly:anomalyIds.has(row.project_id)}])):new Map((query.data||[]).map(envelope=>[envelope.data.project_id,envelope.data]));
  const known=all.map(item=>({...item,finance:records.get(item.project_id)}));
  const matchingTerm=term.trim().toLowerCase();
  const filtered=known.filter(project=>(!matchingTerm||[project.project_id,project.name].some(v=>v.toLowerCase().includes(matchingTerm)))&&
    (!district||(district===UNMAPPED?geography.isSuccess&&!geography.data[2][project.district]:project.district===district))&&
    (!onlyAnomaly||project.finance?.financial_anomaly));
  const page=pageSlice(filtered,Number(search.get("page"))||1,8);
  const chart=filtered.flatMap(p=>p.finance?.coverage==="COMPLETE"&&Number.isSafeInteger(p.finance.approved_rupees)&&
    Number.isSafeInteger(p.finance.spent_rupees)?[{...p.finance,district:p.district}]:[]);
  const anomalyCount=freshTogether(inventory.data,anomalies.data)?anomalies.data?.data.items.length:null;
  const columns=[
    {key:"name",label:"Project",render:p=><button type="button" className="link-button" onClick={()=>set({inspect:p.project_id,inspectTab:"financials"})}>
      <strong>{p.project_id}</strong> {p.name}</button>},
    {key:"district",label:"District or region",render:p=>p.district||"Unrecorded"},
    {key:"approved",label:"Approved",render:p=><Money value={p.finance?.approved_rupees}/>},
    {key:"spent",label:"Expenditure",render:p=><Money value={p.finance?.spent_rupees}/>},
    {key:"remaining",label:"Remaining",render:p=><Money value={p.finance?.remaining_rupees}/>},
    {key:"utilization",label:"Utilization",render:p=><Utilization value={p.finance?.utilization_pct}/>},
    {key:"coverage",label:"Coverage",render:p=><>{readable(p.finance?.coverage)}
      {p.finance?.financial_anomaly&&<StatusBadge status="FINANCIAL_ANOMALY"/>}</>},
    {key:"source",label:"Source",render:p=><SourceLink source={p.finance?.citations?.[0]} project={p.project_id}/>},
  ];
  const districts=[...new Set(all.map(item=>item.district).filter(Boolean))].sort();
  return <div className="invest">
    <PageHeader title="Financials" description="Portfolio expenditure, snapshot coverage and project budget exceptions.">
      <WorkspaceMeta envelope={portfolio.data} date={date}/>
      <Link className="button" to={assistantHref({date,riskWindow},{project:selectedQuery.data?.data.project_id,
        preset:"finance",from:"financials"})}>AI Assistant</Link>
    </PageHeader>
    {portfolio.data&&<dl className="finance-totals">
      {[["Approved budget","approved_rupees"],["Total expenditure","spent_rupees"],["Remaining budget","remaining_rupees"],["Budget utilization","utilization_pct"]].map(([label,key])=><div key={key}><dt>{label}</dt><dd>{key==="utilization_pct"?formatPercent(portfolio.data.data[key]):<Money value={portfolio.data.data[key]}/>}</dd></div>)}
    </dl>}
    <div className="invest-finance-grid">
      {portfolio.isPending||portfolio.isError?<QueryState query={portfolio} label="Loading portfolio financials"/>:
        <Budget totals={portfolio.data.data} anomalies={anomalyCount} alertRecords/>}
      <Card><SectionHeader title="Financial anomalies" description="Project and milestone allocation alerts"/>
        {anomalies.isPending||anomalies.isError?<QueryState query={anomalies} label="Loading financial anomalies"/>:
          anomalies.data.data.items.length?<ul className="invest-list">{anomalies.data.data.items.map(risk=><li key={risk.project_id+"/"+(risk.milestone_id||"project")}>
            <button type="button" className="link-button" onClick={()=>set({inspect:risk.project_id,inspectTab:"financials",inspectMilestone:risk.milestone_id})}>{risk.project_id}</button>
            <details><summary>{risk.milestone_id||"Project budget"}</summary><p>{risk.explanation.replace(/(\d+) rupees/g,(_,value)=>"₹"+Number(value).toLocaleString("en-IN"))}</p></details></li>)}</ul>:<p>No applicable financial anomalies.</p>}
      </Card>
    </div>
    <Card className="invest-filters" aria-label="Financial filters">
      <label>Financial project search<input type="search" value={term} placeholder="Project name or ID"
        onChange={e=>set({q:e.target.value,page:null},{replace:true})}/></label>
      <label>District or region<select value={district} onChange={e=>set({district:e.target.value,page:null})}>
        <option value="">All locations</option>{districts.map(item=><option key={item}>{item}</option>)}
        {geography.isSuccess&&<option value={UNMAPPED}>Unmapped projects</option>}</select></label>
      <label>Financial view<select value={onlyAnomaly?"yes":""} onChange={e=>set({anomaly:e.target.value,page:null})}>
        <option value="">All projects</option><option value="yes">Budget overruns</option></select></label>
      <Button onClick={()=>set({q:null,district:null,anomaly:null,page:null,project_id:null})}>Clear filters</Button>
    </Card>
    {selected&&<div className="invest-stack">
      {selectedQuery.isError||selectedQuery.isPending?<QueryState query={selectedQuery} label="Loading project snapshot" missing="Project financial record not found"/>:
        <FinancialRecord record={selectedQuery.data.data}/>}
      <div className="invest-actions"><Link to={link(projectPath(selected),{tab:"financials"})}>Open project intelligence</Link>
        <Button onClick={()=>set({project_id:null})}>Close financial detail</Button></div>
    </div>}
    <Card><SectionHeader title="District budget comparison" description="Approved allocation and expenditure for comparable projects in the current filter"/>
      {query.isError?<QueryState query={query}/>:portfolio.isPending||inventory.isPending||query.isFetching?<LoadingState label="Loading project budgets"/>:legacy&&all.length>investigationsLimit?
        <InlineAlert>The portfolio comparison is unavailable above {investigationsLimit} projects.</InlineAlert>:
        <Suspense fallback={<LoadingState label="Preparing budget chart"/>}><FinanceChart rows={chart}/></Suspense>}
    </Card>
    <Card><SectionHeader title="Project financial comparison"/>
      {portfolio.isError||portfolio.isPending?<QueryState query={portfolio} label="Loading financial summary"/>:hydrated&&inventory.isSuccess&&!aligned?<InlineAlert>Project and financial records are updating to the same revision.</InlineAlert>:onlyAnomaly&&anomalies.isError?<QueryState query={anomalies}/>:onlyAnomaly&&anomalies.isPending?<LoadingState label="Loading budget overruns"/>:legacy&&query.isError?<QueryState query={query}/>:legacy&&query.isFetching?<LoadingState label="Loading project budgets"/>:inventory.isError||inventory.isPending?<QueryState query={inventory} label="Loading registered projects"/>:
        district===UNMAPPED&&geography.isError?<InlineAlert>Location precision is unavailable.</InlineAlert>:
        onlyAnomaly&&query.isError?<InlineAlert>Budget overrun filtering is unavailable.</InlineAlert>:
        onlyAnomaly&&query.isFetching?<LoadingState label="Loading budget overruns"/>:!filtered.length?
        <EmptyState title="No projects match these financial filters"/>:<>
          <Table caption={page.total+" applicable projects"} columns={columns} rows={page.items} getKey={p=>p.project_id}/>
          <Pagination page={page} onChange={offset=>set({page:1+offset/page.limit})}/>
        </>}
    </Card>
    <DistrictComparison financialRows={hydrated?[...records.values()]:undefined} projects={projectFacets(all,geography.data?.[2]||{},[],new Set())} reference={inventory.data}
      geographyKnown={geography.isSuccess} handoverRisks={null} financialOnly/>
  </div>;
}

