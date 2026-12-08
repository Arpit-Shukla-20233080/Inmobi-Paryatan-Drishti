"""Requirements 3, 4 and 7 on private copies of an imported V2 synthetic runtime."""

import argparse
import csv
import json
import sqlite3
from collections import Counter
from contextlib import closing, contextmanager
from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory

import httpx
import pymupdf
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from verify_officer_workflow import prepare_workspace
from app.main import create_app
from app.models.operations import Assignment, Officer
from app.services.case_policy import tick

ROOT = Path(__file__).resolve().parents[1]
PID = "SYN-P0001"
MID = PID + "-M03"
DAY = "2026-11-24"
UNMAPPED = "SYN-P0050"


@contextmanager
def workspace(source, live=False):
    with TemporaryDirectory(prefix="pd-acceptance-") as tmp:
        settings, engine, tokens = prepare_workspace(source, Path(tmp))
        calls = []

        def unavailable(request):
            calls.append(request.url.path)
            raise httpx.ConnectError("Disconnected model in manual acceptance", request=request)

        try:
            app = create_app(settings, ollama_transport=None if live else httpx.MockTransport(unavailable))
            with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 50002)) as client:

                def api(path, actor="state", body=None, *, status=200, post=False, day=DAY):
                    url = httpx.URL("/api/v1/officer/" + path).copy_merge_params({"review_date": day})
                    response = client.request(
                        "POST" if body is not None or post else "GET",
                        url,
                        json=body,
                        headers={"Authorization": "Bearer " + tokens[actor]},
                    )
                    assert response.status_code == status, (
                        path,
                        actor,
                        response.status_code,
                        response.text[:500],
                    )
                    return (
                        response.content
                        if response.headers.get("content-type") == "application/pdf"
                        else response.json()
                    )

                yield api, engine, settings, tokens
            assert not any(path in {"/api/chat", "/api/generate"} for path in calls), calls
        finally:
            engine.dispose()


def percent(n, d):
    return str((Decimal(n) * 100 / d).quantize(Decimal(".01"), rounding=ROUND_HALF_UP)) if d else None


class Sources:
    """Evaluator reads physical pages and raw allocation rows independently of the API and RiskService."""

    def __init__(self, dataset):
        register = dataset / "milestone_register.csv"
        assert (
            sha256(register.read_bytes()).hexdigest()
            == "e919dccb8c03c8ccc50d6d5eda9353d48913469760f1d20b37e799caa8bc2e6c"
        )
        with register.open(encoding="utf-8-sig", newline="") as f:
            self.rows = list(csv.DictReader(f))
        self.geo = {r["project_id"]: r["district"] for r in self.rows}
        with (ROOT / "backend/app/fixtures/synthetic_v2_project_cities.csv").open(newline="") as f:
            membership = list(csv.DictReader(f))
        assert len(membership) == 50 and {r["project_id"]: r["district"] for r in membership} == self.geo
        self.cities = {r["project_id"]: r["city"] or None for r in membership}
        assert [p for p, city in self.cities.items() if city is None] == [UNMAPPED]
        self.pages = {}
        digest = sha256()
        for path in sorted((dataset / "inspection_pdfs").glob("*.pdf")):
            digest.update(f"{sha256(path.read_bytes()).hexdigest()}  {path.name}\n".encode())
            with pymupdf.open(path) as doc:
                assert len(doc) == 1
                page = dict(line.split(": ", 1) for line in doc[0].get_text().splitlines() if ": " in line)
            self.pages[path.name] = page
        assert digest.hexdigest() == "6ffad302fce0a786ecbedbe5eabba09a3658738541e689b245decee00c08acb7"

    def expected(self, members, day, case_counts):
        rows = [r for r in self.rows if r["project_id"] in members]
        eligible = [r for r in rows if r["register_date"] <= day]
        pages = {
            name: p
            for name, p in self.pages.items()
            if p["Project ID"] in members and p["Inspection date"] <= day
        }
        complete = {
            p for p in members if all(r["register_date"] <= day for r in rows if r["project_id"] == p)
        }

        def money(column):
            return (
                sum(int(Decimal(r[column]) * 100000) for r in eligible if r["project_id"] in complete)
                if complete
                else None
            )

        approved, spent = money("approved_lakh"), money("spent_lakh")
        upcoming = set()
        for row in eligible:
            milestone = row["milestone_id"]
            within = (date.fromisoformat(row["handover_date"]) - date.fromisoformat(day)).days
            handover = (
                row["milestone_name"].lower().endswith("handover")
                or row["milestone_name"] == "Delivery and acceptance"
            )
            if not (
                0 <= within <= 14
                and handover
                and row["handover_status"] != "Completed"
                and row["evidence_verified"] == "1"
            ):
                continue
            transitions = {}
            for p in sorted(pages.values(), key=lambda p: p["Inspection date"]):
                if (
                    p["Milestone ID"] == milestone
                    and p["Evidence verified"] == "Yes"
                    and p["Blocker Status"] in {"OPEN", "RESOLVED"}
                ):
                    transitions[p["Blocker ID"]] = p["Blocker Status"]
            if "OPEN" in transitions.values():
                upcoming.add(milestone)
        return (
            dict(
                projects=len(members),
                complete=len(complete),
                approved=approved,
                spent=spent,
                utilization=percent(spent, approved),
                inspections=len(pages),
                upcoming=len(upcoming),
                denominator=len(eligible),
                rate=percent(len(upcoming), len(eligible)),
                cases=sum(case_counts[p] for p in members),
            ),
            pages,
            upcoming,
        )


