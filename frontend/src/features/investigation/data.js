import {useQuery} from "@tanstack/react-query";
import {pages} from "../../services/queries";
import {read} from "../../services/api";

export const investigationsLimit=50;

export function useRecordBatch(kind,ids,params,reference,enabled=true) {
  return useQuery({
    queryKey:["api","/"+kind+"/investigation-batch",params,reference?.data_revision,ids],
    enabled:enabled&&!!reference&&ids.length>0&&ids.length<=investigationsLimit,
    staleTime:30000,
    queryFn:async({signal})=>{
      const results=[];
      for(let start=0;start<ids.length;start+=4) {
        const group=ids.slice(start,start+4);
        const batch=await Promise.all(group.map(id=>read("/"+kind+"/"+encodeURIComponent(id),{...params,...(kind==="projects"?{limit:50}:{})},signal)));
        if (batch.some((r,index)=>r.review_date!==reference.review_date||r.meta.source_revision!==reference.meta.source_revision||
          r.data.project_id!==group[index])) throw new Error("Records are updating. Refresh this investigation.");
        results.push(...batch);
      }
      return results;
    },
  });
}

export function useMilestoneInventory(project,params,reference) {
  return useQuery({queryKey:["api","/projects/"+project+"/milestones",params,reference?.data_revision,"inventory"],
    enabled:!!reference,staleTime:30000,queryFn:async({signal})=>{
      const result=await pages("/projects/"+encodeURIComponent(project)+"/milestones",params,signal);
      if(result.meta.source_revision!==reference.meta.source_revision||result.review_date!==reference.review_date) {
        throw new Error("Milestone records are updating. Refresh this investigation.");
      }
      return result.data.items;
    }});
}

export function previewKey(row) {
  return JSON.stringify([row.project_id,row.milestone_id,row.classification,row.blocker_id]);
}

export function pageSlice(items,page,size) {
  const offset=Math.min((Math.max(1,page)-1)*size,Math.floor(Math.max(0,items.length-1)/size)*size);
  return {items:items.slice(offset,offset+size),offset,limit:size,total:items.length,next_offset:offset+size<items.length?offset+size:null};
}

