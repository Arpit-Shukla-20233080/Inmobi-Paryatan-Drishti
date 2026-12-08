import {localLabel} from "../lib/workspaceLanguage";
import {Systemic} from "./investigation/Systemic";
import {ReviewReplay} from "./dashboard/ReviewReplay";
import {lazy, Suspense, useEffect, useMemo, useRef, useState} from "react";
import {useQuery, useQueryClient} from "@tanstack/react-query";
import {Link, useNavigate, useSearchParams} from "react-router";
import {assistantHref} from "./assistant/contracts";
import {Building2, CalendarCheck, ChartPie, RefreshCw, ShieldAlert} from "lucide-react";
import {useReview} from "../context";
import {invalidateMonitoring, monitoring, pages, useDashboard} from "../services/queries";
import {categories, groupFacets, projectFacets, UNMAPPED} from "../components/mapModel";
import {Button, Card, EmptyState, ErrorState, FreshnessIndicator, InlineAlert, LoadingState, MetricCard, PageHeader, SectionHeader, StatusBadge, formatPercent} from "../components/ui";
import Geography, {DistrictFilter, useLocalGeography} from "./dashboard/Geography";
import {EvidenceDialog} from "./dashboard/ProjectPanel";
import {Attention, Priority, Timeline} from "./dashboard/Attention";
import {ALL, HANDOVERS, filterProjects, priorityAlerts} from "./dashboard/model";
import {useDashboardRecords} from "./dashboard/useDashboardRecords";
import {AgentCommandQueue} from "./dashboard/AgentCommandQueue";
import "./dashboard/dashboard.css";

const Analytics=lazy(()=>import("./dashboard/Analytics").then(module=>({default:function AnalyticsPanels({summary}){
  const {Budget,Decisions}=module;
  return <><div className="analytics-grid"><Budget totals={summary?.financial_totals} anomalies={summary?.financial_anomalies}/>
    <Decisions summary={summary}/></div></>;
}})));
const DEFAULTS={search:"",category:ALL,register:ALL};

function Filters({filters,change,riskWindow,setRiskWindow,geo,catalog,district,onDistrict,reset,count,ready,unavailable,onRefresh}) {
  return <Card className="dashboard-filters" aria-label="Dashboard filters">
    <div className="filters-controls">
      <DistrictFilter geography={geo.data} projectDistricts={catalog.map(p=>p.district)} district={district} onSelect={onDistrict}/>
      <label>Project search<input type="search" placeholder="Project name or ID" value={filters.search} maxLength={120}
        onChange={event=>change("search",event.target.value)}/></label>
      <label>Monitoring category<select aria-label="Monitoring category" value={filters.category} onChange={event=>change("category",event.target.value)}>
        <option value={ALL}>All categories</option><option value={HANDOVERS}>Confirmed handover risks</option>
        {categories.filter(([key])=>key!=="UNKNOWN").map(([key,label])=><option key={key} value={key}>{label}</option>)}
        <option value="FINANCIAL_ANOMALY">Financial anomaly</option>
      </select></label>
      <label>Original register status<select aria-label="Original register status" value={filters.register} onChange={event=>change("register",event.target.value)}>
        <option value={ALL}>Any register status</option>
        {["GREEN","AMBER","RED","UNKNOWN"].map(status=><option key={status} value={status}>{status}</option>)}
      </select></label>
      <label>Risk window<select aria-label="Risk window" value={riskWindow} onChange={event=>setRiskWindow(Number(event.target.value))}>
        {[7,14,21,30].map(days=><option key={days} value={days}>{days} days</option>)}
      </select></label>
    </div>
    <div className="filters-summary"><p aria-live="polite">{unavailable?"Project view unavailable":ready?
      <><strong>{count}</strong> matching projects · map and alerts follow these filters</>:"Project view updating"}</p>
      <div><Button onClick={reset}>Reset filters</Button>
      <Button onClick={onRefresh}><RefreshCw size={14}/> Refresh data</Button></div></div>
  </Card>;
}

