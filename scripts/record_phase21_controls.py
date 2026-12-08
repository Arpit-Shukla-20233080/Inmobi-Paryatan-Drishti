"""Collect read-only evidence for the Phase 21 security review."""
from collections import Counter
from contextlib import closing
from hashlib import file_digest
import json
from pathlib import Path
import sqlite3
from xml.etree import ElementTree

from check_business_api import ROOT, Settings, create_app, snapshot
from app.api.processing import excluded_hashes
from app.db.session import create_sqlite_engine
from app.services.risk_service import RiskService


POST = {"upload_register":"document ingestion","upload_inspections":"document ingestion",
        "retry_job":"processing retry","assistant_warmup":"dependency initialization",
        "assistant_ask":"read-only assistant","create":"draft generation","revise":"revision mutation",
        "refresh":"draft refresh","approve":"officer approval","generate":"approved PDF generation"}


def main():
    settings = Settings()
    folder = settings.storage_directories[0]/"benchmarks"
    db_digest,stored,vectors = snapshot(settings)
    routes = []
    for path,methods in create_app(settings).openapi()["paths"].items():
        for method,spec in methods.items():
            name = spec["operationId"].split("_api_v1_")[0]
            kind = POST[name] if method=="post" else "read"
            routes.append({"method":method.upper(),"path":path,"function":name,"kind":kind})
    blocked = excluded_hashes()
    scans = {}
    for base in ("data/runtime_inputs","data/synthetic","frontend/public","frontend/dist"):
        files = [p for p in (ROOT/base).rglob("*") if p.is_file()]
        matches = []
        for file in files:
            with file.open("rb") as stream:
                if file_digest(stream,"sha256").hexdigest() in blocked:
                    matches.append(file.relative_to(ROOT).as_posix())
        assert not matches
        scans[base] = {"files":len(files),"excluded_digest_matches":len(matches)}

    with closing(sqlite3.connect(Path(settings.sqlite_url.database).as_uri()+"?mode=ro",uri=True)) as conn:
        counts = {table:conn.execute(f'SELECT count(*) FROM "{table}"').fetchone()[0] for table in (
            "projects","milestones","source_evidence","source_documents","blockers","risk_alerts",
            "monitoring_evaluations","reports","processing_jobs")}
        archived = [json.loads(row[0])["decision"] for row in conn.execute(
            "SELECT result FROM monitoring_evaluations WHERE scope LIKE 'milestone/%'")]
        counts.update(decisions=dict(Counter(row["decision_status"] for row in archived)),
            open_blockers=len({i for row in archived for i in row["effective_open_blocker_ids"]}),
            resolved_blockers=len({i for row in archived for i in row["resolved_blocker_ids"]}),
            hidden_green=sum(row["hidden_green_contradiction"] for row in archived),
            accepted_observations=conn.execute("SELECT count(DISTINCT observation_id) FROM blocker_reconciliations").fetchone()[0],
            evidence_types=dict(conn.execute("SELECT evidence_type,count(*) FROM source_evidence GROUP BY evidence_type")),
            schema_revision=conn.execute("SELECT version_num FROM alembic_version").fetchone()[0])
    reader = create_sqlite_engine(settings.sqlite_url,read_only=True)
    try:
        counts["review_candidates"] = RiskService(reader,settings).evaluate()["summary"]["review_candidates"]
    finally:
        reader.dispose()
    assert counts["reports"]==counts["processing_jobs"]==0
    assert counts["review_candidates"]==6
    assert counts["decisions"]=={"CONFIRMED_RISK":2,"NO_CONFIRMED_RISK":14,"INSUFFICIENT_EVIDENCE":5}

    suite = ElementTree.parse(folder/"phase21-backend.xml").getroot().find("testsuite")
    cases = suite.findall("testcase")
    test_groups = Counter(case.attrib["classname"].split(".")[-1] for case in cases)
    node_counts = Counter(case.attrib["name"].split("[")[0] for case in cases)
    failures = int(suite.get("failures"))+int(suite.get("errors"))
    checks = [
        ("21-01","MEDIUM","Local HTTP authority and mutation origin","test_post_origin_policy_precedes_dispatch","OS account remains trusted"),
        ("21-02","MEDIUM","Extracted PDF text budget","test_document_text_budget_spans_multiple_pages","Native decoding of one page precedes the text check"),
        ("21-03","LOW","Inference and review-window configuration ceilings","test_configuration_cannot_raise_inference_ceiling","Remote inference cancellation timing unmeasured"),
        ("21-04","LOW","Local browser delivery policy","test_host_headers_and_browser_response_policy","Static hosting must send equivalent headers"),
        ("21-05","MEDIUM","Default interactive API documentation used remote scripts","test_default_api_documentation_uses_the_local_schema","Explicit development opt-in uses third-party assets"),
        ("21-06","LOW","Worker staging names and intake cleanup ownership","test_intake_cleans_only_its_own_staging_folder","OS administrator can replace files"),
        ("21-07","LOW","Request and upload declared media types","test_request_and_file_media_types","Generic binary parts still require payload validation"),
    ]
    findings = []
    for key,severity,title,test,residual in checks:
        matched = [c for c in cases if c.attrib["name"].split("[")[0]==test]
        passed = bool(matched) and all(len(c)==0 for c in matched)
        findings.append(dict(id=key,severity=severity,title=title,verification_method="inspection and defensive contract test",
                             fix_status="implemented",test=test,test_outcome="passed" if passed else "unverified",residual=residual))
    result = {
        "evidence_version":1,"findings":findings,"api_routes":routes,"excluded_submission_identities":len(blocked),
        "excluded_full_file_scan":scans,"baseline":counts,"original_sqlite_dump_sha256":db_digest,
        "stored_document_hashes":len(stored),"production_index_files_hashed":len(vectors),
        "original_vectors":60,"submission_hashes":17,
        "pytest":{"executed":len(cases),"failed":failures,"skipped":int(suite.get("skipped")),
                  "by_module":test_groups,"by_test":node_counts},
        "live_model_evidence":"phase21-live.json","degraded_evidence":"phase21-degraded.json",
    }
    report = folder/"phase21-controls.json"
    if report.exists():
        previous = json.loads(report.read_text(encoding="utf-8"))
        for phase in ("phase21_1","phase21_2"):
            if phase in previous:
                result[phase] = previous[phase]
    report.write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(len(routes),"routes,",len(cases),"backend tests,",failures,"failures,",counts["schema_revision"])


if __name__=="__main__":
    main()
