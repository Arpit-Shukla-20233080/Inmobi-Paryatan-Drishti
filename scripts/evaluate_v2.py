"""Import and evaluate V2.1 using only local application services."""
import argparse
import asyncio
from collections import defaultdict
import csv
from datetime import date
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys

from alembic import command
from alembic.config import Config

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.core.config import Settings
from app.db.session import create_sqlite_engine
from app.ingestion.register_importer import RegisterImporter
from app.ingestion.register_validation import up_gov_v2_mapping
from app.services.risk_service import RiskService

DAY = date(2026, 11, 24)


def read_json(path):
    return json.loads(path.read_bytes())


def checked(result):
    if result.status not in {"SUCCEEDED", "DUPLICATE"}:
        raise RuntimeError(result.model_dump_json())


def reference_projects(dataset):
    lookup = defaultdict(set)
    for filename, field in (("contracts", "contract_no"), ("projects", "go_number"), ("assets", "structural_number")):
        with (dataset / "structured" / (filename + ".csv")).open(encoding="utf-8-sig", newline="") as stream:
            for row in csv.DictReader(stream):
                lookup[row[field]].add(row["project_id"])
    return lookup


def risk_scores(result, reference, truth):
    population = {d["milestone_id"] for d in result["decisions"]}
    if len(population) != reference["register_rows"] or str(DAY) != reference["as_of"] or str(DAY) != truth["as_of"]:
        raise ValueError("Evaluation population or date differs from the reference")
    predicted = defaultdict(set)
    for d in result["decisions"]:
        rules = set(d["applicable_rule_ids"])
        if "R2" in rules:
            rules.discard("R1")  # Hidden GREEN and other handover alerts are exclusive in this reference.
        for rule in rules:
            predicted[rule].add(d["milestone_id"])
    scores = {}
    for rule in ("R1", "R2", "R3", "R4", "R5"):
        expected = {r["milestone_id"] for r in reference["milestone_flags"] if rule in r["flags"]}
        if not expected <= population:
            raise ValueError("Reference contains unknown milestone")
        actual = predicted[rule]
        tp, fp, fn = len(expected & actual), len(actual - expected), len(expected - actual)
        scores[rule] = dict(tp=tp, tn=len(population)-tp-fp-fn, fp=fp, fn=fn,
            precision=tp/(tp+fp) if tp+fp else None, recall=tp/(tp+fn) if tp+fn else None,
            f1=2*tp/(2*tp+fp+fn) if 2*tp+fp+fn else None,
            extra=sorted(actual-expected), missing=sorted(expected-actual))
    labeled = {s["milestone_id"] for s in truth["milestone_scenarios"] if s["case"] == "R1"}
    return dict(milestones=len(population), rules=scores, labeled_r1_detected=sorted(labeled & predicted["R1"]),
        additional_r1=sorted(predicted["R1"] - labeled),
        project_overspend=[f["project_id"] for f in result["projects"] if f["coverage"]=="COMPLETE" and f["overrun_rupees"]],
        scenarios=[dict(case=s["case"], milestone=s["milestone_id"],
                        actual=[r for r in scores if s["milestone_id"] in predicted[r]])
                   for s in truth["milestone_scenarios"]])


def qa_match(question, answer):
    if question["type"] == "unanswerable":
        return answer.answer_status in {"NOT_FOUND", "INSUFFICIENT_EVIDENCE"} and bool(answer.validation)
    if answer.answer_status != "ANSWERED" or not answer.validation or answer.validation.validation_status != "PASSED":
        return False
    cited = {(c.source.source_filename, c.source.ordinal) for c in answer.citations}
    if any((Path(ref["file"]).name, ref["page"]) not in cited for ref in question.get("expected_citations", [])):
        return False
    text = " ".join(answer.answer_text.lower().split())
    if question["type"] == "rag":
        return " ".join(question["expected_answer"].lower().split()) in text
    if question["type"] == "sql":
        # Match values together in row order, bounded to avoid substring matches in numbers and IDs.
        return all(re.search(r"(?<![\w.])" + r"[^\w\n]*".join(re.escape(str(v).lower()) for v in row)
                             + r"(?![\w.])", text) for row in question["expected_rows"])
    key = question["expected"]
    state = key["latest_state"]
    patterns = {"OPEN": r"\bopen\b", "RESOLVED": r"\b(?:resolved|cleared|restarted)\b",
                "CLEAR": r"\b(?:clear|no (?:outstanding |confirmed |handover )*blocker)\b",
                "UNVERIFIED": r"\b(?:unverified|unconfirmed)\b",
                "POTENTIAL_CONCERN": r"\b(?:watch|potential concern|possible delay)\b"}
    return key["milestone_id"].lower() in text and bool(re.search(patterns[state], text))