function MilestoneRegister({projects,params,reference,generation,onProject,onClose}) {
  const query=useQuery({queryKey:["api","/milestones/view",generation,params,projects.map(p=>p.project_id)],
    enabled:projects.length>0&&projects.length<=100,queryFn:async({signal})=>{
      const rows=[];
      for(let start=0;start<projects.length;start+=4) {
        const results=await Promise.all(projects.slice(start,start+4).map(p=>pages(
          "/projects/"+encodeURIComponent(p.project_id)+"/milestones",params,signal)));
        if(results.some(r=>r.meta.source_revision!==reference.meta.source_revision||r.review_date!==reference.review_date))
          throw new Error("Milestone inventory is updating.");
        rows.push(...results.flatMap(r=>r.data.items));
      }
      return rows;
    }});
  return <Card className="analytics-card" id="milestone-view">
    <SectionHeader title="Milestones in this project view" description="Applicable milestone decisions"
      action={<Button onClick={onClose}>Close milestone list</Button>}/>
    {projects.length===0?<p>No matching projects.</p>:projects.length>100?<p>Choose a smaller project scope to list milestones.</p>:
      query.isPending?<LoadingState label="Loading milestone decisions"/>:query.isError?<ErrorState error={query.error}/>:
      <div className="table-wrap"><table><caption>{query.data.length} applicable milestone records</caption>
        <thead><tr>{["Milestone","Register","Monitoring","Effective deadline"].map(c=><th key={c} scope="col">{c}</th>)}</tr></thead>
        <tbody>{query.data.map(m=><tr key={m.milestone_id}><th scope="row"><button type="button" className="link-button"
          onClick={()=>onProject(m.project_id,m.milestone_id)}>{m.milestone_id}</button> {m.milestone_name}</th>
          <td><StatusBadge status={m.original_register_status}/></td><td><StatusBadge status={m.derived_monitoring_status}/></td>
          <td>{m.effective_due_date||"Unavailable"}</td></tr>)}</tbody></table></div>}
  </Card>;
}

function jump(id) {
  window.requestAnimationFrame(()=>document.getElementById(id)?.scrollIntoView?.({block:"nearest"}));
}

