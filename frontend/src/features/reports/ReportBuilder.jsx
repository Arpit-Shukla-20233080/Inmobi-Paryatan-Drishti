import {useRef,useState} from "react";
import {useMutation,useQueryClient} from "@tanstack/react-query";
import {Button,Card,InlineAlert,SectionHeader,Select} from "../../components/ui";
import {writeReport} from "../../services/api";
import {useMapData} from "../../services/queries";
import {OperatorToken} from "../data-management/Uploads";
import {useProcessing} from "../data-management/contracts";
import {parseDate,positiveId} from "../investigation/navigation";
import {reportError} from "./presentation";

const scopeNames={PORTFOLIO:"Portfolio",DISTRICT:"District",PROJECT:"Project",PRIORITIES:"Selected priorities"};

export function makeConfiguration({kind,district,project,projects,risk,milestone,date,window,limit}) {
  const scope={kind};
  if(kind==="DISTRICT") scope.district=district;
  if(kind==="PROJECT") scope.project_ids=[project];
  if(kind==="PRIORITIES") {
    scope.project_ids=projects;
    if(risk) scope.risk_ids=[risk];
    else if(milestone) scope.milestone_ids=[milestone];
  }
  return {scope,review_date:date,risk_window_days:Number(window),priority_limit:Number(limit)};
}

export function ReportBuilder({context,onCreated}) {
  const client=useQueryClient();
  const {token}=useProcessing();
  const catalog=useMapData("/projects",context.params);
  const id=context.search.get("project_id")||"",milestone=context.search.get("milestone_id")||"",risk=positiveId(context.search.get("risk_id"));
  const [kind,setKind]=useState(context.search.get("scope")==="priorities"?"PRIORITIES":id?"PROJECT":"PORTFOLIO");
  const [target,setTarget]=useState(Boolean(risk||milestone));
  const [project,setProject]=useState(id),[district,setDistrict]=useState(""),[projects,setProjects]=useState([]);
  const [date,setDate]=useState(context.date),[window,setWindow]=useState(context.riskWindow),[limit,setLimit]=useState(2);
  const lock=useRef(false);
  const choices=catalog.data?.data.items||[];
  const districts=[...new Set(choices.map(item=>item.district).filter(Boolean))].sort();
  const canGenerate=!!parseDate(date)&&window>=1&&window<=90&&(
    kind==="PORTFOLIO"||kind==="DISTRICT"&&districts.includes(district)||
    kind==="PROJECT"&&choices.some(item=>item.project_id===project)||
    kind==="PRIORITIES"&&(target&&(risk||milestone)||projects.length>0));
  const create=useMutation({retry:false,mutationFn:configuration=>writeReport("/reports",configuration,token),
    onSuccess:response=>{void client.invalidateQueries({queryKey:["api","/reports"]});onCreated(response);},
    onSettled:()=>{lock.current=false;},
  });
  function submit(e) {
    e.preventDefault();
    if(!canGenerate||lock.current) return;
    lock.current=true;
    create.mutate(makeConfiguration({kind,district,project,projects,risk:target?risk:null,milestone:target?milestone:null,date,window,limit}));
  }
  return <Card className="report-builder">
    <SectionHeader title="Create weekly review brief" description="Choose the dated scope. The backend assembles and verifies the findings."/>
    <form onSubmit={submit}>
      <div className="report-fields">
        <Select label="Report scope" aria-label="Report scope" value={kind} onChange={e=>setKind(e.target.value)}>
          {Object.entries(scopeNames).map(([value,label])=><option key={value} value={value}>{label}</option>)}
        </Select>
        {kind==="DISTRICT"&&<Select label="District" aria-label="District" value={district} onChange={e=>setDistrict(e.target.value)}>
          <option value="">Select district</option>{districts.map(value=><option key={value}>{value}</option>)}</Select>}
        {kind==="PROJECT"&&<Select label="Project" aria-label="Project" value={project} onChange={e=>setProject(e.target.value)}>
          <option value="">Select project</option>
          {choices.map(item=><option value={item.project_id} key={item.project_id}>{item.project_id} · {item.name}</option>)}</Select>}
        <label>Brief review date<input type="date" required value={date} onChange={e=>setDate(e.target.value)}/></label>
        <label>Monitoring window (days)<input type="number" min="1" max="90" step="1" required value={window}
          onChange={e=>setWindow(e.target.value)}/></label>
        <Select label="Priority findings on PDF" aria-label="Priority findings on PDF" value={limit} onChange={e=>setLimit(e.target.value)}>
          {[1,2,3].map(value=><option key={value}>{value}</option>)}</Select>
      </div>
      {kind==="PRIORITIES"&&<fieldset className="report-options"><legend>Priority scope</legend>
        {(risk||milestone)&&<label className="report-check"><input type="checkbox" checked={target}
          onChange={e=>setTarget(e.target.checked)}/> {risk?"Saved risk "+risk:milestone}{risk&&milestone?" · "+milestone:""}</label>}
        <details><summary>Select priority projects</summary>
          {choices.map(item=><label className="report-check" key={item.project_id}>
            <input type="checkbox" checked={projects.includes(item.project_id)}
              disabled={!projects.includes(item.project_id)&&projects.length>=20} onChange={e=>setProjects(e.target.checked?
                [...projects,item.project_id]:projects.filter(x=>x!==item.project_id))}/>
            {item.project_id} · {item.name}</label>)}</details>
      </fieldset>}
      {catalog.isError&&kind!=="PORTFOLIO"&&<InlineAlert>Project inventory is unavailable.
        <Button onClick={()=>catalog.refetch()}>Try again</Button></InlineAlert>}
      <div className="report-operator"><OperatorToken optional/></div>
      {create.isError&&<p role="alert" className="report-error">{reportError(create.error)}</p>}
      <button type="submit" className="button report-primary" disabled={!canGenerate||create.isPending}>
        {create.isPending?"Generating verified draft…":"Generate draft"}</button>
    </form>
  </Card>;
}
