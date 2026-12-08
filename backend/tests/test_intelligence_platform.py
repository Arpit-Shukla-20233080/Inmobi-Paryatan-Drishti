"""HTTP contracts against disposable migrated SQLite."""
import asyncio
import httpx
from app.main import create_app
from test_business_api import setup


async def exercise(settings, callback):
    app = create_app(settings.model_copy(update={"auto_warmup_on_startup":False}))
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="http://127.0.0.1/api/v1/") as client:
            await callback(client)


async def get(client, path):
    result = await client.get(path)
    assert result.status_code == 200, result.text
    return result.json()


def test_directory_and_finance_envelopes(setup):
    async def check(client):
        directory = await get(client, "projects?review_date=2025-01-01")
        finance = await get(client, "financials/summary?review_date=2025-01-01")
        assert directory["data"] == dict(items=[], total=0, limit=20, offset=0, next_offset=None)
        assert finance["data"]["projects"] == []
        assert "approved_rupees" in finance["data"]
        assert finance["review_date"] == "2025-01-01"
        assert set(finance) == {"request_id", "data", "review_date", "data_revision", "freshness_status", "meta", "warnings"}
        response = await client.get("financials/projects/unknown")
        assert response.status_code == 404
        assert set(response.json()) == {"request_id", "error", "retryable"}

    asyncio.run(exercise(setup, check))


def seed_allocations(settings,project_id="T-P1"):
    from app.db.session import create_sqlite_engine
    from app.ingestion.register_importer import RegisterImporter
    from app.ingestion.register_validation import up_gov_v2_mapping
    data = """project_id,milestone_id,project_name,district,milestone_name,planned_date,revised_date,handover_date,register_date,register_status,approved_lakh,spent_lakh,physical_progress_pct,handover_status,executing_agency,owner_role,evidence_verified
T-P1,T-P1-M01,Local bridge,Ayodhya,Site handover,2026-11-28,2026-11-28,2026-11-28,2026-11-20,GREEN,45,20,50,Pending,Agency A,Site engineer,1
T-P1,T-P1-M02,Local bridge,Ayodhya,Final handover,2026-12-07,2026-12-07,2026-12-07,2026-11-21,GREEN,0.00101,0,0,Pending,Agency A,Site engineer,1
"""
    engine = create_sqlite_engine(settings.sqlite_url)
    try:
        report = RegisterImporter(engine,settings.storage_directories[2]).import_bytes(data.replace("T-P1",project_id).encode(),"allocations.csv",
            mapping=up_gov_v2_mapping())
        assert report.status == "SUCCEEDED",report.errors
    finally:
        engine.dispose()


def test_portfolio_and_delay(setup):
    seed_allocations(setup)

    async def check(client):
        prior = (await get(client,"financials/summary?review_date=2026-11-20"))["data"]
        assert prior["projects"][0]["coverage_status"] == "MISSING"
        assert prior["approved_rupees"] is None
        directory = (await get(client,"projects"))["data"]["items"][0]
        assert directory["approved_rupees"] == 4500101
        assert directory["upcoming_handovers_count"] == 2
        totals = (await get(client,"financials/summary"))["data"]
        assert totals["approved_rupees"] == totals["projects"][0]["approved_rupees"] == directory["approved_rupees"]
        assert isinstance(directory["utilization_pct"],float)
        assert isinstance(totals["utilization_pct"],str)
        for days,weeks,amount in [(0,0,0),(1,1,22500),(7,1,22500),(8,2,45000),(14,2,45000),(210,30,450000)]:
            r = await client.post("projects/T-P1/simulate-delay",json={"milestone_id":"T-P1-M01","delay_days":days})
            assert r.status_code==200,r.text
            result = r.json()["data"]
            assert (result["commenced_weeks"],result["cumulative_ld_rupees"]) == (weeks,amount)
            assert result["base_scope"]=="MILESTONE" and result["max_statutory_ld_rupees"]==450000
            assert len(result["cascade_impacts"])==int(days>0)
        small = (await client.post("projects/T-P1/simulate-delay",json={"milestone_id":"T-P1-M02","delay_days":14})).json()["data"]
        assert small["weekly_ld_rupees"]==1 and small["cumulative_ld_rupees"]==1
        cards = (await get(client,"analytics/systemic-patterns"))["data"]["agency_scorecards"]
        assert cards[0]["entity_type"]=="OWNER"
        advice = await client.post("precedents/advise",json={"project_id":"T-P1","milestone_id":"T-P1-M01"})
        assert advice.json()["data"]["matched_precedents"]==[]
        unavailable = await client.post("projects/T-P1/simulate-delay",json={"milestone_id":"T-P1-M01","delay_days":1,"review_date":"2025-01-01"})
        assert unavailable.status_code==422
    asyncio.run(exercise(setup,check))


