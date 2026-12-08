import { ProjectReportAction } from "../officer/ReportAction";
import {localLabel} from "../../lib/workspaceLanguage";
import {TriageButton} from "../dashboard/ProjectPanel";
import {ProjectIntelligence} from "./Intelligence";
import {Link,useParams} from "react-router";
import {Card,EmptyState,InlineAlert,LoadingState,PageHeader,SectionHeader,StatusBadge,Tabs,formatPercent} from "../../components/ui";
import {UNMAPPED} from "../../components/mapModel";
import {useLocalGeography} from "../dashboard/Geography";
import {useMapData,useProject,useRead} from "../../services/queries";
import {useMilestoneInventory} from "./data";
import {projectPath,useInvestigation} from "./navigation";
import {Facts,Money,QueryState,SourceList,WorkspaceMeta,freshTogether,readable} from "./shared";
import {BlockerHistory,StatusComparison,Timeline,milestoneEvents} from "./Timeline";
import {FinancialRecord} from "./FinancialRecord";
import {EvidenceComparison} from "./Evidence";
import {assistantHref} from "../assistant/contracts";
import "./investigation.css";

const tabs=[["overview","Overview"],["milestones","Milestones"],["blockers","Blocker history"],["financials","Financials"],["evidence","Evidence"],["simulator","Delay simulator"],["precedents","Precedents"],["actions","Actions"]]
  .map(([value,label])=>({value,label}));

function MilestoneList({items,chosen,onSelect}) {
  if(!items.length) return <EmptyState title="No milestones for this review"/>;
  return <ul className="invest-milestone-list">{items.map(item=><li key={item.milestone_id}>
    <button type="button" aria-pressed={item.milestone_id===chosen} onClick={()=>onSelect(item.milestone_id)}>
      <strong>{item.milestone_id}</strong><span>{item.milestone_name||"Description unavailable"}</span>
      <StatusBadge status={item.derived_monitoring_status}/>
    </button></li>)}</ul>;
}

export function MilestoneInvestigation({decision,histories,link}) {
  const alerts=decision.alerts||[];
  return <div className="invest-stack"><Card>
    <SectionHeader title={decision.milestone_id} description={decision.milestone_name} />
    <StatusComparison status={decision.original_register_status} derived={decision.derived_monitoring_status}
      referenceDate={decision.register_update} refs={decision.source_citations} explanation={decision.reasons?.join(" ")}
      project={decision.project_id} milestone={decision.milestone_id}/>
    <Facts values={[
      ["Source classification",decision.handover==null?null:decision.handover?"Handover milestone":"Other milestone"],
      ["Planned deadline",decision.planned_due_date],["Verified revised deadline",decision.revised_due_date],
      ["Effective deadline",decision.effective_due_date],["Days remaining",decision.days_remaining],
      ["Recorded owner",decision.responsible_owner_role],["Completion",readable(decision.completion)],
      ["Evidence coverage",readable(decision.evidence_coverage_status)],
    ]}/>
    {decision.blockers?.length>0&&<div className="invest-labels">{decision.blockers.map(blocker=><span key={blocker.blocker_id}>
      <StatusBadge status={blocker.state}/> {blocker.issue}</span>)}</div>}
    {!!decision.missing_information?.length&&<InlineAlert>{decision.missing_information.join(" ")}</InlineAlert>}
    <div className="invest-actions">{alerts.map(alert=><Link key={alert.classification+alert.blocker_id} className="button"
      to={link("/risks",{project_id:decision.project_id,milestone_id:decision.milestone_id,risk_id:alert.risk_id,
        classification:alert.classification,blocker_id:alert.blocker_id})}>Investigate {readable(alert.classification)}</Link>)}</div>
    <h3>Supporting sources</h3><SourceList refs={decision.source_citations} project={decision.project_id} milestone={decision.milestone_id}/>
  </Card><Card><SectionHeader title="Milestone timeline" description="Source-effective chronology and applicable monitoring evaluation"/>
    <Timeline events={milestoneEvents(decision,histories)} project={decision.project_id}/></Card></div>;
}

