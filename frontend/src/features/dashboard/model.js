import {handoverKinds,UNMAPPED} from "../../components/mapModel";

export const ALL="ALL";
export const HANDOVERS="HANDOVERS";
const count=(value)=>Number.isSafeInteger(value)&&value>=0;
export const sameRevision=(reference,result)=>!!reference&&!!result
  && reference.review_date===result.review_date && reference.data_revision===result.data_revision
  && reference.freshness_status===result.freshness_status;

export function filterProjects(projects,filters) {
  const search=filters.search.trim().toLowerCase();
  return projects.filter(project=>{
    const categoryMatches=filters.category===ALL ||
      (filters.category===HANDOVERS?handoverKinds.some(kind=>project.tags.has(kind)):project.tags.has(filters.category));
    const inDistrict=filters.district===ALL || (filters.district===UNMAPPED?!project.location:project.district===filters.district);
    return inDistrict&&categoryMatches&&(!search||[project.project_id,project.name,project.district].some(value=>value?.toLowerCase().includes(search)));
  });
}

export function priorityAlerts(risks,ids,category) {
  return risks.filter(risk=>ids.has(risk.project_id)&&handoverKinds.includes(risk.classification)
    && ([ALL,HANDOVERS].includes(category)||risk.classification===category))
    .sort((a,b)=>handoverKinds.indexOf(a.classification)-handoverKinds.indexOf(b.classification)
      || (a.days_remaining??Infinity)-(b.days_remaining??Infinity) || a.milestone_id.localeCompare(b.milestone_id));
}

export function budgetSlices(totals) {
  if (!totals) return null;
  const {approved_rupees:approved,spent_rupees:spent,remaining_rupees:remaining}=totals;
  if (![approved,spent,remaining].every(count)||approved===0||approved!==spent+remaining) return null;
  return [{name:"Expenditure",value:spent,color:"var(--primary)"},{name:"Remaining",value:remaining,color:"#d8e7e9"}];
}

export function decisionSlices(summary) {
  if (!summary) return null;
  const states=summary.decision_counts||{};
  const hidden=summary.hidden_green_milestones, other=summary.other_upcoming_milestones;
  const confirmed=states.CONFIRMED_RISK??0, noRisk=states.NO_CONFIRMED_RISK??0, insufficient=states.INSUFFICIENT_EVIDENCE??0;
  if (![summary.total_milestones,hidden,other,confirmed,noRisk,insufficient].every(count) ||
    confirmed<hidden+other || confirmed+noRisk+insufficient!==summary.total_milestones) return null;
  return [
    {name:"Hidden GREEN",value:hidden,color:"var(--red)"},
    {name:"Other handover risk",value:other,color:"var(--amber)"},
    {name:"Other confirmed risk",value:confirmed-hidden-other,color:"var(--blue)"},
    {name:"No confirmed risk",value:noRisk,color:"var(--primary)"},
    {name:"Insufficient evidence",value:insufficient,color:"var(--gray)"},
  ].filter(item=>item.value);
}

export function districtFinances(projects,financials,risks) {
  const records=new Map();
  for (const row of financials) {
    if (records.has(row.project_id) && records.get(row.project_id)!==row) return null;
    records.set(row.project_id,row);
  }
  const handovers=new Map();
  for (const risk of risks||[]) {
    if (!risk.milestone_id||!handoverKinds.includes(risk.classification)) continue;
    if (!handovers.has(risk.project_id)) handovers.set(risk.project_id,new Set());
    handovers.get(risk.project_id).add(risk.milestone_id);
  }
  const districts=new Map(),seen=new Set();
  for (const project of projects) {
    if (seen.has(project.project_id)) continue;
    seen.add(project.project_id);
    const key=project.location?project.district:"Unmapped";
    if (!districts.has(key)) districts.set(key,{district:key,projects:0,milestones:0,confirmed:risks?0:null,complete:0,approved:0,spent:0});
    const entry=districts.get(key);
    entry.projects++;
    entry.milestones=count(project.milestone_count)&&entry.milestones!==null?entry.milestones+project.milestone_count:null;
    if (risks) entry.confirmed+=handovers.get(project.project_id)?.size||0;
    const record=records.get(project.project_id);
    if (record?.coverage!=="COMPLETE"||![record.approved_rupees,record.spent_rupees].every(count)) continue;
    entry.complete++;
    entry.approved+=record.approved_rupees;
    entry.spent+=record.spent_rupees;
  }
  return [...districts.values()].map(row=>({...row,
    utilization:row.complete===row.projects&&row.approved>0?100*row.spent/row.approved:null}));
}

export function contextLink(path,{date,riskWindow,project,milestone,evidence}) {
  const params=new URLSearchParams({review_date:date,risk_window_days:String(riskWindow)});
  for (const [key,value] of Object.entries({project_id:project,milestone_id:milestone,evidence_id:evidence})) {
    if(value!=null) params.set(key,String(value));
  }
  return path+"?"+params;
}