export default function Overview({mapOnly=false}) {
  const {language,date,riskWindow,setRiskWindow,district,setDistrict,selected,setSelected,filters,setFilters,setCopilotOpen}=useReview();
  const label=key=>localLabel(language,key);
  const client=useQueryClient(), [evidence,setEvidence]=useState(null),
    [milestones,setMilestones]=useState(false);
  const navigate=useNavigate();
  const [historyOpen,setHistoryOpen]=useState(false);
  const [toolsOpen,setToolsOpen]=useState(false);
  const [queue,setQueue]=useState(false);
  const params=monitoring(date,riskWindow),summary=useDashboard(params);
  const fortnight=useDashboard(monitoring(date,14));
  const observed=summary.data?.review_date===date?summary.data:undefined;
  const reference=observed?.lastPublished||observed;
  const records=useDashboardRecords(params,filters,summary.isError?null:reference);
  const geo=useLocalGeography();
  const [search,setSearch]=useSearchParams();
  const incomingProject=mapOnly?search.get("project_id"):null;
  const incomingDistrict=search.get("district");
  useEffect(()=>{if(incomingDistrict)setDistrict(incomingDistrict);},[incomingDistrict,setDistrict]);
  const incomingMilestone=search.get("milestone_id");
  const appliedMapContext=useRef(null);
  const placements=geo.data?.[2];
  const all=useMemo(()=>projectFacets(records.catalog,placements||{},[],new Set()),[records.catalog,placements]);
  const models=useMemo(()=>projectFacets(records.catalog.filter(p=>records.registered?.has(p.project_id)),placements||{},
    [...records.flags,...records.finance],records.noRiskIds,records.uncertainIds),
    [records.catalog,records.registered,placements,records.flags,records.finance,records.noRiskIds,records.uncertainIds]);
  const visible=useMemo(()=>filterProjects(models,{...filters,district:district||ALL}),[models,filters,district]);
  const model=useMemo(()=>groupFacets(visible),[visible]);
  const chosen=visible.find(p=>p.project_id===selected);
  useEffect(()=>{
    const key=[incomingProject,incomingMilestone].join("/");
    if (!incomingProject) {appliedMapContext.current=null;return;}
    if (appliedMapContext.current===key||!geo.isSuccess) return;
    const project=all.find(item=>item.project_id===incomingProject);
    if (!project) return;
    appliedMapContext.current=key;
    setFilters(DEFAULTS);
    setDistrict(project.location?project.district:UNMAPPED);
    setSelected(incomingProject);
    setSearch(prev=>{const next=new URLSearchParams(prev);next.set("inspect",incomingProject);if(incomingMilestone) next.set("inspectMilestone",incomingMilestone);return next;},{replace:true});
  },[all,geo.isSuccess,incomingProject,incomingMilestone,setDistrict,setFilters,setSelected,setSearch]);
  useEffect(()=>{
    if(selected&&records.matchedReady&&!records.loading&&!records.updateGap&&geo.isSuccess&&!chosen) setSelected(null);
  },[selected,records.matchedReady,records.loading,records.updateGap,geo.isSuccess,chosen,setSelected]);
  const ids=new Set(visible.map(p=>p.project_id));
  const alerts=priorityAlerts(records.flags,ids,filters.category);
  const finances=records.finance.filter(r=>ids.has(r.project_id));
  const d=reference?.data;
  const mapUnavailable=summary.isError||records.projectError||records.updateGap;
  const riskUnavailable=mapUnavailable||records.riskError;
  const freshness=summary.isError?(reference?"STALE":"UNAVAILABLE"):observed?.freshness_status||"UNKNOWN";
  const covered=all.filter(p=>p.location).length;

  function change(key,value){setFilters(last=>({...last,[key]:value}));}
  function districtSelect(value) {
    setDistrict(value);
    setSearch(prev=>{const next=new URLSearchParams(prev);if(value)next.set("district",value);else next.delete("district");next.delete("project_id");next.delete("milestone_id");return next;},{replace:true});
    if(selected&&value&&!(value===UNMAPPED?!chosen?.location:chosen?.district===value)) setSelected(null);
  }
  function focus(project,milestone) {
    const row=models.find(p=>p.project_id===project);
    if(!row) return;
    if(geo.isSuccess) setDistrict(row.location?row.district:UNMAPPED);

    setSelected(project);
    const next=new URLSearchParams(search);
    next.set("inspect",project);
    if(geo.isSuccess)next.set("district",row.location?row.district:UNMAPPED);
    if(milestone) next.set("inspectMilestone",milestone); else next.delete("inspectMilestone");
    setSearch(next);
  }
  function reset() {
    setFilters(DEFAULTS);setDistrict(null);setSelected(null);setMilestones(false);setSearch(prev=>{const next=new URLSearchParams(prev);for(const key of ["district","project_id","milestone_id"])next.delete(key);next.set("risk_window_days","14");return next;},{replace:true});
  }
  function chooseCategory(value) {change("category",value);jump("geography");}
  function allProjects() {navigate("/projects?review_date="+date+"&risk_window_days="+riskWindow);}
  const displayDate=new Intl.DateTimeFormat("en-IN",{dateStyle:"long",timeZone:"UTC"}).format(new Date(date+"T00:00:00Z"));
  return <div className={"phase16 "+(mapOnly?"map-workspace":"")}>
    <PageHeader title={mapOnly?"Project Map":"Portfolio Overview"}
      description={displayDate+" · "+riskWindow+"-day inclusive handover window"}>
      <div className="page-labels"><span className="synthetic"><span/>Synthetic data</span><FreshnessIndicator status={freshness}/>
        <Link className="button" to={assistantHref({date,riskWindow},{project:chosen?.project_id,
          preset:chosen?"explain":"handovers",from:mapOnly?"map":"overview"})}>AI Assistant</Link>
        {!mapOnly&&<Link className="button" to={"/reports?tab=create&review_date="+date+"&risk_window_days="+riskWindow}>Create portfolio brief</Link>}</div>
    </PageHeader>
    {summary.isPending&&<LoadingState/>}
    {summary.isError&&<ErrorState error={summary.error} retry={()=>summary.refetch()}/>}
    {observed&&observed.freshness_status!=="CURRENT"&&<InlineAlert>Monitoring is {observed.freshness_status.toLowerCase()} for this review.
      {observed.lastPublished&&" Showing the last published portfolio and map decisions."}</InlineAlert>}
    {records.updateGap&&<InlineAlert>Some records are updating to the dashboard revision.</InlineAlert>}
    {d?.total_projects===0&&<Card><EmptyState title="No projects for this review"/></Card>}
    {!!d&&!mapOnly&&<><p className="portfolio-label">Portfolio-wide totals</p>
      <div className="metrics" aria-label="Portfolio metrics">
        <MetricCard label="Total projects" value={d.total_projects} detail={(d.total_milestones??"—")+" stages"} icon={Building2} onClick={allProjects}
          active={!district&&filters.category===ALL&&filters.register===ALL&&!filters.search}/>
        <MetricCard label="Upcoming handover risks" value={fortnight.data?.data.upcoming_milestones} detail="Within 14 days" icon={CalendarCheck} tone="amber"
          active={filters.category===HANDOVERS} onClick={()=>{setRiskWindow(14);chooseCategory(HANDOVERS);}}/>
        <MetricCard label="Hidden GREEN risks" value={d.hidden_green_milestones} icon={ShieldAlert} tone="red"
          active={filters.category==="HIDDEN_HANDOVER_RISK"} onClick={()=>chooseCategory("HIDDEN_HANDOVER_RISK")}/>
        <MetricCard label="Budget utilization" value={formatPercent(d.financial_totals?.utilization_pct)} icon={ChartPie}
          onClick={()=>navigate("/financials?review_date="+date+"&risk_window_days="+riskWindow)}/>
      </div></>}

    <div className="dashboard-main">
      <Geography geo={geo} model={model} all={all} visible={visible} covered={covered} selected={selected} district={district}
        toolbar={<details className="map-filter-menu"><summary>{label("Filters")} {([filters.search,district,filters.category!==ALL,filters.register!==ALL,riskWindow!==14].filter(Boolean).length || "")}</summary><Filters filters={filters} change={change} riskWindow={riskWindow} setRiskWindow={setRiskWindow}
      geo={geo} catalog={records.catalog} district={district} onDistrict={districtSelect} reset={reset}
      count={visible.length} ready={records.matchedReady} unavailable={summary.isError||records.projectError}
      onRefresh={()=>{summary.refetch();invalidateMonitoring(client);}}/></details>}
        fullMap={mapOnly} date={date} riskWindow={riskWindow} onSelect={districtSelect} onProject={focus} loading={records.loading} unavailable={mapUnavailable}>
      </Geography>
      {!mapOnly&&<section className="review-queue"><header><p className="kicker">{label("Handover monitoring")}</p><h2>{label("Priority queue")}</h2></header>
        {riskUnavailable || records.loading ? <p className="queue-empty">{riskUnavailable?"Priority alerts unavailable for this revision.":"Loading priority alerts…"}</p>:
          alerts.length ? <ol>{alerts.slice(0,5).map((r,i)=><li key={[r.project_id,r.milestone_id,r.blocker_id,i].join("/")}>
            <button onClick={()=>focus(r.project_id,r.milestone_id)}><span className={"queue-rail "+(r.classification==="HIDDEN_HANDOVER_RISK"?"critical":"")}/>
            <span><strong>{r.milestone_id}</strong><small>{all.find(p=>p.project_id===r.project_id)?.district||"District unavailable"} · {r.classification==="HIDDEN_HANDOVER_RISK"?"Hidden GREEN":"Handover risk"}</small></span>
            <b>{r.days_remaining==null?"—":r.days_remaining+"d"}</b></button></li>)}</ol>:<p className="queue-empty">No matching handover alerts.</p>}
        <div className="queue-links"><Link to={"/risks?category=HANDOVERS&review_date="+date+"&risk_window_days="+riskWindow}>{label("Open Risk Radar")} →</Link>
          <Link to={"/officer?review_date="+date+"&risk_window_days="+riskWindow}>Review assigned cases →</Link></div></section>}
    </div>
    {!mapOnly&&<div className="review-tools"><details onToggle={event=>setHistoryOpen(event.currentTarget.open)}><summary>{label("Review history")}</summary>{historyOpen&&<ReviewReplay/>}</details>
      <Button onClick={()=>setMilestones(v=>!v)}>Milestone register</Button>
      <Button aria-expanded={toolsOpen} onClick={()=>setToolsOpen(!toolsOpen)}>{label("Portfolio investigations")}</Button></div>}
    {!mapOnly&&toolsOpen&&<div className="investigation-tools"><Systemic compact/><div className="filter-bar"><Button onClick={()=>setQueue(false)}>Contradiction diffs</Button><Button onClick={()=>setQueue(true)}>Pending approvals</Button></div>
      {queue?<AgentCommandQueue date={date} district={district} onOpenCopilot={()=>setCopilotOpen?.(true)}/>:<Priority alerts={alerts} freshness={freshness} unavailable={riskUnavailable} loading={records.loading} onFocus={focus} onEvidence={setEvidence}/>}
      <Attention financials={finances} review={records.review} summary={d} date={date} generation={records.generation} reference={reference} onFocus={focus} onEvidence={setEvidence} unavailable={mapUnavailable||records.financialError||records.loading}/>
      <Timeline alerts={alerts} window={riskWindow} onFocus={focus} unavailable={riskUnavailable||records.loading}/></div>}
    {milestones&&reference&&!mapOnly&&<MilestoneRegister projects={visible} params={params} reference={reference}
      generation={records.generation} onProject={focus} onClose={()=>setMilestones(false)}/>}
    {!mapOnly&&<Suspense fallback={<LoadingState label="Preparing financial charts"/>}>
      <Analytics summary={d}/>
    </Suspense>}
    {evidence&&<EvidenceDialog id={evidence} date={date} onClose={()=>setEvidence(null)}/>}
  </div>;
}