def fixture_importer(engine, folder, dataset, portable):
    from app.ingestion.inspection_importer import InspectionImporter
    from app.ingestion.pdf_extractor import ExtractedPage, PdfImportResult, PdfIssue, _metadata, HELD_OUT
    options = dict(reference_projects=reference_projects(dataset))
    if not portable:
        return InspectionImporter(engine, folder / "documents", **options)
    from app.models.types import ProcessingStatus
    from pypdf import PdfReader
    manifest = read_json(dataset / "manifest.json")
    hashes = {Path(entry["file"]).name: entry["sha256"] for entry in manifest["documents"]
              if entry["format_id"] in {"S01", "S09", "S10", "S11", "S12", "M01"}}

    class FixtureImporter(InspectionImporter):
        """Pure-Python decoder for checksum-pinned V2 evaluation PDFs only."""
        @staticmethod
        def _extract(content, filename, *, max_bytes, max_pages, max_text_chars, expected_pages):
            digest = sha256(content).hexdigest()
            if digest != hashes.get(filename) or len(content) > max_bytes or not content.startswith(b"%PDF-"):
                raise ValueError(f"Unexpected fixture: {filename}")
            reader = PdfReader(BytesIO(content), strict=True)
            if reader.is_encrypted or not 0 < len(reader.pages) <= max_pages:
                raise ValueError(f"Unsupported fixture: {filename}")
            result = PdfImportResult(filename=filename, file_checksum=digest, total_pages=len(reader.pages),
                                     status="SUCCEEDED")
            pages = []
            size = 0
            for ordinal, page in enumerate(reader.pages, 1):
                text = page.extract_text()
                size += len(text)
                if size > max_text_chars or any(HELD_OUT.search(line.strip()) for line in text.splitlines()[:8]):
                    raise ValueError(f"Ineligible fixture: {filename}")
                if not text.strip():
                    result.status = ProcessingStatus.REJECTED
                    result.unsupported_pages += 1
                    result.errors.append(PdfIssue(code="UNSUPPORTED_PAGE", page=ordinal,
                                                  message="No extractable fixture text"))
                    return result, []
                meta = _metadata(text, ordinal)
                result.pages.append(meta)
                result.extracted_pages += 1
                result.unresolved_dates += meta.inspection_date is None
                pages.append(ExtractedPage(text, meta))
            return result, pages
    return FixtureImporter(engine, folder / "documents", **options)


