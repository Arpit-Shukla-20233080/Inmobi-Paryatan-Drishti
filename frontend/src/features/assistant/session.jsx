import {useReview} from "../../context";
import {createContext,useCallback,useContext,useEffect,useRef,useState} from "react";
import {useQueryClient} from "@tanstack/react-query";
import {askAssistant,warmAssistant} from "../../services/api";
import {assistantQuestion,boundedContext,isReleased,QUESTION_LIMIT,requestFailure,safeCitations,scopeKey} from "./contracts";

const Session=createContext(null);
export const useAssistantSession=()=>useContext(Session);

export function AssistantSession({children}) {
  const review=useReview();
  const client=useQueryClient();
  const [turns,setTurns]=useState([]),[draft,setDraft]=useState(""),[segment,setSegment]=useState(0);
  const [warm,setWarm]=useState(null);
  const active=useRef(null),warming=useRef(false),context=useRef({key:null,segment:0}),seenPreset=useRef(null);
  useEffect(()=>()=>{active.current?.controller.abort();active.current=null;},[]);
  const update=useCallback((id,patch)=>setTurns(items=>items.map(item=>item.id===id?{...item,...patch}:item)),[]);

  const cancel=useCallback(()=>{
    const pending=active.current;
    if(!pending) return;
    active.current=null;
    pending.controller.abort();
    update(pending.id,{status:"cancelled",message:"Client wait stopped. The server may still be processing."});
  },[update]);

  const activate=useCallback((key)=>{
    if(context.current.key===key) return;
    cancel();
    context.current={key,segment:context.current.segment+1};
    setSegment(context.current.segment);
    setDraft("");
  },[cancel]);

  function reset() {
    cancel();
    context.current={key:null,segment:context.current.segment+1};
    setSegment(context.current.segment);
    seenPreset.current=null;
    setTurns([]);
    setDraft("");
  }

  const prefill=useCallback((key,value)=>{
    if(!value||seenPreset.current===key) return;
    seenPreset.current=key;
    setDraft(last=>last||value);
  },[]);

  async function submit(value,scope,retryTurn) {
    const question=value.trim(), key=scopeKey(scope);
    if(!question||question.length>QUESTION_LIMIT||active.current||warming.current||key!==context.current.key) return false;
    const current=context.current.segment;
    const previous=retryTurn?retryTurn.previous:turns.reduceRight((found,item)=>found||
      (item.segment===current&&boundedContext(item.response,scope))||null,null);
    const id=retryTurn?.id||crypto.randomUUID(),controller=new AbortController();
    const ticket={id,controller};
    active.current=ticket;
    const started=Date.now();
    if(!retryTurn) {
      setDraft("");
      setTurns(items=>[...items,{id,question,scope,segment:current,previous,started,status:"pending"}]);
    } else update(id,{started,status:"pending",response:null,message:null});
    try {
      const envelope=await askAssistant({...assistantQuestion(question,scope,previous),language:review?.language??"en"},controller.signal);
      if(active.current!==ticket) return false;
      if(!isReleased(envelope)) {
        update(id,{status:"failed",message:"A validated response was unavailable.",retryable:true});
      } else {
        update(id,{status:"complete",response:envelope,elapsed:Date.now()-started});
        const readinessKey=["api","/assistant/status",{},null];
        const previousReadiness=client.getQueryData(readinessKey)?.data;
        if ((envelope.data.tool_call_count>0&&!previousReadiness?.mcp_ready)||
            (envelope.data.model_call_count>0&&!previousReadiness?.qwen_ready)) {
          void client.invalidateQueries({queryKey:readinessKey});
        }
      }
    } catch(error) {
      if(active.current===ticket) update(id,requestFailure(error));
    } finally {
      if(active.current===ticket) active.current=null;
    }
    return true;
  }

  async function warmUp(onReady) {
    if(warming.current||active.current) return;
    warming.current=true;
    const started=Date.now();
    setWarm({status:"pending",started});
    try {
      const status=await warmAssistant();
      const elapsed=Date.now()-started;
      const {data}=status;
      setWarm({status:"complete",elapsed,ready:data.mcp_ready&&data.bge_ready&&data.qwen_ready});
      onReady(status);
    } catch(error) {
      setWarm(requestFailure(error));
    } finally {
      warming.current=false;
    }
  }

  function citation(turnId,label,id) {
    const turn=turns.find(item=>item.id===turnId&&item.response);
    const item=turn&&safeCitations(turn.response.data).find(item=>item.label===label&&item.source.evidence_id===id);
    return item?{turn,item}:null;
  }

  return <Session.Provider value={{turns,draft,setDraft,segment,activate,cancel,reset,prefill,submit,warm,warmUp,citation}}>
    {children}</Session.Provider>;
}

