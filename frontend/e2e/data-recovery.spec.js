import {expect,test} from "@playwright/test";

const id="a".repeat(32);
const baseline="2026-11-24";
const endpoint="/api/v1/jobs/"+id;
const stages=["IMPORT","ASSOCIATE","EXTRACT","INDEX","RECONCILE","PUBLISH"];
const stamp="2026-12-05T10:00:00Z";
const statusPayload=(status,retryable,stageStates)=>{
  const stage_results=Object.fromEntries(stages.map((name,i)=>[name,{status:stageStates[i],duration_ms:i===0?120:null,
    results:i===0?{imports:[22],documents:[14],new_sources:1}:{} }]));
  const record={job_id:id,job_type:"INSPECTIONS",review_date:baseline,status,files:[{filename:"Controlled synthetic fixture.pdf",size:1234}],
    created_at:stamp,updated_at:stamp,started_at:stamp,completed_at:null,attempted_count:status==="INTERRUPTED"?1:2,
    affected_project_ids:["SYN-01"],source_import_references:[22],stage_results,current_stage:"EXTRACT",
    retryable,error_code:status==="INTERRUPTED"?"WORKER_INTERRUPTED":null};
  const fresh=status==="INTERRUPTED"?"STALE":status==="RUNNING"||status==="QUEUED"?"PROCESSING":"CURRENT";
  return {request_id:"synthetic-browser-recovery",data:record,review_date:baseline,data_revision:"14/base/base",
    freshness_status:fresh,warnings:[],meta:{source_revision:14,monitoring_revision:"base",retrieval_revision:"base",
      monitoring:fresh,retrieval:"STALE"}};
};
const interrupted=statusPayload("INTERRUPTED",true,["COMPLETED","COMPLETED","BLOCKED","PENDING","PENDING","PENDING"]);
const queued=statusPayload("QUEUED",false,["COMPLETED","COMPLETED","BLOCKED","PENDING","PENDING","PENDING"]);
const active=statusPayload("RUNNING",false,["COMPLETED","COMPLETED","RUNNING","PENDING","PENDING","PENDING"]);
const finished=statusPayload("COMPLETED_WITH_WARNINGS",false,["COMPLETED","COMPLETED","COMPLETED","FAILED","COMPLETED","COMPLETED"]);

test("controlled interrupted job restores, retries once, and halts polling at a terminal state",async({page})=>{
  let posts=0, reads=0, afterRetry=0;
  await page.route("**/api/v1/jobs?**",route=>route.fulfill({json:{
    ...interrupted,data:{items:[interrupted.data],total:1,next_offset:null,limit:10,offset:0},
  }}));
  await page.route("**"+endpoint,route=>{
    reads++;
    if(posts) afterRetry++;
    return route.fulfill({json:!posts?interrupted:afterRetry<2?active:finished});
  });
  await page.route("**"+endpoint+"/retry",async route=>{
    if(route.request().method()==="OPTIONS") return route.fulfill({status:204,headers:{
      "access-control-allow-origin":"*","access-control-allow-methods":"POST","access-control-allow-headers":"x-operator-token",
    }});
    posts++;
    expect(route.request().headers()["x-operator-token"]).toBe("controlled-operator-token");
    await new Promise(resolve=>setTimeout(resolve,450));
    return route.fulfill({status:202,json:queued});
  });
  await page.setViewportSize({width:1440,height:1000});
  await page.goto("/data?review_date="+baseline+"&tab=jobs&job="+id);
  const selected=page.getByTestId("job-id").locator("..");
  await expect(selected.getByRole("status").getByText("Interrupted",{exact:true})).toBeVisible();
  await expect(selected.getByText("Blocked",{exact:true})).toBeVisible();
  await page.reload();
  await expect(selected.getByRole("status").getByText("Interrupted",{exact:true})).toBeVisible();
  await expect(page.getByRole("button",{name:"Retry saved job"})).toBeDisabled();
  await page.screenshot({path:"../storage/benchmarks/phase19-interrupted-controlled.png",fullPage:true,animations:"disabled"});
  await page.getByLabel("Local operator token").fill("controlled-operator-token");
  await page.getByRole("button",{name:"Retry saved job"}).press("Enter");
  await expect(page.getByRole("button",{name:"Requesting retry"})).toBeDisabled();
  await expect(selected.getByRole("status").getByText("Running",{exact:true})).toBeVisible();
  await expect(selected.getByRole("status").getByText("Completed with warnings",{exact:true})).toBeVisible();
  await expect(selected.getByText("Failed",{exact:true})).toBeVisible();
  await expect(page.getByRole("button",{name:"Retry saved job"})).toHaveCount(0);
  const finishedReads=reads;
  await new Promise(resolve=>setTimeout(resolve,1800));
  expect(posts).toBe(1);
  expect(reads).toBe(finishedReads);
  await page.screenshot({path:"../storage/benchmarks/phase19-warning-controlled.png",fullPage:true,animations:"disabled"});
});
