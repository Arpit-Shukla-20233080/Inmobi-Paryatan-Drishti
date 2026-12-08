import {useMemo} from "react";
import {useMapData} from "../../services/queries";
import {ALL, sameRevision} from "./model";

const EMPTY = [];

export function useDashboardRecords(params,filters,reference) {
  const generation=reference?reference.data_revision+"/"+reference.freshness_status:undefined;
  const matched=filters.register===ALL?params:{...params,register_status:filters.register};
  const options={generation,enabled:!!reference};
  const projects=useMapData("/projects",params,options);
  const matchedProjects=useMapData("/projects",matched,options);
  const risks=useMapData("/risks",params,options);
  const matchedRisks=useMapData("/risks",matched,options);
  const noRisk=useMapData("/projects",{...matched,decision_status:"NO_CONFIRMED_RISK"},options);
  const uncertain=useMapData("/projects",{...matched,decision_status:"INSUFFICIENT_EVIDENCE"},options);
  const candidates=useMapData("/review-candidates",params,options);
  const join=useMemo(()=>{
    const current=(data,error)=>!error&&sameRevision(reference,data);
    const catalog=current(projects.data,projects.isError)?projects.data.data.items:EMPTY;
    const registered=current(matchedProjects.data,matchedProjects.isError)?new Set(matchedProjects.data.data.items.map(p=>p.project_id)):null;
    const flags=current(matchedRisks.data,matchedRisks.isError)?matchedRisks.data.data.items:EMPTY;
    const allRisks=current(risks.data,risks.isError)?risks.data.data.items:null;
    const finance=allRisks?.filter(r=>r.classification==="FINANCIAL_ANOMALY")||EMPTY;
    const statusReady=current(matchedRisks.data,matchedRisks.isError)&&current(noRisk.data,noRisk.isError)
      && current(uncertain.data,uncertain.isError);
    return {catalog,registered,flags,allRisks,finance,statusReady,
      noRiskIds:new Set(statusReady?noRisk.data.data.items.map(p=>p.project_id):[]),
      uncertainIds:new Set(current(uncertain.data,uncertain.isError)?uncertain.data.data.items.map(p=>p.project_id):[]),
      review:current(candidates.data,candidates.isError)?candidates.data.data.items:EMPTY};
  },[reference,projects.data,projects.isError,matchedProjects.data,matchedProjects.isError,matchedRisks.data,matchedRisks.isError,
    risks.data,risks.isError,noRisk.data,noRisk.isError,uncertain.data,uncertain.isError,candidates.data,candidates.isError]);
  const waiting=[projects,matchedProjects,matchedRisks,noRisk,uncertain].some(q=>q.isPending||q.isFetching);
  return {...join,generation,projectError:projects.isError||matchedProjects.isError,riskError:matchedRisks.isError,
    financialError:risks.isError,loading:waiting,matchedReady:join.registered!==null&&sameRevision(reference,projects.data),
    updateGap:!!reference&&!waiting&&(join.registered===null||!sameRevision(reference,matchedRisks.data))};
}
