"""Exercise the local ASGI app on a disposable database from import_intelligence_demo."""
import argparse
import asyncio
from pathlib import Path
import sys

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"backend"))
from app.core.config import Settings
from app.main import create_app


async def smoke(storage,verify_index):
    if not (storage/"demo.sqlite").is_file():
        raise ValueError("Expected the disposable demo.sqlite import")
    settings = Settings(_env_file=None,storage_root=storage,database_url="sqlite:///"+(storage/"demo.sqlite").as_posix(),
        local_operator_token="disposable-smoke-operator",llm_provider="ollama")
    app = create_app(settings)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://127.0.0.1/api/v1/",
                                     headers={"X-Operator-Token":"disposable-smoke-operator"}) as client:
            async def call(path,body=None):
                response = await client.get(path) if body is None else await client.post(path,json=body)
                if response.status_code>=400:
                    raise RuntimeError((path,response.status_code,response.text))
                print(path,response.status_code,flush=True)
                return response.json()["data"]
            projects = await call("projects?limit=50")
            finances = await call("financials/summary")
            assert projects["total"] == len(finances["projects"]) == 50
            assert sum(p["approved_rupees"] for p in finances["projects"])==finances["approved_rupees"]
            patterns = await call("analytics/systemic-patterns")
            print("Owner scorecards and clusters",len(patterns["agency_scorecards"]),len(patterns["bottleneck_clusters"]),flush=True)
            pid,mid="SYN-P0001","SYN-P0001-M03"
            await call("projects/"+pid+"/simulate-delay",{"milestone_id":mid,"delay_days":14})
            await call("precedents/advise",{"project_id":pid,"milestone_id":mid,"issue_query":"utility shifting"})
            reply = await call("channels/inbound",dict(channel="simulator",sender_id="demo",sender_name="Synthetic field officer",
                message_text=mid+": काम चलत बा।",language_hint="awa",external_event_id="demo-progress-v1"))
            draft = await call("intake/drafts/"+reply["draft"]["draft_id"])
            filing = await call("intake/submit",dict(draft=draft,confirm_ingest=True))
            assert (await call("intake/submit",dict(draft=draft,confirm_ingest=True))) == filing
            evidence = await call("evidence/"+str(filing["evidence_id"]))
            assert evidence["source_type"]=="FIELD_TEXT"
            assert (await call("channels/feed"))["items"][0]["status"]=="SUBMITTED"
            assert (await call("assistant/firewall-demo",{}))["original_blocker_preserved"]
            actions = (await call("agent/actions"))["items"]
            assert any(a["status"]=="PENDING_APPROVAL" and a["clause_excerpt"] for a in actions)
            assert all(a["status"]=="PENDING_APPROVAL" for a in actions)
            print("Pending review items", len(actions), flush=True)
            answer = await call("assistant/ask", {"question":"Portfolio expenditure", "language":"hi"})
            assert answer["agent_trace"] and answer["verification_meter"] is not None,answer["answer_status"]
            assert answer["verification_meter"]["rupee_exact"], answer["verification_meter"]
            print("Assistant release",answer["validation"]["validation_status"],answer["verification_meter"],flush=True)
            if verify_index:
                macro = await call("assistant/ask", {"question":"Show utility shifting bottlenecks across portfolio districts."})
                assert macro["retrieval_strategy"] == "TIER_1_THEN_LINKED_INSPECTIONS" and macro["citations"], macro
                assert macro["verification_meter"]["verified_claims"] > 0
                from app.mcp.contracts import INSPECTION
                for cutoff in ("2026-11-24","2026-11-10"):
                    result = await app.state.assistant.session.call_tool(INSPECTION,dict(operation="semantic_search",
                        query="Utility shifting bottlenecks across portfolio districts",review_date=cutoff,top_k=2))
                    assert result.status=="SUCCEEDED" and result.evidence,(result.status,result.error)
                    for item in result.evidence:
                        exact = await call(f"evidence/{item.evidence_id}?review_date={cutoff}")
                        start,end = item.original_source_offsets
                        assert exact["page_text"][start:end]==item.original_passage and str(item.inspection_date)<=cutoff
                    print("Verified macro search",cutoff,[e.evidence_id for e in result.evidence],flush=True)
            status = await call("assistant/status")
            print("Warmup",status["warmup"],flush=True)
            await app.state.demo_seed_task
            reports = await call("reports?approved_only=true")
            assert reports["total"]==1,reports
            print("Approved portfolio seed",reports["items"][0]["approver_label"],flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--storage",type=Path,required=True)
    parser.add_argument("--verify-index",action="store_true")
    args=parser.parse_args()
    asyncio.run(smoke(args.storage.resolve(),args.verify_index))
