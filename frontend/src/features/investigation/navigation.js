import {useSearchParams} from "react-router";
import {useReview} from "../../context";

export const DEFAULT_DATE = "2026-11-24";
export const DEFAULT_WINDOW = 14;
export const WINDOWS = [7,14,21,30];

export function parseDate(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value || "")) return null;
  const date = new Date(value+"T00:00:00Z");
  return Number.isFinite(+date)&&date.toISOString().startsWith(value+"T")&&value.slice(0,4)!=="0000"?value:null;
}

export function positiveId(value) {
  const id=Number(value);
  return /^\d+$/.test(String(value))&&Number.isSafeInteger(id)&&id>0?id:null;
}

export function readContext(params) {
  const date=parseDate(params.get("review_date"))||DEFAULT_DATE;
  const window=Number(params.get("risk_window_days"));
  return {date,riskWindow:Number.isInteger(window)&&window>=1&&window<=90?window:DEFAULT_WINDOW};
}

export function investigationLink(path, context, fields={}) {
  const params=new URLSearchParams({review_date:context.date,risk_window_days:String(context.riskWindow)});
  for (const [key,value] of Object.entries(fields)) if(value!=null&&value!=="") params.set(key,String(value));
  return path+"?"+params;
}

export function projectPath(id) {
  return "/projects/"+encodeURIComponent(id);
}

export function useInvestigation() {
  const context=useReview();
  const [search,setSearch]=useSearchParams();
  function set(fields,options) {
    const updated=new URLSearchParams(search);
    for (const [key,value] of Object.entries(fields)) {
      if (value==null||value==="") updated.delete(key);
      else updated.set(key,String(value));
    }
    setSearch(updated,options);
  }
  return {...context,search,set,params:{review_date:context.date,risk_window_days:context.riskWindow},
    link:(path,fields)=>investigationLink(path,context,fields)};
}

