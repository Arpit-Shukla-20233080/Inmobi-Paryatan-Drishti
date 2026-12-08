export const precision=["VERIFIED_SITE","SYNTHETIC_SITE","DISTRICT_LEVEL","REGION_LEVEL","UNMAPPED"];
export const categories=[
  ["HIDDEN_HANDOVER_RISK","Hidden handover risk","red"],["OTHER_HANDOVER_RISK","Other handover risk","amber"],
  ["INSUFFICIENT_EVIDENCE","Insufficient evidence","gray"],["NO_CONFIRMED_RISK","No confirmed risk","teal"],
  ["OVERDUE_MILESTONE","Overdue milestone","amber"],["UNKNOWN","Status unavailable","gray"],
];
export const handoverKinds=categories.slice(0,2).map(([key])=>key);
export const UNMAPPED="__unmapped__";

export function validLocation(location) {
  return !!location && precision.includes(location.location_precision) && location.location_precision!=="UNMAPPED" &&
    Number.isFinite(location.latitude) && Math.abs(location.latitude)<=90 &&
    Number.isFinite(location.longitude) && Math.abs(location.longitude)<=180 && !!location.location_source;
}

export function projectFacets(projects,geo,risks,noRisk,uncertain=new Set()) {
  const byProject=new Map();
  for (const risk of risks) {
    if (!byProject.has(risk.project_id)) byProject.set(risk.project_id,new Set());
    byProject.get(risk.project_id).add(risk.classification);
  }
  return [...new Map(projects.map(project=>[project.project_id,project])).values()].map(project=>{
    const tags=new Set(byProject.get(project.project_id));
    if(project.monitoring_category) tags.add(project.monitoring_category);
    if (uncertain.has(project.project_id)||tags.has("UNVERIFIED_EVIDENCE")) tags.add("INSUFFICIENT_EVIDENCE");
    if (noRisk.has(project.project_id)) tags.add("NO_CONFIRMED_RISK");
    const state=project.monitoring_category || categories.find(([key])=>key!=="NO_CONFIRMED_RISK"&&tags.has(key))?.[0]
      || (tags.has("NO_CONFIRMED_RISK")?"NO_CONFIRMED_RISK":"UNKNOWN");
    // Positions belong to representative areas and never to individual construction sites.
    const district=canonicalDistrict(project.district);
    const location=Object.hasOwn(geo,district)&&validLocation(geo[district])?geo[district]:null;
    return {...project,district,state,tags,location,location_precision:location?.location_precision||"UNMAPPED",
      financial:tags.has("FINANCIAL_ANOMALY")};
  });
}

export function groupFacets(projects) {
  const grouped=new Map(),unmapped=[];
  for (const item of projects) {
    if (!item.location) {unmapped.push(item);continue;}
    if (!grouped.has(item.district)) grouped.set(item.district,{id:item.district,...item.location,items:[],counts:{},uncertain:0,financial:0});
    const group=grouped.get(item.district);
    group.items.push(item);
    group.counts[item.state]=(group.counts[item.state]||0)+1;
    if(item.tags.has("INSUFFICIENT_EVIDENCE")) group.uncertain++;
    if(item.financial) group.financial++;
  }
  const severityOrder=["HIDDEN_HANDOVER_RISK","OTHER_HANDOVER_RISK","OVERDUE_MILESTONE","FINANCIAL_ANOMALY","INSUFFICIENT_EVIDENCE","UNKNOWN","NO_CONFIRMED_RISK"];
  const groups=[...grouped.values()].map(group=>{
    const highest=severityOrder.find(key=>group.counts[key]||(key==="FINANCIAL_ANOMALY"&&group.financial));
    const tone=highest==="FINANCIAL_ANOMALY"?"purple":categories.find(([key])=>key===highest)?.[2]??"gray";
    return {...group,tone};
  });
  return {groups,unmapped};
}

export function groupProjects(projects,geo,risks,noRisk,uncertain) {
  return groupFacets(projectFacets(projects,geo,risks,noRisk,uncertain));
}

const districtAliases = new Map([
  ["Faizabad","Ayodhya"], ["Allahabad","Prayagraj"], ["Shrawasti","Shravasti"],
  ["Kanshiram Nagar","Kasganj"], ["Samli","Shamli"], ["Kheri","Lakhimpur Kheri"],
  ["Mahamaya Nagar","Hathras"], ["Jyotiba Phule Nagar","Amroha"],
  ["Sant Ravidas Nagar (Bhadohi)","Bhadohi"], ["Bara Banki","Barabanki"], ["Mahrajganj","Maharajganj"],
]);
export function canonicalDistrict(name) {
  return districtAliases.get(name) || name;
}

export function districtName(feature) {
  return canonicalDistrict(feature.properties.shapeName);
}
