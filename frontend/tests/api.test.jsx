import {expect,it,vi} from "vitest";
import {api,parseEnvelope,read} from "@/services/api";
it("parses the shared envelope and rejects malformed values",()=>{
  const r={request_id:"demo",review_date:"2026-11-24",data:{},warnings:[],meta:{}};
  expect(parseEnvelope(r)).toBe(r);
  expect(()=>parseEnvelope({data:[]})).toThrow("Unexpected API response");
});
it("preserves safe backend error and request identity",async()=>{
  const spy=vi.spyOn(api,"request").mockRejectedValueOnce({response:{status:404,data:{request_id:"case-1",
    error:{code:"NOT_FOUND",message:"Record unavailable"},retryable:false}}});
  await expect(read("/projects/nope",{})).rejects.toMatchObject({status:404,code:"NOT_FOUND",requestId:"case-1",retryable:false});
  spy.mockRestore();
});