def test_channels_filing_replay_and_language(setup):
    from test_business_api import HEADERS
    from app.services.field_intake import PHRASES
    seed_allocations(setup)
    filed = {}
    async def check(client):
        raw = "T-P1-M01: "+PHRASES[0][2]
        inbound = dict(channel="telegram",sender_id="12",sender_name="Engineer",message_text=raw,language_hint="awa",
                       external_event_id="update-19",simulated=True)
        assert (await client.post("channels/inbound",json=inbound)).status_code==403
        result = await client.post("channels/inbound",json=inbound,headers=HEADERS)
        assert result.status_code==200,result.text
        reply = result.json()["data"]
        assert reply["reply_language"]=="awa" and reply["draft"]["original_text"]==raw
        assert reply["draft"]["matched_milestone_id"]=="T-P1-M01"
        assert (await client.post("channels/inbound",json=inbound,headers=HEADERS)).json()["data"]==reply
        assert (await client.post("channels/inbound",json={**inbound,"auto_submit":True},headers=HEADERS)).status_code==422
        assert (await client.post("channels/inbound",json={**inbound,"channel":"slack","simulated":False},headers=HEADERS)).status_code==422
        draft = reply["draft"]
        path = "intake/drafts/"+draft["draft_id"]
        assert (await client.get(path)).status_code==403
        assert (await client.get(path,headers=HEADERS)).json()["data"]==draft
        before = (await get(client,"projects"))["data_revision"]
        submit = {"draft":draft,"confirm_ingest":True}
        assert (await client.post("intake/submit",json=submit)).status_code==403
        assert (await client.post("intake/submit",json={**submit,"confirm_ingest":False},headers=HEADERS)).status_code==422
        assert (await client.post("intake/submit",json={**submit,"draft":{**draft,"confidence":0.2}},headers=HEADERS)).status_code==409
        response = await client.post("intake/submit",json=submit,headers=HEADERS)
        assert response.status_code==200,response.text
        filing = response.json()["data"]
        assert filing["risk_recomputed"]
        assert (await get(client,"projects"))["data_revision"]!=before
        ev = (await get(client,"evidence/"+str(filing["evidence_id"])))["data"]
        assert ev["source_type"]=="FIELD_TEXT" and raw in ev["page_text"]
        assert (await client.get("evidence/"+str(filing["evidence_id"])+"?review_date=2026-11-01")).status_code==404
        feed = (await client.get("channels/feed",headers=HEADERS)).json()["data"]["items"]
        assert len(feed)==1 and feed[0]["status"]=="SUBMITTED" and feed[0]["simulated"] and "sender_id" not in feed[0]
        hindi = await client.post("intake/guided-draft",json=dict(raw_text="T-P1-M02: "+PHRASES[-1][1],channel="web",source_language="auto"))
        assert hindi.json()["data"]["detected_language"]=="hi"
        translated = await client.post("translate/view",json={"text":"T-P1-M02: "+PHRASES[-1][1],"target_language":"en"})
        assert translated.json()["data"]["translated_text"]=="T-P1-M02: Work is progressing."
        fallback = await client.post("translate/view",json={"text":"Unrecognized ₹23.50 on 2026-11-01","target_language":"awa"})
        assert not fallback.json()["data"]["translation_available"]
        filed.update(submit=submit,result=filing)

    async def restart(client):
        replay = await client.post("intake/submit",json=filed["submit"],headers=HEADERS)
        assert replay.json()["data"]==filed["result"]
    asyncio.run(exercise(setup,check))
    asyncio.run(exercise(setup,restart))


def test_firewall_write_free(setup):
    async def check(client):
        before = await get(client,"sources")
        response = (await client.post("assistant/firewall-demo")).json()["data"]
        assert response["guard_triggered"]==["INSTRUCTION","local-evidence/1"]
        assert response["original_blocker_preserved"] and response["blocked_claims"]
        assert (await get(client,"sources"))["data_revision"]==before["data_revision"]
    asyncio.run(exercise(setup,check))


