import {useEffect,useId,useRef} from "react";
import {AlertCircle,Check,Clock,Database,HelpCircle,LoaderCircle,Search,X} from "lucide-react";
import {Link} from "react-router";

export const statuses={
  GREEN:["Register GREEN","teal"], AMBER:["Register AMBER","amber"], RED:["Register RED","red"],
  HIDDEN_HANDOVER_RISK:["Hidden handover risk","red"], OTHER_HANDOVER_RISK:["Other handover risk","amber"],
  NO_CONFIRMED_RISK:["No confirmed risk","teal"], INSUFFICIENT_EVIDENCE:["Insufficient evidence","gray"],
  UNVERIFIED_EVIDENCE:["Insufficient evidence","gray"], OVERDUE_MILESTONE:["Overdue milestone","amber"],
  FINANCIAL_ANOMALY:["Financial anomaly","purple"], CONFIRMED_RISK:["Confirmed risk","red"],
  OPEN:["Open","amber"], RESOLVED:["Resolved","green"], CONFLICT:["Conflict","red"], UNKNOWN:["Unknown","gray"],
  CURRENT:["Current","teal"], PROCESSING:["Processing","blue"], STALE:["Stale","amber"],
  PARTIAL:["Partial coverage","amber"], UNAVAILABLE:["Unavailable","gray"],
};
export const Button=({className="",...props})=><button type="button" className={"button "+className} {...props}/>;
export const IconButton=({label,children,...props})=><button type="button" className="icon-button" aria-label={label}
  title={label} {...props}>{children}</button>;
export const Card=({className="",...props})=><section className={"card "+className} {...props}/>;
export const SectionHeader=({title,description,action})=><header className="section-head"><div><h2>{title}</h2>
  {description&&<p>{description}</p>}</div>{action}</header>;
export const PageHeader=({title,description,children})=><header className="page-head"><div><h1>{title}</h1>
  {description&&<p>{description}</p>}</div>{children}</header>;
export function StatusBadge({status,label}) {
  const [text,tone]=statuses[status]||[status||"Unknown","gray"];
  const Icon=tone==="red"?AlertCircle:tone==="gray"?HelpCircle:tone==="amber"||tone==="blue"?Clock:Check;
  return <span className={"badge tone-"+tone+(["GREEN","AMBER","RED"].includes(status)?" register-badge":"")}><Icon size={13} aria-hidden="true"/>{label||text}</span>;
}
export const FreshnessIndicator=({status})=><StatusBadge status={status} label={status==="CURRENT"?"Data current":undefined}/>;
export function MetricCard({label,value,icon:Icon,tone="teal",detail,onClick,active=false}) {
  const content=<><span className={"metric-icon tone-"+tone}><Icon size={17} strokeWidth={1.8} aria-hidden="true"/></span>
    <span className="metric-label">{label}</span><strong>{value??"—"}</strong>{detail&&<small>{detail}</small>}</>;
  return onClick?<button type="button" className="card metric metric-button" aria-pressed={active}
    onClick={onClick}>{content}</button>:<Card className="metric">{content}</Card>;
}
export const Select=({label,children,...props})=><label>{label}<select {...props}>{children}</select></label>;
export const SearchInput=({label,...props})=><label><Search size={16}/>{label}<input type="search" {...props}/></label>;
export const DateFilter=({value,onChange})=><label className="date-field"><span>Review date</span>
  <input aria-label="Review date" type="date" required value={value} onChange={(e)=>e.target.value&&onChange(e.target.value)}/></label>;