def audit_metrics(a):
    metrics = a["metrics"]
    money, rate = metrics["financial_totals"], metrics["upcoming_rate"]
    assert money["total_projects"] == len(a["projects"])
    assert rate["numerator"] == metrics["upcoming_milestones"]
    assert rate["denominator"] == metrics["evaluated_milestones"]
    assert sum(metrics["open_cases_by_state"].values()) == metrics["open_cases"] == len(a["open_event_ids"])
    return dict(
        projects=len(a["projects"]),
        complete=money["valid_projects"],
        approved=money["approved_rupees"],
        spent=money["spent_rupees"],
        utilization=money["utilization_pct"],
        inspections=metrics["inspections"],
        upcoming=rate["numerator"],
        denominator=rate["denominator"],
        rate=rate["percent"],
        cases=metrics["open_cases"],
    )


def ledger(engine, day):
    # Independent event ledger fold for the audit oracle, without the production latest-event query.
    with closing(sqlite3.connect(engine.url.database)) as db:
        rows = db.execute(
            """SELECT p.external_id, c.id, e.state FROM case_events e
            JOIN operational_cases c ON c.id=e.case_id JOIN projects p ON p.id=c.project_id
            WHERE e.effective<=? AND c.condition NOT LIKE 'draft/%' ORDER BY e.effective,e.id""",
            (day,),
        )
        last = {(p, c): state for p, c, state in rows}
    return Counter(p for (p, _), state in last.items() if state != "RESOLVED")