async def evaluate(dataset, optional, folder, register_only, portable):
    from app.ai.ollama_client import OllamaClient
    from app.services.extraction_service import ExtractionService
    from app.services.blocker_reconciliation import ReconciliationService
    settings = Settings()
    command.upgrade(Config(str(ROOT / "backend/alembic.ini")), "head")
    engine = create_sqlite_engine(settings.sqlite_url)
    try:
        path = dataset / "milestone_register.csv"
        register = RegisterImporter(engine, folder / "documents").import_bytes(
            path.read_bytes(), path.name, mapping=up_gov_v2_mapping())
        checked(register)
        print("Register:", register.status, register.total_data_rows, flush=True)
        if register_only:
            return RiskService(engine, settings).evaluate(review_date=DAY)
        pdfs = fixture_importer(engine, folder, dataset, portable)
        scans = sorted((dataset / "robustness_scans").glob("*.pdf"))
        from app.ingestion.pdf_extractor import validate_inspection
        for scan in scans:
            result = validate_inspection(scan.read_bytes(),scan.name)
            if not result.pages or any(p.extraction_method!="OCR_FALLBACK" or
                    p.extraction_status not in {"EXTRACTED","NEEDS_REVIEW"} for p in result.pages):
                raise RuntimeError("S09 scan lacks an OCR review disposition")
        if len(scans)!=3:
            raise ValueError("Expected three independent S09 robustness examples")
        paths = sorted((dataset / "inspection_pdfs").glob("*.pdf"))
        if len(paths) != 318:
            raise ValueError("Expected 318 S01 inspection files")
        for fmt in optional:
            paths.extend(sorted((dataset / "pdfs" / fmt).glob("*.pdf")))
        for path in paths:
            imported = pdfs.import_bytes(path.read_bytes(), path.name)
            checked(imported)
            if path.parent.name == "inspection_pdfs" and any(p.milestone_status != "VERIFIED" or
                    p.date_status != "EXPLICIT" for p in imported.pages):
                raise RuntimeError(f"Unresolved S01 page in {path.name}")
        async with OllamaClient(settings) as client:
            service = ExtractionService(engine, client)
            extraction = await service.run(service.select_ids(), retry_failed=True)
        reconciled = ReconciliationService(engine).reconcile_all()
        if reconciled.status != "SUCCEEDED":
            raise RuntimeError(reconciled.reason)
        result = RiskService(engine, settings).evaluate(review_date=DAY, persist=True)
        report = dict(decoder="pypdf" if portable else "pymupdf", pdfs=len(paths), extraction=extraction["dispositions"],
            risk=risk_scores(result, read_json(dataset.parent / "reference_risk_results.json"),
                                       read_json(dataset / "ground_truth.json")))
        (folder / "risk.json").write_text(json.dumps(report, indent=2))
        from index_inspections import open_index
        from app.ai.embedding_service import EvidenceError
        try:
            with open_index(settings) as index:
                report["index"] = index.run()["status"]
        except EvidenceError as exc:
            report["index"] = str(exc)
        from app.ai.query_contracts import Question
        from app.services.assistant_service import AssistantService
        results = []
        questions = read_json(dataset / "golden_qa.json")["questions"]
        async with AssistantService(settings) as assistant:
            for item in questions:
                if item["schema"] != "app_and_toolkit":
                    continue
                answer = await assistant.ask(Question(question=item["question"]))
                results.append(dict(id=item["id"], passed=qa_match(item, answer), status=answer.answer_status,
                                    answer=answer.answer_text))
        report.update(qa=results, qa_passed=sum(r["passed"] for r in results),
                      toolkit_skipped=sum(q["schema"]=="toolkit_sqlite" for q in questions))
        return report
    finally:
        engine.dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=ROOT.parent / "output")
    parser.add_argument("--optional", nargs="+", choices=["S10", "S11", "S12", "M01"], default=[])
    parser.add_argument("--register-only", action="store_true", help="Audit register-only decisions before PDF processing")
    parser.add_argument("--portable-pdf", action="store_true",
                        help="Use the toolkit pypdf decoder for checksum-pinned evaluation fixtures")
    args = parser.parse_args()
    from tempfile import mkdtemp
    base = ROOT / "evaluation/results"
    base.mkdir(parents=True, exist_ok=True)
    folder = Path(mkdtemp(prefix="phase22-", dir=base))
    print(folder, flush=True)
    os.environ.setdefault("MODEL_CACHE_DIRECTORY", str(base / "model_cache"))
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.update(STORAGE_ROOT=str(folder), DATABASE_URL="sqlite:///" + (folder/"data.db").as_posix(),
        DOCUMENT_STORAGE_DIRECTORY=str(folder/"documents"), CHROMA_PERSIST_DIRECTORY=str(folder/"vector_index"),
        REPORT_STORAGE_DIRECTORY=str(folder/"reports"), REVIEW_DATE=DAY.isoformat())
    report = asyncio.run(evaluate(args.dataset.resolve(), args.optional, folder, args.register_only, args.portable_pdf))
    (folder / "results.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
