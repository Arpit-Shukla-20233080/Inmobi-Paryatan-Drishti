import {useMutation} from "@tanstack/react-query";
import {officerRequest} from "../../services/api";
import {Button, Card} from "../../components/ui";
import {RequestState} from "../../components/RequestState";

export function Firewall(){
  const demo=useMutation({mutationFn:()=>officerRequest("/assistant/firewall-demo",{body:{}})});
  const d=demo.data?.data;
  const outcome=value=>value===true?"Yes":value===false?"No":"Unavailable";
  return <Card><h3>Evidence firewall</h3><Button disabled={demo.isPending} onClick={()=>demo.mutate()}>Run firewall demo</Button>
    {!demo.isIdle&&<RequestState query={demo}/>}
    {d&&<div aria-live="polite"><p>Injection detected · {outcome(d.injection_detected)}</p><p>Guards observed · {d.guard_triggered?.join(", ")||"None reported"}</p>
      <p>Original blocker preserved · {outcome(d.original_blocker_preserved)}</p><h4>Injected text</h4><p>{d.injected_payload}</p>
      <h4>Blocked claims</h4><p>{d.blocked_claims?.join(" · ")||"None reported"}</p><h4>Released output</h4><p>{d.safe_verified_output||"No output reported"}</p></div>}</Card>;
}