def audits(source, raw):
    groups = {("project", p): {p} for p in raw.geo}
    for p, district in raw.geo.items():
        if raw.cities[p]:
            groups.setdefault(("city", raw.cities[p]), set()).add(p)
        groups.setdefault(("district", district), set()).add(p)
    groups["state", "UP"] = set(raw.geo)
    checks = []
    with workspace(source) as (api, engine, settings, _):
        tick(engine, settings, date.fromisoformat(DAY))
        for day in ("2026-11-19", DAY):
            counts = ledger(engine, day)
            actual = {}
            evidence_by_id = {}

            def read_evidence(eid):
                if eid not in evidence_by_id:
                    evidence_by_id[eid] = api(f"evidence/{eid}", day=day)
                return evidence_by_id[eid]

            for (level, key), members in groups.items():
                a = api(f"audits/{level}/{key}?detail=true", day=day)
                assert a["review_date"] == day
                assert {g["project"]: (g["district"], g["city"]) for g in a["projects"]} == {
                    p: (raw.geo[p], raw.cities[p]) for p in members
                }
                assert all(
                    g["city_mapping"] == ("synthetic-v2-city/2" if g["city"] else None)
                    for g in a["projects"]
                )
                expected, pages, upcoming = raw.expected(members, day, counts)
                result = actual[level, key] = audit_metrics(a)
                assert result == expected, (level, key, day, expected, result)
                assert {
                    m["milestone_id"] for m in a["milestones"] if m["upcoming_handover_flag"]
                } == upcoming
                assert {f["project_id"] for f in a["finances"]} == members
                assert {m["milestone_id"] for m in a["milestones"]} == {
                    r["milestone_id"] for r in raw.rows if r["project_id"] in members
                }
                assert len(a["inspection_pages"]) == len(pages)
                names = set()
                for ref in a["inspection_pages"]:
                    evidence = read_evidence(ref["evidence_id"])
                    original = pages[evidence["filename"]]
                    names.add(evidence["filename"])
                    assert ref["page"] == evidence["ordinal"] == 1
                    assert ref["date"] == evidence["date"] == original["Inspection date"]
                    assert original["Milestone ID"] in evidence["text"]
                assert names == set(pages)
                for f in a["finances"]:
                    for ref in f["citations"]:
                        ev = read_evidence(ref["evidence_id"])
                        assert (
                            ev["row"] == raw.rows[ev["ordinal"] - 1]
                            and ev["row"]["project_id"] == f["project_id"]
                        )
                checks.append(dict(day=day, level=level, key=key, expected=expected, actual=result))
            for scope, members in groups.items():
                level, key = scope
                if level == "project":
                    continue
                if level == "state":
                    children = {("district", raw.geo[p]) for p in members}
                elif level == "district":
                    children = {
                        ("city", raw.cities[p]) if raw.cities[p] else ("project", p) for p in members
                    }
                else:
                    children = {("project", p) for p in members}
                for field in (
                    "projects",
                    "complete",
                    "approved",
                    "spent",
                    "upcoming",
                    "denominator",
                    "inspections",
                    "cases",
                ):
                    values = [actual[c][field] for c in children if actual[c][field] is not None]
                    assert (sum(values) if values else None) == actual[scope][field], (scope, field)
        # Same district, different city, and another district: reject both summary and detail requests.
        local = api("audits/city/DEMO-CITY-1?detail=true", "city")
        assert {g["project"] for g in local["projects"]} == {PID, "SYN-P0021"}
        for ref in (local["finances"][0]["citations"][0], local["inspection_pages"][0]):
            api("evidence/" + str(ref["evidence_id"]), "city")
        foreign = "SYN-P0041"
        for path, actor in [
            ("audits/state/UP", "district"),
            ("audits/district/Ayodhya", "city"),
            ("audits/city/DEMO-AYODHYA-B", "city"),
            ("audits/project/" + foreign, "city"),
            ("audits/project/SYN-P0002", "district"),
        ]:
            for suffix in ("", "?detail=true"):
                api(path + suffix, actor, status=403)
        foreign_audit = api("audits/project/" + foreign + "?detail=true")
        for ref in (foreign_audit["finances"][0]["citations"][0], foreign_audit["inspection_pages"][0]):
            api("evidence/" + str(ref["evidence_id"]), "city", status=403)
        future = foreign_audit["finances"][0]["citations"][0]["evidence_id"]
        api(f"evidence/{future}", day="2026-11-19", status=404)
        cid = foreign_audit["case_ids"][0]
        api(f"cases/{cid}", "city", status=403)
        brief = api(f"cases/{cid}/brief", post=True)
        rid = brief["revision_id"]
        api(f"briefs/{rid}/approve", body=dict(confirmed=True, expected_sha256=brief["sha256"]))
        assert api(f"briefs/{rid}/export", post=True).startswith(b"%PDF")
        api(f"briefs/{rid}/export", "city", post=True, status=403)
    return checks


def enroll(session, tokens, officer, level, key, category):
    token = token_urlsafe(32)
    tokens[officer] = token
    session.add(Officer(id=officer, token_digest=sha256(token.encode()).hexdigest()))
    session.flush()
    session.add(Assignment(officer_id=officer, level=level, jurisdiction=key, category=category))


ROUTING = {
    "routine-tie": ("project", "RECOMMEND"),
    "inactive-project": ("city", "REVIEW"),
    "district-category": ("district", "REVIEW"),
    "state-fallback": ("state", "REVIEW"),
    "vacant": (None, "REVIEW"),
    "ack-expiry": ("project", "REVIEW"),
    "higher-vacancy": ("project", "REVIEW"),
    "retain-district": ("district", "REVIEW"),
    "acknowledged": ("project", "REVIEW"),
}


