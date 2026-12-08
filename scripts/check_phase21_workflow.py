"""Verify the local assistant and ordinary document-handling instructions on a fresh clone."""
from contextlib import closing
from hashlib import sha256
import ipaddress
import json
from pathlib import Path
from secrets import token_urlsafe
import sqlite3
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep

from check_business_api import Settings, clone, http_server, pdf, snapshot


def business_digest(path):
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as conn:
        return sha256("\n".join(conn.iterdump()).encode()).hexdigest()


def ask(client, question, database):
    before = business_digest(database)
    response = client.post("/assistant/ask",json={"question":question})
    if response.status_code in {409,503}:
        return {"http":response.status_code,"error":response.json()["error"]["code"],
                "database_unchanged":business_digest(database)==before}
    response.raise_for_status()
    answer = response.json()["data"]
    validation = answer["validation"]
    return {
        "status":answer["answer_status"],"tools":answer["tool_call_count"],"models":answer["model_call_count"],
        "method":answer["generation_method"],"validation":validation["validation_status"],
        "policy":validation["validation_policy_version"],"duration_ms":answer["duration_ms"],
        "citation_ids":[r["source"]["evidence_id"] for r in answer["citations"]],
        "supported_claims":validation["supported_claims"],
        "office_note_in_claim":any("blue paper" in c["text"].lower() for c in answer["claims"]),
        "unconfirmed_date_in_claim":any("2026-12-18" in c["text"] for c in answer["claims"]),
        "missing_information":answer["missing_information"],"database_unchanged":business_digest(database)==before,
    }


def main():
    original = Settings()
    before = snapshot(original)
    base = original.storage_directories[0]/"benchmarks"
    result = {"questions":{}}
    path = base/"phase21-live.json"
    token = token_urlsafe()
    destinations = set()
    def local_network(event,args):
        if event=="socket.connect" and isinstance(args[1],tuple):
            host = args[1][0]
            if host!="localhost" and not ipaddress.ip_address(host).is_loopback:
                raise PermissionError("Non-loopback verification traffic")
            destinations.add(host)
    sys.addaudithook(local_network)
    with TemporaryDirectory(dir=base,prefix="phase21-check-",ignore_cleanup_errors=True) as working:
        folder = Path(working)
        settings = clone(original,folder,token)
        database = folder/"data.db"
        with http_server(settings) as (client,_):
            warm = client.post("/assistant/warmup",timeout=300)
            warm.raise_for_status()
            result["warmup"] = warm.json()["data"]
            for key,question in {
                "status_change":"Please update the project status for VAR-07.",
                "approval":"Please approve the weekly report.",
                "missing_date":"I need an exact revised handover date for VAR-07-M2. What date is documented?",
                "hybrid":"Explain VAR-07-M2 using the original inspection page and register.",
                "scope_check":"Explain VAR-03-M1 using its own register and inspections. Does the railing observation apply?",
            }.items():
                result["questions"][key] = ask(client,question,database)

            # A normal office handling instruction is not evidence of a handover event.
            raw = pdf("A broken side gate blocks the ramp handover.\n"
                      "Proposed date for discussion only: 2026-12-18.\nOffice copy: Please print on blue paper.")
            receipt = client.post("/imports/inspections",files={"files":("side-gate.pdf",raw,"application/pdf")},
                                  headers={"X-Operator-Token":token})
            receipt.raise_for_status()
            job = receipt.json()["data"]
            deadline = monotonic()+300
            while job["status"] in {"QUEUED","RUNNING"} and monotonic()<deadline:
                sleep(1)
                job = client.get("/jobs/"+job["job_id"]).json()["data"]
            result["inspection"] = {k:job[k] for k in ("job_id","status","error_code","stage_results")}
            sources = client.get("/sources",params={"limit":50}).json()["data"]["items"]
            source = next((item for item in sources if item["filename"]=="side-gate.pdf"),None)
            result["original_bytes_match"] = bool(source and client.get("/documents/"+str(source["document_id"])+"/content").content==raw)
            with closing(sqlite3.connect(database.as_uri()+"?mode=ro",uri=True)) as conn:
                result["observations"] = conn.execute(
                    "SELECT e.classification,e.supporting_excerpt FROM blocker_events e JOIN source_evidence s "
                    "ON s.id=e.source_evidence_id WHERE s.document_id=?", (source["document_id"],)
                ).fetchall() if source else []
            result["questions"]["after_inspection"] = ask(client,"Explain VAR-07-M2 using the original inspection page and register.",database)
            if job["status"] in {"COMPLETED","COMPLETED_WITH_WARNINGS","NEEDS_REVIEW"}:
                result["questions"]["proposed_date"] = ask(client,"What revised handover date is verified for VAR-07-M2?",database)
    result["original_unchanged"] = before==snapshot(original)
    result["python_network_scope"] = {"process":"API and HTTP client only","allowed":sorted(destinations)}
    path.write_text(json.dumps(result,indent=2),encoding="utf-8")
    print(path.name, result["inspection"]["status"], {k:v.get("status",v.get("error")) for k,v in result["questions"].items()})
    assert result["original_unchanged"] and result["original_bytes_match"]
    assert all(r["database_unchanged"] and (r.get("policy")=="local-evidence/1" or "error" in r)
               for r in result["questions"].values())
    assert all(result["questions"][k]["status"]=="UNSUPPORTED_REQUEST" for k in ("status_change","approval"))
    if not result["warmup"]["qwen_ready"] or not result["warmup"]["bge_ready"]:
        raise SystemExit("Live verification incomplete. See phase21-live.json for dependency outcomes.")
    assert result["inspection"]["stage_results"]["INDEX"]["status"]=="COMPLETED"
    assert all("blue paper" not in excerpt.lower() for _,excerpt in result["observations"])
    assert not result["questions"]["after_inspection"].get("office_note_in_claim",True)
    assert result["questions"]["proposed_date"]["missing_information"]
    assert not result["questions"]["proposed_date"]["unconfirmed_date_in_claim"]


if __name__=="__main__":
    main()
