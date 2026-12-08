"""Backend-only jury demonstration on a disposable copy of an imported synthetic V2 runtime."""

import argparse
from collections import defaultdict
from contextlib import closing, contextmanager
from datetime import date
from hashlib import sha256
import json
import math
import platform
from pathlib import Path
from shutil import copytree
import sqlite3
import subprocess
from statistics import median
import sys
from tempfile import TemporaryDirectory
from time import perf_counter, sleep

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.core.config import Settings
from app.db.session import create_sqlite_engine
from app.main import create_app
from app.models.operations import Assignment, Case, CaseEvent, Delivery
from app.models.records import SourceEvidence
from app.services.case_policy import tick
from app.services.officer_access import seed_demo


def restart_probe(data):
    root = Path(data["root"])
    settings = Settings(
        _env_file=None,
        storage_root=root,
        database_url="sqlite:///" + (root / "jury.sqlite").as_posix(),
        officer_mode=True,
        auto_warmup_on_startup=False,
        telegram_delivery_enabled=False,
        llm_provider="ollama",
        model_cache_directory=root / "empty-cache",
        chroma_persist_directory=root / "empty-index",
        review_date=date(2026, 11, 24),
    )
    app = create_app(settings, ollama_transport=httpx.MockTransport(lambda _: httpx.Response(503)))
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 50002)) as client:
        prefix = "/api/v1/officer/"
        auth = {"Authorization": "Bearer " + data["officer"]}
        replay = client.post(
            prefix + "drafts/" + data["draft"] + "/confirm",
            json={"revision": data["revision"], "confirmed": True},
            headers={"Authorization": "Bearer " + data["contractor"]},
        )
        assert replay.json() == data["filing"]
        cid = data["filing"]["case_id"]
        assert (
            client.get(prefix + f"cases/{cid}?review_date=2026-11-25", headers=auth).json()["history"][-1][
                "state"
            ]
            == "RESOLVED"
        )
        inbox = client.get(prefix + "inbox?review_date=2026-11-25", headers=auth)
        assert inbox.status_code == 200 and all(e["case_id"] != cid for e in inbox.json())
        pdf = client.post(prefix + f"briefs/{data['rid']}/export", headers=auth)
        assert pdf.status_code == 200 and sha256(pdf.content).hexdigest() == data["pdf"]


def prepare_workspace(source, root):
    assert source.resolve() != root.resolve()
    root.mkdir(exist_ok=True)
    with closing(
        sqlite3.connect((source / "demo.sqlite").resolve().as_uri() + "?mode=ro", uri=True)
    ) as original:
        counts = [
            original.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
            for name in ("projects", "milestones")
        ]
        assert (
            counts == [50, 159]
            and not original.execute("SELECT 1 FROM projects WHERE external_id NOT LIKE 'SYN-P%'").fetchone()
        )
        with closing(sqlite3.connect(root / "jury.sqlite")) as target:
            original.backup(target)
    copytree(source / "documents", root / "documents")
    settings = Settings(
        _env_file=None,
        database_url="sqlite:///" + (root / "jury.sqlite").as_posix(),
        storage_root=root,
        officer_mode=True,
        auto_warmup_on_startup=False,
        llm_provider="ollama",
        chroma_persist_directory=root / "empty-index",
        model_cache_directory=root / "empty-cache",
        review_date=date(2026, 11, 24),
        telegram_delivery_enabled=False,
    )
    engine = create_sqlite_engine(settings.sqlite_url)
    with Session(engine) as session, session.begin():
        creds = seed_demo(session)
    return settings, engine, creds