export default function Project({drawerId}={}) {
  const route=useParams();
  const projectId=drawerId||route.projectId;
  const {date,riskWindow,language,params,search,set:update,link}=useInvestigation();
  const requested=search.get(drawerId?"inspectMilestone":"milestone_id");
  const requestedTab=search.get(drawerId?"inspectTab":"tab");
  const tab=tabs.some(item=>item.value===requestedTab)?requestedTab:requested?"milestones":"overview";
  function set(fields) {
    if(!drawerId) return update(fields);
    const mapped={};
    if("milestone_id" in fields) mapped.inspectMilestone=fields.milestone_id;
    if("tab" in fields) mapped.inspectTab=fields.tab;
    update(mapped,{replace:true});
  }
  const query=useProject(projectId,{...params,limit:50});
  const reference=query.data;
  const geo=useLocalGeography();
  const inventory=useMilestoneInventory(projectId,params,reference?.data.milestones.next_offset!=null?reference:null);
  const project=reference?.data;
  const items=inventory.data||project?.milestones.items||[];
  const chosen=items.find(item=>item.milestone_id===requested)||items.find(item=>item.upcoming_handover_flag)||items[0];
  const blockers=useMapData("/blockers",{...params,project_id:projectId},{enabled:!!project,generation:reference?.data_revision});
  const histories=freshTogether(reference,blockers.data)?blockers.data?.data.items||[]:[];
  const decision=useRead("/milestones/"+encodeURIComponent(chosen?.milestone_id||""),{...params,project_id:projectId},
    {enabled:!!chosen&&["milestones","evidence"].includes(tab),generation:reference?.data_revision});
  const applicable=decision.data?.data.milestone_id===chosen?.milestone_id&&freshTogether(reference,decision.data)?decision.data?.data:null;
  const comparison=applicable&&applicable.source_citations;
  function select(id) {set({milestone_id:id,tab:"milestones"});}

  if(!project||query.isError) return <div className="invest"><PageHeader title="Project details"/>
    <QueryState query={query} label="Loading project intelligence" missing="Project not found"/><Link to={link("/projects")}>Return to projects</Link></div>;

  const complete=items.length===project.milestone_count;
  const historyReady=!!blockers.data&&freshTogether(reference,blockers.data);
  const mapped=!!geo.data?.[2]?.[project.district];
  const financial=project.financial;
  const scope={project_id:projectId,milestone_id:chosen?.milestone_id};
  return <div className="invest">
    <PageHeader title={project.name} description={[project.project_id,project.district||"Location unrecorded",
      geo.isSuccess?(mapped?"Representative district location":"Unmapped"):"Location precision unavailable"].join(" · ")}>
      <WorkspaceMeta envelope={reference} date={date}/>
    </PageHeader>
    {drawerId&&<Link className="drawer-full-link" to={link(projectPath(projectId),{tab,milestone_id:requested})}>{localLabel(language,"Open full page")} ↗</Link>}
    {(!drawerId||tab==="actions")&&<div className="invest-actions"><Link to={link("/projects")}>Project directory</Link>
      <Link to={link("/map",scope)}>Show on project map</Link>
      <Link to={link("/officer/audits/project/"+encodeURIComponent(projectId))}>Open project audit</Link>
      <Link to={link("/risks",{project_id:projectId})}>Project risks</Link>
      <ProjectReportAction project={projectId}/>
      <Link className="button" to={assistantHref({date,riskWindow},{project:projectId,milestone:tab==="overview"?null:chosen?.milestone_id,
        preset:"explain",from:"project"})}>AI Assistant</Link>
    </div>}
    <Tabs items={tabs} value={tab} onChange={next=>set({tab:next})}/>
    {tab==="overview"&&<Card><SectionHeader title="Project summary"/>
      {chosen&&<div className="drawer-status"><strong>{chosen.milestone_id}</strong><StatusBadge status={chosen.original_register_status}/><StatusBadge status={chosen.derived_monitoring_status}/><span>Effective deadline · {chosen.effective_due_date||"Unavailable"}</span></div>}
      <Facts values={[
        ["Milestones",project.milestone_count],["Confirmed upcoming handovers",complete?items.filter(item=>item.upcoming_handover_flag).length:null],
        ["Open canonical blockers",historyReady?histories.filter(item=>item.state==="OPEN").length:null],
        ["Resolved canonical blockers",historyReady?histories.filter(item=>item.state==="RESOLVED").length:null],
        ["Insufficient-evidence decisions",complete?items.filter(item=>item.decision_status==="INSUFFICIENT_EVIDENCE").length:null],
        ["Approved budget",<Money value={financial?.approved_rupees}/>],["Expenditure",<Money value={financial?.spent_rupees}/>],
        ["Remaining budget",<Money value={financial?.remaining_rupees}/>],["Budget utilization",formatPercent(financial?.utilization_pct)],
      ]}/>
      <MilestoneList items={items} chosen={chosen?.milestone_id} onSelect={select}/>
    </Card>}
    {(tab==="milestones"||tab==="evidence")&&<>
      {inventory.isError&&<QueryState query={inventory}/>}
      {requested&&chosen?.milestone_id!==requested&&<InlineAlert>The requested milestone is unavailable in this project view.</InlineAlert>}
      <div className="invest-split"><Card className="invest-side"><SectionHeader title="Applicable milestones"/>
        <MilestoneList items={items} chosen={chosen?.milestone_id} onSelect={id=>set({milestone_id:id,tab})}/>
      </Card><div className="invest-stack">
        {!chosen?<EmptyState title="No applicable milestone"/>:decision.isPending||decision.isError?
          <QueryState query={decision} label="Loading milestone decision" missing="Milestone unavailable"/>:
          !applicable?<LoadingState label="Updating the milestone revision"/>:tab==="milestones"?
          <MilestoneInvestigation decision={applicable} histories={histories} link={link}/>:
          <EvidenceComparison decision={applicable} refs={comparison}/>}
      </div></div>
    </>}
    {tab==="blockers"&&(blockers.isPending||blockers.isError?<QueryState query={blockers} label="Loading canonical blocker histories"/>:
      !historyReady?<LoadingState label="Updating blocker history"/>:<>
        <div className="invest-actions"><label>Milestone scope <select value={requested||""} onChange={event=>set({milestone_id:event.target.value})}>
          <option value="">All milestones</option>{items.map(item=><option key={item.milestone_id}>{item.milestone_id}</option>)}</select></label>
          {project.district&&<Link to={link("/map",mapped?scope:{project_id:projectId,district:UNMAPPED})}>Locate project</Link>}</div>
        <BlockerHistory histories={requested?histories.filter(item=>item.milestone_id===requested):histories} cutoff={date}/>
      </>)}
    {["precedents","simulator"].includes(tab)&&<ProjectIntelligence tab={tab} project={projectId} items={items} milestone={requested&&requested!==chosen?.milestone_id?null:chosen?.milestone_id} select={id=>set({milestone_id:id,tab})}/>}
    {tab==="actions"&&<Card><SectionHeader title="Project actions"/><div className="invest-actions">
      <TriageButton id={projectId} date={date} onFinish={drawerId?()=>update({inspect:null,inspectTab:null,inspectMilestone:null}):undefined}/>
      <Link to={link("/data",{tab:"field-intake",project_id:projectId,milestone_id:chosen?.milestone_id})}>Open field intake</Link>
      <ProjectReportAction project={projectId}/>
      </div></Card>}
    {tab==="financials"&&<FinancialRecord record={financial}/>}
    {tab!=="blockers"&&blockers.isError&&<InlineAlert>Canonical blocker history is unavailable.</InlineAlert>}
    {tab==="overview"&&inventory.isError&&<InlineAlert>Complete milestone inventory is unavailable.</InlineAlert>}
    <Link className="invest-lower-link" to={projectPath(projectId)+link("/").slice(1)}>Project overview</Link>
  </div>;
}