def routing_fixture(session, tokens, scenario):
    grants = {a.officer_id.removeprefix("demo-"): a for a in session.scalars(select(Assignment))}
    # State can still inspect history with a category-restricted grant in vacancy scenarios.
    if scenario in {"vacant", "higher-vacancy", "retain-district"}:
        grants["state"].category = "Heritage NOC"
    if scenario in {"inactive-project", "vacant", "retain-district"}:
        grants["project"].active = False
    if scenario in {"vacant", "state-fallback", "higher-vacancy", "retain-district"}:
        grants["city"].active = False
    if scenario in {"vacant", "state-fallback", "higher-vacancy"}:
        grants["district"].category = "Structural QA"
    if scenario == "state-fallback":
        session.get(Officer, "demo-project").active = False
    if scenario == "district-category":
        grants["project"].category = grants["city"].category = "Progress Update"
        grants["district"].category = "Utility Shifting"
        enroll(session, tokens, "zz-district", "district", "Ayodhya", "Utility Shifting")
    if scenario == "routine-tie":
        enroll(session, tokens, "zz-project", "project", PID, "Progress Update")
        session.add(
            Assignment(
                officer_id="demo-project", level="project", jurisdiction=PID, category="Progress Update"
            )
        )
    enroll(session, tokens, "aa-foreign", "district", "Varanasi", "*")
    return {role: a.id for role, a in grants.items()}


def routing(source):
    records = []
    for scenario, (first, state) in ROUTING.items():
        with workspace(source) as (api, engine, settings, tokens):
            with Session(engine) as session, session.begin():
                ids = routing_fixture(session, tokens, scenario)
            phrase = "Work is progressing." if state == "RECOMMEND" else "Utility shifting blocks handover."
            body = dict(project=PID, language="en", text=f"{MID}: {phrase}", submission_key=scenario)
            draft = api("drafts", "contractor", body, status=201)
            confirm = dict(revision=1, confirmed=True)
            path = "drafts/" + draft["draft_id"] + "/confirm"
            filed = api(path, "contractor", confirm)
            cid = filed["case_id"]
            seen = []

            def inspect(day, owner, work_state):
                case = api(f"cases/{cid}", day=day)
                assert case["category"] == (
                    "Progress Update" if state == "RECOMMEND" else "Utility Shifting"
                )
                event = case["history"][-1]
                chosen = "demo-" + owner if owner else None
                route = event["facts"]["routing"]
                assert (event["recipient"], event["state"], event["facts"]["policy"]) == (
                    chosen,
                    work_state,
                    "officer-review/1",
                ), (scenario, event)
                assert route["level"] == owner and route.get("assignment_id") == ids.get(owner)
                expected_reason = "lowest eligible active assignment" if owner else "vacancy"
                if day == "2026-11-26" and scenario in {"higher-vacancy", "retain-district"}:
                    expected_reason = "higher office vacant, incumbent retained"
                assert route["reason"] == expected_reason
                assert route["fallback"] == (owner != "project")
                for role in tokens:
                    if role == "contractor":
                        api("inbox", role, day=day, status=403)
                    elif role == "project" and scenario == "state-fallback":
                        api("inbox", role, day=day, status=401)
                    else:
                        items = [item for item in api("inbox", role, day=day) if item["case_id"] == cid]
                        assert len(items) == int(role == owner), (scenario, day, role, items)
                        if items:
                            assert items[0]["event_id"] == event["event_id"]
                seen.append(
                    dict(
                        day=day,
                        event_id=event["event_id"],
                        recipient=chosen,
                        state=work_state,
                        routing=route,
                        policy=event["facts"]["policy"],
                        ack_due=event["facts"]["ack_due"],
                    )
                )
                return event

            initial = inspect(DAY, first, state)
            expected_due = "2026-11-26" if state == "REVIEW" else None
            assert initial["facts"]["ack_due"] == expected_due
            assert api("drafts", "contractor", body, status=201) == filed
            assert api(path, "contractor", confirm) == filed
            tick(engine, settings, date.fromisoformat(DAY))
            assert inspect(DAY, first, state)["event_id"] == initial["event_id"]
            if scenario in {"ack-expiry", "higher-vacancy", "retain-district", "acknowledged"}:
                if scenario == "acknowledged":
                    api(
                        f"cases/{cid}/action",
                        first,
                        dict(
                            action="acknowledge",
                            expected_event=initial["event_id"],
                            note="Work received for verification.",
                        ),
                        day="2026-11-25",
                    )
                    state = "ACKNOWLEDGED"
                tick(engine, settings, date(2026, 11, 25))
                inspect("2026-11-25", first, state)
                if scenario == "retain-district":
                    with Session(engine) as session, session.begin():
                        session.get(Assignment, ids["project"]).active = True
                final = "city" if scenario == "ack-expiry" else first
                for _ in range(2):
                    tick(engine, settings, date(2026, 11, 26))
                    event = inspect("2026-11-26", final, state)
                    if scenario in {"higher-vacancy", "retain-district"}:
                        assert event["facts"]["routing"]["escalation_vacancy"]
                assert seen[-2] == seen[-1]
            records.append(dict(scenario=scenario, case_id=cid, checks=seen))
    return records


