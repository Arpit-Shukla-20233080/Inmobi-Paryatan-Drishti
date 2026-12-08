import {CommandPalette} from "./features/CommandPalette";
import {languages, localLabel} from "./lib/workspaceLanguage";
import {lazy,Suspense,useEffect,useState} from "react";
import {QueryClient,QueryClientProvider} from "@tanstack/react-query";
import {Link,NavLink,Outlet,Route,Routes,useLocation,useSearchParams} from "react-router";
import {Activity,BarChart3,Boxes,CalendarDays,Database,FileText,LayoutDashboard,Map,Menu,
  PanelLeftClose,PanelLeftOpen,ShieldCheck,Sparkles} from "lucide-react";
import {ReviewContext,useReview} from "./context";
import {useRead} from "./services/queries";
import {Breadcrumbs,Card,DateFilter,Drawer,EmptyState,IconButton,LoadingState,PageHeader} from "./components/ui";
import {investigationLink,readContext} from "./features/investigation/navigation";
import {CopilotDock} from "./features/assistant/CopilotDock";
import {AssistantSession} from "./features/assistant/session";
import {ProcessingSession} from "./features/data-management/session";
const Overview=lazy(()=>import("./features/Overview"));
const Directory=lazy(()=>import("./features/investigation/Directory"));
const Project=lazy(()=>import("./features/investigation/Project"));
const Risks=lazy(()=>import("./features/investigation/Risks"));
const Financials=lazy(()=>import("./features/investigation/Financials"));
const Evidence=lazy(()=>import("./features/investigation/Evidence"));
const Assistant=lazy(()=>import("./features/assistant/AssistantPage"));
const DataCentre=lazy(()=>import("./features/data-management/DataCentre"));
const Reports=lazy(()=>import("./features/reports/Reports"));
const navigation=[
  ["/","Overview",LayoutDashboard],["/map","Project Map",Map],["/projects","Projects",Boxes],
  ["/risks","Risk Radar",Activity],["/financials","Financials",BarChart3],
  ["/assistant","AI Assistant",Sparkles],["/data","Data Centre",Database],["/reports","Reports",FileText],
];
function Navigation({close}) {
  const context=useReview();
  return <nav aria-label="Primary navigation">{navigation.map(([to,label,Icon])=>
    <NavLink key={to} to={investigationLink(to,context)} end={to==="/"} onClick={close} title={label}><Icon size={19} strokeWidth={1.8}/>
      <span>{localLabel(context.language,label)}</span></NavLink>)}</nav>;
}
function Brand() {
  return <Link to="/" className="brand" aria-label="ParyatanDrishti AI home"><img src="/brand.svg" alt=""/>
    <span><strong>ParyatanDrishti AI</strong><small>UP Tourism Intelligence</small></span></Link>;
}
function Shell() {
  const [collapsed,collapse]=useState(false),[drawer,showDrawer]=useState(false);
  const {pathname}=useLocation();
  const title=pathname.startsWith("/evidence/")?"Original evidence":
    navigation.find(([path])=>path==="/" ? pathname==="/" : pathname===path||pathname.startsWith(path+"/"))?.[1]||"Page unavailable";
  const {date,setDate,copilotOpen,setCopilotOpen,language,setLanguage}=useReview();
  const actionsQuery=useRead("/agent/actions",{status:"PENDING_APPROVAL",limit:10,review_date:date});
  const pendingActions=actionsQuery.data?.data?.pending_count??actionsQuery.data?.data?.items?.length??0;

  return <div className={"shell "+(collapsed?"collapsed":"")}>
    <a className="skip" href="#main-content">Skip to content</a>
    <aside className="sidebar"><Brand/><p className="nav-label">{localLabel(language,"Monitoring workspace")}</p><Navigation/>
      <div className="sidebar-footer"><div><ShieldCheck size={18}/><span>Local workspace<small>Synthetic demonstration</small></span></div>
      <IconButton label={collapsed?"Expand sidebar":"Collapse sidebar"} onClick={()=>collapse(!collapsed)}>
        {collapsed?<PanelLeftOpen size={19}/>:<PanelLeftClose size={19}/>}</IconButton></div>
    </aside>
    <div className="workspace"><header className="topbar"><div className="top-left">
      <span className="mobile-nav"><IconButton label="Open navigation" onClick={()=>showDrawer(true)}><Menu size={22}/></IconButton></span>
      <Breadcrumbs title={localLabel(language,title)}/></div>
      <div className="top-tools"><span className="header-date"><CalendarDays size={17}/><DateFilter value={date} onChange={setDate}/></span>
      <CommandPalette/><select aria-label="Workspace language" value={language} onChange={event=>setLanguage(event.target.value)}>{Object.entries(languages).map(([key,label])=><option key={key} value={key}>{label}</option>)}</select>
      <button type="button" className="copilot-trigger" aria-expanded={copilotOpen} onClick={()=>setCopilotOpen(v=>!v)}>
        <Sparkles size={15} aria-hidden="true"/> {localLabel(language,"AI Copilot")}
        {pendingActions>0&&<span className="copilot-count">{pendingActions}</span>}
      </button></div></header>
      <Drawer title="Navigation" open={drawer} onClose={()=>showDrawer(false)}><Navigation close={()=>showDrawer(false)}/></Drawer>
      <main id="main-content" tabIndex={-1}><Suspense fallback={<LoadingState/>}><Outlet/></Suspense></main>
      <CopilotDock open={copilotOpen} onClose={()=>setCopilotOpen(false)}/>
      <footer className="workspace-footer">Prototype for the Directorate of Tourism, UP · Synthetic data · local-evidence/1 Zero-Trust Engine</footer>
    </div></div>;
}
export default function App() {
  const [language,chooseLanguage]=useState(()=>{try{return Object.hasOwn(languages,localStorage.getItem("officer-language"))?localStorage.getItem("officer-language"):"en";}catch{return "en";}});
  useEffect(()=>{document.documentElement.lang=language;},[language]);
  function setLanguage(value){chooseLanguage(value);try{localStorage.setItem("officer-language",value);}catch{/* Session selection remains available. */}}
  const [client]=useState(()=>new QueryClient({defaultOptions:{queries:{retry:(count,error)=>count<1&&error.retryable===true,
    refetchOnWindowFocus:false}}}));
  const [params,setParams]=useSearchParams();
  const {date,riskWindow}=readContext(params);
  function update(key,value) {
    const next=new URLSearchParams(params);
    next.set(key,String(value));
    setParams(next);
  }
  const [district,setDistrict]=useState(null),[selected,setSelected]=useState(null);
  const [filters,setFilters]=useState({search:"",category:"ALL",register:"ALL"});
  const [copilotOpen,setCopilotOpen]=useState(false);
  return <QueryClientProvider client={client}><ReviewContext.Provider value={{
    date,setDate:value=>update("review_date",value),riskWindow,setRiskWindow:value=>update("risk_window_days",value),
    district,setDistrict,selected,setSelected,filters,setFilters,copilotOpen,setCopilotOpen,language,setLanguage}}>
    <ProcessingSession><AssistantSession><Routes><Route element={<Shell/>}><Route index element={<Overview/>}/><Route path="map" element={<Overview mapOnly/>}/>
      <Route path="projects" element={<Directory/>}/><Route path="projects/:projectId" element={<Project/>}/>
      <Route path="risks" element={<Risks/>}/><Route path="financials" element={<Financials/>}/>
      <Route path="evidence/:evidenceId" element={<Evidence/>}/>
      <Route path="assistant" element={<Assistant/>}/>
      <Route path="data" element={<DataCentre/>}/>
      <Route path="reports" element={<Reports/>}/>
      <Route path="*" element={<><PageHeader title="Page unavailable"/><Card><EmptyState title="Unknown route"><Link to="/">Return to overview</Link></EmptyState></Card></>}/>
    </Route></Routes></AssistantSession></ProcessingSession></ReviewContext.Provider></QueryClientProvider>;
}