export const FilterBar=({children})=><div className="filter-bar">{children}</div>;
export const Tooltip=({label,children})=><span title={label}>{children}</span>;
export function Tabs({items,value,onChange}) {
  return <nav className="tab-row" aria-label="Section views">{items.map((item)=>
    <Button key={item.value} aria-pressed={value===item.value} onClick={()=>onChange(item.value)}>{item.label}</Button>)}</nav>;
}
export const Table=({caption,columns,rows,getKey,onActivate})=><div className="table-wrap"><table><caption>{caption}</caption>
  <thead><tr>{columns.map(c=><th key={c.key} scope="col">{c.label}</th>)}</tr></thead><tbody>
  {rows.map(row=><tr key={getKey(row)} className={onActivate?"selectable-row":undefined} onClick={onActivate?e=>{if(!e.target.closest("a,button,input,select,summary"))onActivate(row);}:undefined}>{columns.map(c=><td key={c.key}>{c.render?c.render(row):row[c.key]}</td>)}</tr>)}
  </tbody></table></div>;
export const Pagination=({page,onChange})=><nav aria-label="Pagination" className="filter-bar">
  <Button disabled={!page.offset} onClick={()=>onChange(Math.max(0,page.offset-page.limit))}>Previous</Button>
  <span>{page.total} records</span><Button disabled={page.next_offset==null} onClick={()=>onChange(page.next_offset)}>Next</Button></nav>;
export const ProgressBar=({value,total,label})=><progress value={value} max={total} aria-label={label}/>;
export const Skeleton=()=> <div className="skeleton" aria-hidden="true"/>;
export const LoadingState=({label="Loading monitoring data"})=><div className="feedback" role="status">
  <LoaderCircle aria-hidden="true" size={20}/><strong>{label}</strong><Skeleton/></div>;
export const EmptyState=({title="No records found",children})=><div className="feedback"><Database size={22}/><strong>{title}</strong>{children}</div>;
export const InlineAlert=({children})=><p className="inline-alert" role="status"><AlertCircle size={17}/>{children}</p>;
export const ErrorState=({error,retry})=><div className="feedback error" role="alert"><AlertCircle size={24}/>
  <strong>Monitoring data unavailable</strong><p>{error?.message}</p>{retry&&<Button onClick={retry}>Try again</Button>}</div>;
export function Dialog({title,open,onClose,children,className="",closeLabel="Close dialog"}) {
  const ref=useRef(null), id=useId(), opener=useRef(null);
  useEffect(()=>()=>{if(opener.current?.isConnected)opener.current.focus({preventScroll:true});},[]);
  useEffect(()=>{const dialog=ref.current;
    if(open&&!dialog.open) {opener.current=document.activeElement;dialog.showModal();}
    if(!open&&dialog.open) dialog.close();
  },[open]);
  return <dialog className={className} ref={ref} aria-labelledby={id} onCancel={onClose} onClose={onClose}>
    <div className="section-head"><h2 id={id}>{title}</h2><IconButton label={closeLabel} onClick={onClose}><X size={20}/></IconButton></div>
    {children}</dialog>;
}
export const Drawer=(props)=><Dialog className="drawer" closeLabel="Close navigation" {...props}/>;
export const Breadcrumbs=({title})=><nav aria-label="Breadcrumb" className="crumb"><Link to="/">Workspace</Link>
  <span aria-hidden="true">/</span><span aria-current="page">{title}</span></nav>;
export function EvidenceReference({source,label}) {
  const location=source.source_type==="PDF_PAGE"?"Page":"Data row";
  return <span className="evidence-ref" title={[source.project_id,...(source.applicable_milestone_ids||[]),source.role].filter(Boolean).join(" · ")}>
    {label&&label+" · "}{source.source_filename} · {location} {source.ordinal} · {source.source_effective_date||"Undated"}
    <small>Evidence {source.evidence_id}</small></span>;
}
const indian=new Intl.NumberFormat("en-IN",{maximumFractionDigits:2});
export function formatMoney(value) {
  if (!Number.isSafeInteger(value)) return "—";
  return "₹"+(Math.abs(value)>=1e7?indian.format(value/1e7)+" crore":Math.abs(value)>=1e5?indian.format(value/1e5)+" lakh":indian.format(value));
}
export function formatPercent(value) {
  return value==null || value==="" || !Number.isFinite(Number(value)) ? "—" : indian.format(Number(value))+"%";
}
