import {useRef} from "react";
import {useMutation, useQueryClient} from "@tanstack/react-query";
import {Button} from "../../components/ui";
import {stageEscalationNotice, stageVerificationTask} from "../../services/agentApi";
import {RequestState} from "../../components/RequestState";
import {ActionCard} from "../assistant/ActionCard";

export function InterventionButton({item,project,milestone,date}){
  const client=useQueryClient();
  const staging=useRef(false);
  const stage=useMutation({mutationFn:()=>item.action_type==="ESCALATION_NOTICE"?
    stageEscalationNotice({project_id:project,milestone_id:milestone,reason:item.rationale},date):
    stageVerificationTask({project_id:project,milestone_id:milestone,title:item.title,description:item.rationale},date),
    onError:()=>{staging.current=false;},
    onSuccess:()=>client.invalidateQueries({queryKey:["api","/agent/actions"]})});
  return <div><Button disabled={stage.isPending||stage.isSuccess} onClick={()=>{if(!staging.current){staging.current=true;stage.mutate();}}}>Stage {item.title}</Button>
    {!stage.isIdle&&<RequestState query={stage}/>}
    {stage.data&&<div role="status">Action status · {stage.data.data.status??"Unavailable"}<ActionCard action={stage.data.data}/></div>}</div>;
}