LANGUAGES = [
    (
        "en",
        "Utility shifting blocks handover. The estimated cost is ₹12,500.",
        "How many rupees has this project spent?",
    ),
    ("hi", "बिजली की लाइन हटाने का काम लंबित है। अनुमानित खर्च ₹12,500 है।", "इस परियोजना पर कितने रुपये खर्च हुए हैं?"),
    ("awa", "बिजली के तार हटे नाहीं, काम रुका बा। अंदाजन ₹12,500 लागी।", "ई परियोजना मा कुल कतना रुपया खरच भवा?"),
    (
        "awa",
        "bijli ke taar abhi naahin hate, kaam ruka ba. Andajan ₹12,500 lagi.",
        "ई परियोजना मा कुल कतना रुपया खरच भवा?",
    ),
]
PROMPTS = {
    "en": ("Review the fields and confirm.", "Confirmed.", "Officer review required.", "Verified value"),
    "hi": ("विवरण जाँचें और पुष्टि करें।", "पुष्टि हुई।", "अधिकारी की समीक्षा आवश्यक है।", "सत्यापित मान"),
    "awa": ("ब्यौरा जाँचि के पक्का करा।", "रपट पक्की भई।", "अफसर रपट जाँचैं।", "जाँचा मान"),
}


def languages(source, live):
    records = []
    for lang, words, question in LANGUAGES:
        roman = words.startswith("bijli")
        with workspace(source, live) as (api, engine, _, _):
            with Session(engine) as session, session.begin():
                session.get(Officer, "demo-project").language = lang
            audit = api("audits/project/" + PID + "?detail=true", "project")
            target = next(m for m in audit["milestones"] if m["milestone_id"] == MID)
            ref = next(r["evidence_id"] for r in target["citations"] if r["role"] == "REGISTER_STATUS")
            original = api(f"evidence/{ref}", "project")
            assert (original["type"], original["ordinal"], original["row"]["milestone_id"]) == (
                "CSV_ROW",
                3,
                MID,
            )
            raw = f"{MID}, {DAY}: {words}"
            body = dict(text=raw, project=PID, language=lang)
            fields = dict(
                form="S11",
                category="Utility Shifting",
                signal="OPEN_BLOCKER",
                milestone=MID,
                effective=DAY,
                reported_amount_rupees=12500,
                evidence_ids=[],
            )
            if not live and not roman:
                body["fields"] = fields
            draft = api("drafts", "contractor", body, status=201)
            path = "drafts/" + draft["draft_id"]
            assert api(path, "contractor") == draft
            assert (draft["project"], draft["language"], draft["source_language"], draft["original"]) == (
                PID,
                lang,
                lang,
                raw,
            )
            proposed = dict(fields)
            if roman:
                proposed.update(milestone=None, signal=None)
                assert set(draft["missing"]) == {"milestone", "signal"}
                api(path + "/confirm", "contractor", dict(revision=1, confirmed=True), status=422)
            else:
                assert draft["missing"] == [] and draft["message"] == PROMPTS[lang][0]
            assert draft["fields"] == draft["original_proposal"] == proposed, (raw, draft)
            fields.update(reported_amount_rupees=12000, evidence_ids=[ref])
            corrected = api(path + "/correct", "contractor", dict(revision=1, language=lang, fields=fields))
            assert (
                corrected["revision"] == 2 and corrected["missing"] == [] and corrected["fields"] == fields
            )
            assert corrected["original_proposal"] == proposed and corrected["message"] == PROMPTS[lang][0]
            filed = api(path + "/confirm", "contractor", dict(revision=2, confirmed=True))
            assert filed == api(path + "/confirm", "contractor", dict(revision=2, confirmed=True))
            status = api(path, "contractor")
            assert (
                status["original"] == raw
                and status["fields"] == fields
                and status["source_language"] == status["language"] == lang
            )
            assert filed["receipt"]["status"] == "INGESTED" and filed["message"] == PROMPTS[lang][1]
            assert status["receipt"] == filed["receipt"] and status["status"] == {
                "state": "REVIEW",
                "effective": DAY,
                "message": PROMPTS[lang][2],
            }
            cid, eid = filed["case_id"], filed["receipt"]["evidence_id"]
            evidence = api(f"evidence/{eid}", "project")
            assert raw in evidence["text"] and (evidence["date"], evidence["type"]) == (DAY, "FIELD_TEXT")
            assert evidence["text"].endswith("Confirmed reported amount (INR): 12000")
            case = api(f"cases/{cid}", "project")
            event = case["history"][-1]
            assert (case["category"], event["state"], event["recipient"]) == (
                "Utility Shifting",
                "REVIEW",
                "demo-project",
            )
            facts = event["facts"]
            assert facts["policy"] == "officer-review/1" and facts["inputs"]["days_remaining"] == 4
            assert facts["severity"] == "HIGH" and facts["inputs"]["rule"] == "radar-1/w14"
            assert facts["filing"]["reported_amount_rupees"] == 12000 and facts["filing"][
                "reviewed_evidence"
            ] == [ref]
            assert (facts["filing"]["evidence_id"], facts["filing"]["language"]) == (eid, lang)
            items = [i for i in api("inbox", "project") if i["case_id"] == cid]
            assert len(items) == 1 and items[0]["message"] == PROMPTS[lang][2]
            query = dict(key=PID, level="project", language=lang, question=question)
            if not live:
                query["metric"] = "spent_rupees"
            answer = api("assistant", "project", query)
            assert answer["value"] == 2400678 and answer["metric"] == "spent_rupees", answer["inference"]
            assert answer["facts"]["review_date"] == DAY and answer["message"].startswith(PROMPTS[lang][3])
            if live:
                assert (
                    answer["inference"]["attempt_count"] >= 1
                    and answer["inference"]["status"] == "SUCCEEDED"
                )
            else:
                assert answer["inference"] is None
            records.append(
                dict(
                    language=lang,
                    roman=roman,
                    mode="live metric interpretation" if live else "model disconnected",
                    intake="manual form" if "fields" in body else "natural proposal",
                    request=raw,
                    proposal=proposed,
                    missing=draft["missing"],
                    prompt=draft["message"],
                    corrected=corrected["fields"],
                    reviewed=corrected["reviewed_statement"],
                    confirmation=filed["message"],
                    receipt=filed["receipt"],
                    status=status["status"],
                    notification=items[0]["message"],
                    case_id=cid,
                    recipient=event["recipient"],
                    rule=facts["inputs"]["rule"],
                    policy=facts["policy"],
                    question=question,
                    answer=answer["message"],
                    inference=answer["inference"],
                )
            )
    with workspace(source) as (api, *_):
        raw = f"{MID}: बिजली की लाइन की बाधा दूर हुई या अभी भी काम रुका है?"
        ambiguous = api("drafts", "contractor", dict(text=raw, project=PID, language="hi"), status=201)
        assert ambiguous["missing"] == ["signal"] and ambiguous["message"] == "अधूरे विवरण भरें।"
        assert ambiguous["clarifications"] == {"signal": "काम चल रहा है, रुका है या बाधा दूर हो गई है?"}
        api(
            "drafts/" + ambiguous["draft_id"] + "/confirm",
            "contractor",
            dict(revision=1, confirmed=True),
            status=422,
        )
        assert not api("inbox", "project")
        records.append(
            dict(
                request=raw,
                language="hi",
                missing=ambiguous["missing"],
                prompt=ambiguous["message"],
                clarifications=ambiguous["clarifications"],
                confirm_http=422,
            )
        )
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--dataset", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--checks", choices=["all", "audits", "routing", "languages"], default="all")
    parser.add_argument("--with-model", action="store_true")
    args = parser.parse_args()
    raw = Sources(args.dataset)
    result = dict(register="synthetic V2", schema="0009", assigned=49, unmapped=UNMAPPED)
    with closing(
        sqlite3.connect((args.source / "demo.sqlite").resolve().as_uri() + "?mode=ro", uri=True)
    ) as db:
        assert db.execute("select version_num from alembic_version").fetchall() == [("0009",)]
        assert db.execute("select count(*) from operational_cases").fetchone() == (0,)
    if args.checks in {"all", "audits"}:
        result["audits"] = audits(args.source, raw)
    if args.checks in {"all", "routing"}:
        result["routing"] = routing(args.source)
    if args.checks in {"all", "languages"}:
        result["manual"] = languages(args.source, False)
        if args.with_model:
            result["live"] = languages(args.source, True)
    with args.output.open("x", encoding="utf-8") as out:
        json.dump(result, out, ensure_ascii=False, indent=2)
    print(f"Passed {args.checks}. Evidence written to {args.output}")


if __name__ == "__main__":
    main()