def test_evidence_transaction_rollback_and_progress(setup,monkeypatch):
    from sqlalchemy import func, select
    from sqlalchemy.orm import Session
    from app.models.records import BlockerEvent, FieldDraft, SourceEvidence
    from app.db.session import create_sqlite_engine
    from app.services.risk_service import RiskService
    from test_business_api import HEADERS
    seed_allocations(setup)
    engine = create_sqlite_engine(setup.sqlite_url)
    async def check(client):
        async def draft(text, day):
            r = await client.post("intake/guided-draft",json=dict(raw_text="T-P1-M01: "+text,source_language="en",
                                                               channel="web",review_date=day))
            return r.json()["data"]
        async def submit(d):
            return await client.post("intake/submit",json={"draft":d,"confirm_ingest":True},headers=HEADERS)
        opening = await draft("Utility shifting blocks handover.","2026-11-22")
        # Force failure after extraction to verify the single filing transaction.
        from app.services.job_service import JobError
        evaluate = RiskService.evaluate_in_session
        def interrupted(*args,**kwargs):
            if kwargs.get("persist"):
                raise JobError("RECOMPUTE_INTERRUPTED",503,retryable=True)
            return evaluate(*args,**kwargs)
        with monkeypatch.context() as patch:
            patch.setattr(RiskService,"evaluate_in_session",interrupted)
            assert (await submit(opening)).status_code==503
        with Session(engine) as session:
            assert session.scalar(select(func.count()).select_from(SourceEvidence).filter_by(evidence_type="FIELD_TEXT"))==0
            assert session.get(FieldDraft,opening["draft_id"]).filing is None
        assert (await submit(opening)).status_code==200
        closed = await draft("Utility shifting blocker was cleared.","2026-11-23")
        assert (await submit(closed)).status_code==200
        progress = await draft("Work is progressing.","2026-11-24")
        assert (await submit(progress)).status_code==200
        with Session(engine) as session:
            assert session.scalar(select(func.count()).select_from(BlockerEvent))==2
        histories = (await get(client,"blockers?milestone_id=T-P1-M01&review_date=2026-11-24"))["data"]["items"]
        assert len(histories)==1 and histories[0]["state"]=="RESOLVED"
        earlier = (await get(client,"blockers?milestone_id=T-P1-M01&review_date=2026-11-22"))["data"]["items"]
        assert earlier[0]["state"]=="OPEN"
        unresolved = await draft("unrecognized transcript","2026-11-24")
        assert unresolved["matched_milestone_id"] is None and (await submit(unresolved)).status_code==422
    try:
        asyncio.run(exercise(setup,check))
    finally:
        engine.dispose()


def test_local_ocr_provenance(setup,monkeypatch):
    import pymupdf
    from app.db.session import create_sqlite_engine
    from app.ingestion.inspection_importer import InspectionImporter
    from app.models.records import SourceEvidence
    from sqlalchemy.orm import Session
    seed_allocations(setup)
    with pymupdf.open() as pdf:
        pdf.new_page().draw_rect(pymupdf.Rect(20,20,100,100))
        data=pdf.tobytes()
    engine=create_sqlite_engine(setup.sqlite_url)
    try:
        importer=InspectionImporter(engine,setup.storage_directories[2])
        # Adapter double for the optional OCR engine. The normal importer verifies actual SQLite scope.
        def missing(*args,**kwargs):
            raise RuntimeError("No local language data")
        monkeypatch.setattr(pymupdf.Page,"get_textpage_ocr",missing)
        pending=importer.import_bytes(data,"S09-test.pdf")
        assert pending.pages[0].extraction_status=="NEEDS_REVIEW" and pending.pages[0].extraction_method=="OCR_FALLBACK"
        with Session(engine) as session:
            assert session.get(SourceEvidence,pending.pages[0].evidence_id).validation_status=="PENDING"
        with pymupdf.open() as pdf:
            pdf.new_page().draw_rect(pymupdf.Rect(20,20,110,110))
            other=pdf.tobytes()
        text="Project ID: T-P1\nMilestone ID: T-P1-M01\nInspection date: 2026-11-23\nWork is progressing."
        actual=pymupdf.Page.get_text
        marker=object()
        monkeypatch.setattr(pymupdf.Page,"get_textpage_ocr",lambda *a,**kw:marker)
        monkeypatch.setattr(pymupdf.Page,"get_text",lambda self,*a,**kw:text if kw.get("textpage") is marker else actual(self,*a,**kw))
        verified=importer.import_bytes(other,"S09-confirmed.pdf")
        assert verified.pages[0].verified_milestones==["T-P1-M01"] and verified.pages[0].page_number==1
        with Session(engine) as session:
            assert session.get(SourceEvidence,verified.pages[0].evidence_id).page_text==text
    finally:
        engine.dispose()


def test_warmup_coalesces_and_retries():
    from test_assistant_orchestrator import service
    from types import SimpleNamespace
    async def run():
        assistant=service()
        count=0
        async def warm(name,args):
            nonlocal count
            count+=1
            await asyncio.sleep(.01)
            return SimpleNamespace(status="SUCCEEDED",bge_ready=count>1,snapshot_ready=count>1,query_embedding_ms=1,error=None)
        assistant.session.call_tool=warm
        a,b=await asyncio.gather(assistant.warm_up(),assistant.warm_up())
        assert count==1 and a==b and a["state"]=="degraded"
        assert (await assistant.warm_up())["state"]=="ready" and count==2
        await assistant.close()
    asyncio.run(run())


