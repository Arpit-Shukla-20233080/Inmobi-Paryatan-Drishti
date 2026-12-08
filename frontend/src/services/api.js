import axios from "axios";
const origin = new URL(import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000");
if (!["http:", "https:"].includes(origin.protocol)) throw new Error("Invalid API URL");
export const api = axios.create({baseURL: origin.href.replace(/\/$/, "").replace(/\/api\/v1$/, "") + "/api/v1", timeout:30000});
export function parseEnvelope(body) {
  if (typeof body?.request_id !== "string" || !("data" in body) || typeof body.review_date !== "string" ||
      !Array.isArray(body.warnings) || !body.meta) throw new Error("Unexpected API response.");
  return body;
}
async function request(config, envelope = true) {
  let response;
  try {
    response = await api.request(config);
  } catch (failure) {
    if (axios.isCancel(failure)) throw failure;
    const r = failure.response;
    const body=r?.data instanceof Blob&&r.data.type.includes("application/json")?
      await r.data.text().then(JSON.parse).catch(()=>null):r?.data;
    const timedOut=["ECONNABORTED","ETIMEDOUT"].includes(failure.code);
    throw Object.assign(new Error(body?.error?.message || (timedOut?"The local request timed out.":"The local backend could not be reached.")), {
      routeMissing:r?.status===404 && (body?.detail==="Not Found" || ["HTTP_404","ROUTE_NOT_FOUND"].includes(body?.error?.code)), status:r?.status, code:body?.error?.code||(timedOut?"CLIENT_TIMEOUT":undefined), requestId:body?.request_id,
      retryable:body?.retryable ?? !r,
    });
  }
  return envelope ? parseEnvelope(response.data) : response.data;
}
export const read = (url, params, signal, envelope) => request({url,params,signal},envelope);
const officerBase = import.meta.env.OFFICER_API_ORIGIN ? import.meta.env.OFFICER_API_ORIGIN + "/api/v1" : api.defaults.baseURL;
export const operatorJob = (path,token,date,body,signal) => request({baseURL:officerBase,
  url:"/"+path,method:body?"POST":"GET",params:{review_date:date},data:body,signal,
  headers:{"X-Operator-Token":token},timeout:60000});
export const officerHealth = signal => request({baseURL:officerBase,url:"/health/ready",signal},false);
export function scopedOperation(path,token,{body,params,signal,pdf=false,audio=false}={}) {
  return request({baseURL:officerBase,url:"/officer/"+path,method:body===undefined?"GET":"POST",data:body,params,signal,
    headers:{Authorization:"Bearer "+token,...(body instanceof Blob?{"Content-Type":body.type}:{})},timeout:path==="assistant"?195000:120000,
    responseType:pdf||audio?"blob":"json"},false);
}
export function assistantVoice(path,{body,signal,audio=false}) {
  return request({url:"/assistant/"+path,method:"POST",data:body,signal,
    headers:body instanceof Blob?{"Content-Type":body.type}:undefined,
    timeout:120000,responseType:audio?"blob":"json"},false);
}
export const writeReport = (url,data,token) => request({url,method:"POST",data,
  headers:token?{"X-Operator-Token":token}:undefined});
export async function reportPdf(url,signal) {
  if(!/^\/reports\/\d+\/revisions\/\d+\/(preview|pdf)$/.test(url)) throw new TypeError("Invalid report PDF reference");
  const blob=await request({url,signal,responseType:"blob"},false);
  if(blob.type.split(";")[0]!=="application/pdf") throw new Error("Invalid PDF format");
  return blob;
}
function assistantTimeout(value,fallback) {
  const ms=Number(value);
  return Number.isSafeInteger(ms)&&ms>=1000?ms:fallback;
}
export async function askAssistant(data,signal) {
  const config={url:"/assistant/ask",method:"POST",signal,timeout:assistantTimeout(import.meta.env.VITE_ASSISTANT_TIMEOUT_MS,195000)};
  try {return await request({...config,data});}
  catch(error){
    // The V2 validation handler rejects extra fields before entering the assistant route.
    if(!data.language||error.status!==422||error.code!=="INVALID_REQUEST"||signal?.aborted)throw error;
    const legacy={...data};delete legacy.language;
    return request({...config,data:legacy});
  }
}
export function warmAssistant() {
  return request({url:"/assistant/warmup",method:"POST",
    timeout:assistantTimeout(import.meta.env.VITE_ASSISTANT_WARMUP_TIMEOUT_MS,300000)});
}
export function upload(kind, form, token, review_date, onUploadProgress) {
  if (!["register","inspections"].includes(kind)) throw new TypeError("Invalid import type");
  return request({url:"/imports/"+kind,method:"POST",data:form,params:{review_date},onUploadProgress,
    timeout:60000,headers:{"X-Operator-Token":token}});
}
export function retryJob(id, token) {
  if (!/^[a-f0-9]{32}$/.test(id)) throw new TypeError("Invalid job identifier");
  return request({url:"/jobs/"+id+"/retry",method:"POST",headers:{"X-Operator-Token":token}});
}
export async function documentBlob(id, signal) {
  if (!Number.isSafeInteger(id) || id<1) throw new TypeError("Invalid document ID");
  const blob=await request({url:"/documents/"+id+"/content",signal,responseType:"blob"},false);
  if (!["application/pdf","text/csv"].includes(blob.type.split(";")[0])) throw new Error("Invalid source format");
  return blob;
}

export const officerRequest=(url,{body,params,token,signal,timeout}={})=>request({url,params,signal,timeout,method:body===undefined?"GET":"POST",data:body,headers:token?{"X-Operator-Token":token}:undefined});

export function noticeBlob(actionId) {
  return request({url: `/agent/actions/${encodeURIComponent(actionId)}/notice-pdf`, responseType: "blob", timeout: 60000}, false);
}
