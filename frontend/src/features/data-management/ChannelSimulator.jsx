import {useEffect, useState} from "react";
import {useMutation, useQuery, useQueryClient} from "@tanstack/react-query";
import {Link} from "react-router";
import {Button, Card} from "../../components/ui";
import {officerRequest} from "../../services/api";
import {languages} from "../../lib/workspaceLanguage";
import {RequestState} from "../../components/RequestState";

const draftLink=id=>"/data?tab=field-intake&draft_id="+encodeURIComponent(id);
function confirmationLink(reply) {
  if(!reply?.draft||!reply.confirmation_path?.startsWith("/data?"))return null;
  const params=new URLSearchParams(reply.confirmation_path.slice(6));
  return params.size===2&&params.get("tab")==="field-intake"&&params.get("draft_id")===reply.draft.draft_id?draftLink(reply.draft.draft_id):null;
}
function useVisible(){
  const [visible,setVisible]=useState(!document.hidden);
  useEffect(()=>{const update=()=>setVisible(!document.hidden);document.addEventListener("visibilitychange",update);
    return ()=>document.removeEventListener("visibilitychange",update);},[]);
  return visible;
}
export function ChannelSimulator({view,token,session}){
  const visible=useVisible(),client=useQueryClient();
  const [channel,setChannel]=useState("telegram"),[message,setMessage]=useState("");
  const feed=useQuery({queryKey:["api","/channels/feed",session],enabled:!!token&&visible,retry:false,gcTime:0,refetchInterval:q=>q.state.error?.status===403?false:4000,refetchIntervalInBackground:false,
    queryFn:({signal})=>officerRequest("/channels/feed",{params:{limit:50},token,signal})});
  const send=useMutation({mutationFn:body=>officerRequest("/channels/inbound",{body,token}),onSuccess:()=>client.invalidateQueries({queryKey:["api","/channels/feed"]})});
  const reply=send.data?.data,confirmation=confirmationLink(reply);
  return <><Card><h2>Channel simulator</h2><label>Simulated channel<select value={channel} onChange={e=>setChannel(e.target.value)}>
    {["telegram","whatsapp","slack"].map(c=><option key={c}>{c}</option>)}</select></label>
    <label>Message<textarea value={message} maxLength={900} onChange={e=>setMessage(e.target.value)}/></label>
    <Button disabled={!token||!message.trim()||send.isPending} onClick={()=>send.mutate({channel,sender_id:"local-officer",sender_name:"Demo officer",message_text:message,
      language_hint:"auto",auto_submit:false,simulated:true,external_event_id:crypto.randomUUID(),review_date:view.date})}>Simulate inbound message</Button>
    {!send.isIdle&&<RequestState query={send}/>}
    {reply&&<p role="status">{reply.intent} · {languages[reply.reply_language]} · {reply.reply_text} {reply.draft&&(confirmation?<Link to={confirmation}>Review pending draft</Link>:<span>Confirmation link unavailable</span>)}</p>}</Card>
    <Card><h2>Recent channel events</h2>{token&&<RequestState query={feed}/>}
    {feed.isSuccess&&!feed.data.data.items.length&&<p>No recent events.</p>}
    {feed.data?.data.items.map(event=><article key={event.event_id}><strong>{event.channel} · {event.simulated?"Simulated":"Live"} · {event.status}</strong>
      <p>{event.received_at} · {event.sender_name} · {event.matched_project_id}</p><p>{event.message_text}</p><p>{event.reply_text}</p>
      {event.status==="DRAFTED"&&event.draft_id&&<Link to={draftLink(event.draft_id)}>Review draft {event.draft_id}</Link>}</article>)}</Card></>;
}