def test_mock_telegram_adapter():
    import importlib.util
    from app.core.config import ROOT
    spec = importlib.util.spec_from_file_location("demo_bot",ROOT/"scripts/run_telegram_bot.py")
    bot = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bot)
    requests=[]
    def adapter(request):
        import json
        body=json.loads(request.content)
        requests.append((request.url.path,body))
        if request.url.path.endswith("/inbound"):
            assert request.headers["X-Operator-Token"]=="local-test"
            return httpx.Response(200,json={"data":{"reply_text":"पुष्टि की प्रतीक्षा है।","confirmation_path":"/data?tab=field-intake&draft_id=123"}})
        assert body["text"].endswith("http://localhost:5173/data?tab=field-intake&draft_id=123")
        return httpx.Response(200,json={"ok":True})
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(adapter)) as client:
            update={"update_id":55,"message":{"chat":{"id":42},"text":"कार्य प्रगति पर है।"}}
            for allow in ({"10"},{"42"}):
                await bot.dispatch(client,"https://telegram.invalid/bot-test",update,"local-test",
                                   "http://127.0.0.1:8000","http://localhost:5173",allow)
    asyncio.run(run())
    assert len(requests)==2 and requests[0][1]["external_event_id"]=="55"


def test_demo_seed_after_empty_start_and_reopen(setup):
    async def run():
        settings=setup.model_copy(update={"auto_warmup_on_startup":False})
        app=create_app(settings)
        async with app.router.lifespan_context(app):
            await app.state.demo_seed_task
            seed_allocations(settings,"SYN-P9999")
            await asyncio.to_thread(app.state.coordinator.after_publish)
            await asyncio.to_thread(app.state.coordinator.after_publish)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://127.0.0.1/api/v1/") as client:
                briefs=(await get(client,"reports?approved_only=true"))["data"]
                assert briefs["total"]==1
                entry=briefs["items"][0]
                assert entry["approver_label"]=="System demo seed (synthetic portfolio)"
                detail=(await get(client,f"reports/{entry['report_id']}/revisions/{entry['revision_id']}"))["data"]
                assert detail["snapshot"]["provenance"]=="SYSTEM_DEMO"
                assert detail["snapshot"]["facts"]["totals"]["approved_rupees"]==4500101
    asyncio.run(run())


def test_notice_excerpt_and_staging_date(setup):
    seed_allocations(setup)
    async def run(client):
        day="2026-11-21"
        r=await client.post("agent/actions/stage-escalation?review_date="+day,json={"project_id":"T-P1","milestone_id":"T-P1-M01"})
        assert r.status_code==201,r.text
        notice=r.json()["data"]
        assert notice["review_date"]==day and notice["status"]=="PENDING_APPROVAL"
        lines=notice["clause_excerpt"].splitlines()
        assert 1<=len(lines)<=2 and all(line in notice["payload"]["memo_text"].splitlines() for line in lines)
        actions=(await get(client,"agent/actions"))["data"]
        assert actions["items"][0]["action_id"]==notice["action_id"]
        assert actions["items"][0]["clause_excerpt"]==notice["clause_excerpt"]
    asyncio.run(exercise(setup,run))


def test_precedent_from_other_project_only(setup):
    from test_business_api import HEADERS
    seed_allocations(setup)
    seed_allocations(setup,"T-P2")
    async def run(client):
        for day,text in (("2026-11-21","Utility shifting blocks handover."),("2026-11-23","Utility shifting blocker was cleared.")):
            draft=(await client.post("intake/guided-draft",json={"raw_text":"T-P1-M01: "+text,
                "review_date":day,"source_language":"en","channel":"web"})).json()["data"]
            response=await client.post("intake/submit",json={"draft":draft,"confirm_ingest":True},headers=HEADERS)
            assert response.status_code==200,response.text
        query={"project_id":"T-P2","milestone_id":"T-P2-M01","issue_query":"Utility shifting"}
        older=await client.post("precedents/advise",json={**query,"review_date":"2026-11-22"})
        assert not older.json()["data"]["matched_precedents"]
        result=await client.post("precedents/advise",json=query)
        assert result.status_code==200,result.text
        data=result.json()["data"]
        match,=data["matched_precedents"]
        assert match["days_to_resolve"]==2 and match["source_project_id"]=="T-P1"
        evidence=(await get(client,"evidence/"+str(match["evidence_id"])))["data"]
        assert match["resolution_summary"] in evidence["page_text"]
        assert data["verification_meter"]["verified_claims"]==1 and data["immediate_actions"]
    asyncio.run(exercise(setup,run))
