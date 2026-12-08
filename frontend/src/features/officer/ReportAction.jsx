import { useMutation } from "@tanstack/react-query";
import { useReview } from "../../context";
import { scopedOperation } from "../../services/api";
import { investigationLink } from "../investigation/navigation";
import { Link, useLocation, useNavigate } from "react-router";
import { ErrorNote, useOfficer, useGo, useWrite } from "./shared";

export function GenerateReport({context}) {
  const {call,riskWindow}=useOfficer(), go=useGo(), loc=useLocation();
  const {level,key,case_id:caseId}=context;
  const path=caseId?"cases/"+caseId:"audits/"+level+"/"+encodeURIComponent(key);
  const create=useWrite(()=>call(path+"/brief",{body:{},params:riskWindow?{risk_window_days:riskWindow}:{}}),b=>go("briefs/"+b.revision_id,{
    ...(caseId?{case:caseId}:{}),return:loc.pathname+loc.search}));
  return <div><button className="op-primary" disabled={create.isPending} onClick={()=>create.mutate()}>
    {create.isPending?"Preparing dated draft…":"Generate audit report"}</button><ErrorNote error={create.error}/></div>;
}


export function ProjectReportAction({project}) {
  const review=useReview(), navigate=useNavigate(), location=useLocation();
  const session=review.officerSession;
  const create=useMutation({mutationFn:()=>scopedOperation("audits/project/"+encodeURIComponent(project)+"/brief",
    session.token,{body:{},params:{review_date:review.date}})});
  if(!session) return <Link to={investigationLink("/reports",review,{tab:"create",project_id:project})}>Generate audit report</Link>;
  if(session.user.role!=="officer") return null;
  return <div><button disabled={create.isPending} onClick={()=>create.mutate(undefined,{onSuccess:b=>
    navigate(investigationLink("/officer/briefs/"+b.revision_id,review,{return:location.pathname+location.search}))})}>
    Generate audit report</button><ErrorNote error={create.error}/></div>;
}