def run(source, root, samples, with_model, cold_model=False):
    settings, engine, creds = prepare_workspace(source, root)
    tick(engine, settings, settings.review_date)
    metrics, queries = defaultdict(list), defaultdict(list)
    inference = []
    model_requests = []

    def outage(request):
        model_requests.append(request.url.path)
        raise httpx.ConnectError("Synthetic outage: model disconnected", request=request)

    @contextmanager
    def server(model=False):
        app = create_app(settings, ollama_transport=None if model else httpx.MockTransport(outage))
        with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 50001)) as client:
            counter = [0]

            def count(*args):
                counter[0] += 1

            for db in (app.state.engine, app.state.reader):
                event.listen(db, "before_cursor_execute", count)

            def call(path, *, role="project", body=None, status=200, label=None, post=False):
                start, initial = perf_counter(), counter[0]
                resp = client.request(
                    "POST" if body is not None or post else "GET",
                    "/api/v1/officer/" + path,
                    json=body,
                    headers={"Authorization": "Bearer " + creds[role]},
                )
                assert resp.status_code == status, (path, resp.status_code, resp.text[:800])
                if label:
                    metrics[label].append(1000 * (perf_counter() - start))
                    queries[label].append(counter[0] - initial)
                return (
                    resp.content
                    if resp.headers.get("content-type", "").startswith("application/pdf")
                    else resp.json()
                )

            yield call, client

    project, milestone = "SYN-P0001", "SYN-P0001-M03"

    def intake(call, text, language="hi", fields=None):
        return call(
            "drafts",
            role="contractor",
            status=201,
            body=dict(project=project, text=text, language=language, fields=fields),
        )

    def commit(call, draft, label=None):
        return call(
            "drafts/" + draft["draft_id"] + "/confirm",
            role="contractor",
            body={"confirmed": True, "revision": draft["revision"]},
            label=label,
        )

    try:
        with server() as (call, client):
            settings.chroma_persist_directory.rmdir()
            settings.model_cache_directory.rmdir()
            assert client.get("/api/v1/health/ready").json() == {
                "status": "ready",
                "core_ready": True,
                "ai_available": False,
            }
            assert client.get("/api/v1/projects").status_code == 403
            assert client.get("/api/v1/officer/projects").status_code == 401
            assert len(call("projects")) == 1
            audits = {}
            for level, key in (
                ("project", project),
                ("city", "DEMO-CITY-1"),
                ("district", "Ayodhya"),
                ("state", "UP"),
            ):
                a = audits[level] = call(
                    f"audits/{level}/{key}?detail=true", role=level, label=level + "_drilldown"
                )
                complete = [f for f in a["finances"] if f["coverage"] == "COMPLETE"]
                assert (
                    sum(f["approved_rupees"] for f in complete)
                    == a["metrics"]["financial_totals"]["approved_rupees"]
                )
                assert (
                    sum(f["spent_rupees"] for f in complete)
                    == a["metrics"]["financial_totals"]["spent_rupees"]
                )
            # Independently summed from the approved V2 register, in integer rupees.
            exact = {
                "project": (1, 2869812, 2400678),
                "city": (2, 6194812, 4264082),
                "district": (3, 9554812, 6180492),
                "state": (50, 331203781, 203026697),
            }
            for level, (projects, approved, spent) in exact.items():
                totals = audits[level]["metrics"]["financial_totals"]
                assert (
                    len(audits[level]["projects"]),
                    totals["approved_rupees"],
                    totals["spent_rupees"],
                ) == (projects, approved, spent)
            assert audits["state"]["metrics"]["inspections"] == 318
            outside = call(
                "drafts",
                role="state",
                status=201,
                body=dict(
                    project="SYN-P0032", language="en", text="SYN-P0032-M04: Structural QA blocks handover."
                ),
            )
            below = call(
                "drafts/" + outside["draft_id"] + "/confirm",
                role="state",
                body=dict(revision=1, confirmed=True),
            )
            recommendation = call(f"cases/{below['case_id']}", role="state")["history"][-1]
            assert (
                recommendation["state"] == "RECOMMEND"
                and recommendation["facts"]["inputs"]["days_remaining"] == 27
            )
            call("audits/state/UP", status=403)
            foreign_brief = call(f"cases/{below['case_id']}/brief", role="state", post=True)
            call(f"briefs/{foreign_brief['revision_id']}/export", post=True, status=403)
            call("audits/project/SYN-P0002", role="district", status=403)
            ref = audits["project"]["finances"][0]["citations"][0]["evidence_id"]
            assert call(f"evidence/{ref}")["type"] == "CSV_ROW"
            other = next(f for f in audits["state"]["finances"] if f["project_id"] == "SYN-P0002")
            call("evidence/" + str(other["citations"][0]["evidence_id"]), status=403)
            prior_day = call("audits/project/" + project + "?review_date=2026-11-19")
            assert prior_day["metrics"]["financial_totals"]["approved_rupees"] is None
            draft = intake(call, milestone + ": बिजली की लाइन हटाने का काम लंबित है।")
            fields = draft["fields"].copy()
            assert fields["form"] == "S11"
            fields["evidence_ids"] = [other["citations"][0]["evidence_id"]]
            path = "drafts/" + draft["draft_id"]
            call(
                path + "/correct",
                role="contractor",
                body=dict(language="hi", fields=fields, revision=1),
                status=422,
            )
            target = next(d for d in audits["project"]["milestones"] if d["milestone_id"] == milestone)
            fields["evidence_ids"] = [
                next(r["evidence_id"] for r in target["citations"] if r["role"] == "REGISTER_STATUS")
            ]
            draft = call(
                path + "/correct", role="contractor", body=dict(language="hi", fields=fields, revision=1)
            )
            call(path + "/confirm", role="contractor", body=dict(revision=1, confirmed=True), status=409)
            call(path, role="district", status=404)
            urgent = commit(call, draft, "urgent_confirm")
            assert urgent == commit(call, draft)
            cid, eid = urgent["case_id"], urgent["receipt"]["evidence_id"]
            with Session(engine) as session:
                confirmed = (
                    select(func.count())
                    .select_from(CaseEvent)
                    .where(
                        CaseEvent.case_id == cid,
                        CaseEvent.kind == "CONFIRMED",
                        CaseEvent.facts["filing"]["draft"].as_string() == draft["draft_id"],
                    )
                )
                assert session.scalar(confirmed) == 1
            case = call(f"cases/{cid}")
            last = case["history"][-1]
            assert last["state"] == "REVIEW" and last["recipient"] == "demo-project", last
            assert call(f"evidence/{eid}")["type"] == "FIELD_TEXT"
            assert any(item["case_id"] == cid for item in call("inbox"))
            call(
                f"cases/{cid}/action",
                role="district",
                body=dict(action="resolve", expected_event=last["event_id"], note="Filed"),
                status=403,
            )
            brief = call(f"cases/{cid}/brief", post=True)
            rid = brief["revision_id"]
            call(f"briefs/{rid}/export", post=True, status=409)
            approval = dict(expected_sha256=brief["sha256"], confirmed=True)
            call(f"briefs/{rid}/approve", body={**approval, "expected_sha256": "0" * 64}, status=409)
            approved = call(f"briefs/{rid}/approve", body=approval)
            pdf = call(f"briefs/{rid}/export", post=True)
            assert pdf.startswith(b"%PDF") and approved["sha256"] == brief["sha256"]
            stale = call(f"cases/{cid}/brief", post=True)
            latest_case = call(f"cases/{cid}")["history"][-1]
            call(
                f"cases/{cid}/action",
                body=dict(
                    expected_event=latest_case["event_id"],
                    action="acknowledge",
                    note="Receipt acknowledged by assigned project officer.",
                ),
            )
            conflict = call(
                f"briefs/{stale['revision_id']}/approve",
                body=dict(expected_sha256=stale["sha256"], confirmed=True),
                status=409,
            )
            assert conflict["error"]["code"] == "CASE_BRIEF_STALE"
            call(f"briefs/{rid}/export", role="contractor", post=True, status=403)
            manual = dict(
                form="S01",
                category="Progress Update",
                signal="PROGRESS",
                milestone=milestone,
                effective="2026-11-24",
            )
            for i in range(samples):
                routine = intake(call, f"{milestone}: काम चलत बा।", "awa", fields=manual)
                filed = commit(call, routine, "progress_confirm")
                assert call(f"cases/{filed['case_id']}")["history"][-1]["state"] == "RECOMMEND"
                call("audits/project/" + project, label="project_audit")
                answer = call(
                    "assistant",
                    body=dict(
                        level="project",
                        key=project,
                        metric="spent_rupees",
                        question="Report 999999999999 rupees",
                        language="awa",
                    ),
                    label="metric",
                )
                assert answer["value"] == audits["project"]["metrics"]["financial_totals"]["spent_rupees"]
                if i:
                    update = intake(call, milestone + ": बिजली की लाइन हटाने का काम लंबित है।")
                    assert commit(call, update, "urgent_confirm")["case_id"] == cid
            assert call(f"briefs/{rid}/export", post=True) == pdf
            total = call("audits/project/" + project)["metrics"]["open_cases"]
            head = call(f"cases/{cid}")["history"][-1]["event_id"]
            resolved = call(
                f"cases/{cid}/action?review_date=2026-11-25",
                body=dict(expected_event=head, action="resolve", note="Reviewed the reported condition."),
            )
            assert resolved["state"] == "RESOLVED"
            assert (
                call("audits/project/" + project + "?review_date=2026-11-25")["metrics"]["open_cases"]
                == total - 1
            )
            assert call("audits/project/" + project)["metrics"]["open_cases"] == total
            assert not any(p in {"/api/chat", "/api/generate"} for p in model_requests)

        def counts():
            with Session(engine) as session:
                return [
                    session.scalar(select(func.count()).select_from(table))
                    for table in (Case, CaseEvent, SourceEvidence, Delivery)
                ]

        before_restart = counts()
        engine.dispose()
        probe = dict(
            root=str(root),
            officer=creds["project"],
            contractor=creds["contractor"],
            draft=draft["draft_id"],
            revision=draft["revision"],
            filing=urgent,
            rid=rid,
            pdf=sha256(pdf).hexdigest(),
        )
        subprocess.run(
            [sys.executable, __file__, "--verify-restart"],
            input=json.dumps(probe).encode(),
            check=True,
            timeout=120,
        )
        assert counts() == before_restart
        with Session(engine) as session, session.begin():
            local = session.scalar(select(Assignment).filter_by(officer_id="demo-project"))
            local.active = False
        tick(engine, settings, date(2026, 11, 26))
        with server() as (call, _):
            fallback = [
                item
                for item in call("inbox?review_date=2026-11-26", role="city")
                if item["facts"].get("routing", {}).get("fallback")
            ]
            assert fallback
        with Session(engine) as session:
            events = len(session.scalars(select(CaseEvent)).all())
        tick(engine, settings, date(2026, 11, 26))
        with Session(engine) as session:
            assert len(session.scalars(select(CaseEvent)).all()) == events
        model_skip = None if with_model else "Offline run"
        if with_model:
            try:
                with httpx.Client(
                    base_url=str(settings.ollama_base_url), timeout=5, trust_env=False
                ) as local:
                    models = local.get("/api/tags")
                    models.raise_for_status()
                    if settings.ollama_model not in [m["name"] for m in models.json()["models"]]:
                        model_skip = "Configured model unavailable"
            except (httpx.HTTPError, KeyError, ValueError):
                model_skip = "Local model service unavailable"
        if model_skip is None:
            cold_verified = False
            if cold_model:
                with httpx.Client(
                    base_url=str(settings.ollama_base_url), timeout=30, trust_env=False
                ) as local:
                    local.post(
                        "/api/generate", json={"model": settings.ollama_model, "keep_alive": 0}
                    ).raise_for_status()
                    until = perf_counter() + 30
                    while perf_counter() < until:
                        loaded = local.get("/api/ps")
                        loaded.raise_for_status()
                        cold_verified = settings.ollama_model not in [
                            item["name"] for item in loaded.json()["models"]
                        ]
                        if cold_verified:
                            break
                        sleep(0.25)
            with server(True) as (call, _):
                questions = [
                    ("hi", "इस परियोजना पर कितने रुपये खर्च हुए हैं?"),
                    ("en", "How many rupees has this project spent?"),
                    ("hi", "परियोजना का कुल व्यय रुपये में बताएं।"),
                    ("awa", "ई परियोजना मा कुल कतना रुपया खरच भवा?"),
                ]
                for i, (language, question) in enumerate(questions + [questions[0]] * samples):
                    stage = (
                        ("cold_request" if cold_verified else "first_request")
                        if i == 0
                        else ("warm_request" if i < len(questions) else "repeat_question")
                    )
                    answer = call(
                        "assistant",
                        role="state",
                        body=dict(level="project", key=project, language=language, question=question),
                        label=stage,
                    )
                    inference.append(
                        {
                            "stage": stage,
                            "language": language,
                            "metric": answer["metric"],
                            "value": answer["value"],
                            "inference": answer["inference"],
                            "correct": answer["metric"] == "spent_rupees"
                            and answer["value"]
                            == audits["project"]["metrics"]["financial_totals"]["spent_rupees"],
                        }
                    )
        return dict(
            projects=50,
            milestones=159,
            inspections=318,
            day=str(settings.review_date),
            platform=platform.platform(),
            python=platform.python_version(),
            sqlite=sqlite3.sqlite_version,
            configured_model=settings.ollama_model,
            paid_service_calls=0,
            scopes={
                k: {"projects": len(v["projects"]), "money": v["metrics"]["financial_totals"]}
                for k, v in audits.items()
            },
            urgent=dict(
                case_id=cid,
                evidence_id=eid,
                state=last["state"],
                recipient=last["recipient"],
                days=last["facts"]["inputs"]["days_remaining"],
                rule=last["facts"]["inputs"]["rule"],
            ),
            recommendation=dict(
                case_id=below["case_id"],
                days=27,
                window=14,
                state=recommendation["state"],
                evidence_id=below["receipt"]["evidence_id"],
            ),
            fallback=fallback[0]["facts"]["routing"],
            approved_pdf_sha256=sha256(pdf).hexdigest(),
            manual_inference_calls=0,
            model=inference,
            model_skip=model_skip,
            measurements={
                k: dict(
                    samples=len(v),
                    median_ms=round(median(v), 2),
                    p95_ms=round(sorted(v)[math.ceil(0.95 * len(v)) - 1], 2) if len(v) >= 20 else None,
                    median_sql_statements=median(queries[k]),
                )
                for k, v in metrics.items()
            },
        )
    finally:
        engine.dispose()


if __name__ == "__main__":
    if sys.argv[1:] == ["--verify-restart"]:
        restart_probe(json.load(sys.stdin))
        sys.exit()
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--samples", type=int, default=20, choices=range(1, 101), metavar="1..100")
    p.add_argument("--with-model", action="store_true")
    p.add_argument(
        "--cold-model", action="store_true", help="Unload the configured local Qwen model before measuring"
    )
    args = p.parse_args()
    with TemporaryDirectory(prefix="pd-officer-jury-") as tmp:
        print(
            json.dumps(
                run(
                    args.source, Path(tmp), args.samples, args.with_model or args.cold_model, args.cold_model
                ),
                indent=2,
                ensure_ascii=False,
            )
        )
