import { useQuery } from "@tanstack/react-query";
import { read } from "./api";
export const monitoring = (date, window) => ({review_date:date,risk_window_days:window});
export const queryKey = (path, params) => ["api",path,params];
export const invalidateMonitoring = (client,refetchType="active") => client.invalidateQueries({
  refetchType,predicate:({queryKey:key}) => /^\/(projects|milestones|risks|blockers|financials|jobs|evidence|review-candidates)/.test(key[1] || "")});
export function useRead(path, params={}, {enabled=true,raw=false,poll=false,generation}={}) {
  return useQuery({queryKey:[...queryKey(path,params),generation??null],queryFn:({signal})=>read(path,params,signal,!raw),
    enabled,staleTime:30000,refetchInterval:poll?45000:false});
}
export async function pages(path, filters, signal) {
  let offset=0, first;
  const items=[];
  for (let n=0;n<10;n++) {
    const result=await read(path,{...filters,offset,limit:50},signal);
    first ??= result;
    if (result.data_revision!==first.data_revision || result.review_date!==first.review_date ||
        result.freshness_status!==first.freshness_status || !Array.isArray(result.data.items))
      throw new Error("The inventory changed. Refresh to try again.");
    items.push(...result.data.items);
    if (result.data.next_offset===null) return {...first,data:{items}};
    if (!(result.data.next_offset>offset)) break;
    offset=result.data.next_offset;
  }
  throw new Error("The inventory could not be loaded within its page limit.");
}
export const useMapData=(path,filters,{enabled=true,generation}={})=>useQuery({
  queryKey:[...queryKey(path,{...filters,pages:"all"}),generation??null],
  queryFn:({signal})=>pages(path,filters,signal),staleTime:30000,enabled});
export const DASHBOARD_POLL_MS=20000;
const unpublished=envelope=>["PROCESSING","STALE","UNAVAILABLE"].includes(envelope?.meta.monitoring);
export function retainPublishedMonitoring(next,previous) {
  if(!unpublished(next)||!previous) return next;
  const lastPublished=previous.lastPublished||(!unpublished(previous)?previous:null);
  return lastPublished?{...next,lastPublished}:next;
}
export const useDashboard=(params,{poll=false}={})=>useQuery({
  queryKey:queryKey("/dashboard/summary",params),
  queryFn:async({signal,client,queryKey:key})=>{
    const next=await read("/dashboard/summary",params,signal,true);
    return retainPublishedMonitoring(next,client.getQueryData(key));
  },
  staleTime:15000,refetchOnWindowFocus:poll,refetchInterval:poll?DASHBOARD_POLL_MS:false});
export const useProjects=(params)=>useRead("/projects",params);
export const useProject=(id,params,generation)=>useRead("/projects/"+encodeURIComponent(id),params,{enabled:!!id,generation});
export const useMilestone=(id,params,generation)=>useRead("/milestones/"+encodeURIComponent(id),params,{enabled:!!id,generation});
export const useProjectFinancial=(id,review_date,generation)=>useRead("/financials/projects/"+encodeURIComponent(id),{review_date},{enabled:!!id,generation});
export const useRisks=(params)=>useRead("/risks",params);
export const useFinancials=(review_date)=>useRead("/financials/summary",{review_date});
export const useEvidence=(id,review_date)=>useRead("/evidence/"+encodeURIComponent(id),{review_date},{enabled:!!id});
export const useSystem=()=>useRead("/system/status",{},{raw:true,poll:true});
export const useAssistantStatus=()=>useRead("/assistant/status",{},{poll:true});
export const useJobs=(params,enabled=false)=>useRead("/jobs",params,{enabled});
