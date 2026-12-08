import {useEffect,useState} from "react";
import {Link,useMatch} from "react-router";
import {Drawer} from "../components/ui";
import {useMapData} from "../services/queries";
import {useInvestigation,projectPath} from "./investigation/navigation";
import {localLabel} from "../lib/workspaceLanguage";
import {RequestState} from "../components/RequestState";

export function CommandPalette(){
  const view=useInvestigation();
  const project=useMatch("/projects/:projectId")?.params.projectId??view.search.get("project_id")??view.selected;
  const [open,setOpen]=useState(false),[term,setTerm]=useState("");
  const inventory=useMapData("/projects",view.params,{enabled:open});
  useEffect(()=>{
    const listen=e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="k"){e.preventDefault();setOpen(value=>!value);}};
    window.addEventListener("keydown",listen);return ()=>window.removeEventListener("keydown",listen);
  },[]);
  const projects=inventory.data?.data.items??[];
  const districts=[...new Set(projects.map(p=>p.district).filter(Boolean))];
  const rows=[
    ["Assistant audit",view.link("/assistant",{suggest:"audit",project_id:project,milestone_id:view.search.get("milestone_id")})],
    ["Firewall demo",view.link("/assistant",{panel:"firewall"})],
    ...projects.flatMap(p=>[[p.project_id+" · "+p.name,"?"+new URLSearchParams({...Object.fromEntries(view.search),inspect:p.project_id})],
      ["Simulate delay · "+p.project_id,view.link(projectPath(p.project_id),{tab:"simulator"})]]),
    ...districts.map(d=>["District · "+d,view.link("/map",{district:d})])
  ];
  const matches=rows.filter(([name])=>name.toLowerCase().includes(term.trim().toLowerCase()));
  return <><button type="button" className="button" aria-haspopup="dialog" aria-keyshortcuts="Control+k Meta+k" onClick={()=>setOpen(true)}>{localLabel(view.language,"Search")} <kbd>Ctrl K</kbd></button>
    <Drawer title="Workspace commands" open={open} onClose={()=>setOpen(false)} closeLabel="Close commands">
      {open&&<><label>Search projects, districts or commands<input autoFocus type="search" value={term} onChange={e=>setTerm(e.target.value)}/></label>
        <RequestState query={inventory}/><ul className="command-results">{matches.slice(0,40).map(([name,to])=><li key={to}><Link to={to} onClick={()=>{setOpen(false);setTerm("");}}>{name}</Link></li>)}</ul>
        {!matches.length&&<p>No matching commands.</p>}</>}</Drawer></>;
}
