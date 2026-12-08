"""Prepare and verify the fixed hackathon submission without using runtime storage."""

import argparse
from collections import Counter
import csv
from decimal import Decimal
import hashlib
from io import StringIO
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.schemas.persistence import (
    FinancialSnapshotCreate, MilestoneCreate, MilestoneSnapshotCreate, ProjectCreate,
    SourceDocumentCreate, SourceEvidenceCreate,
)
from app.ingestion.register_validation import COLUMNS as REGISTER_COLUMNS, rupees, source_date

DATASET_ID = "paryatandrishti_submission_v1"
REVIEW_DATE = "2026-11-24"
RISK_WINDOW_DAYS = 14
SYNTHETIC_MARKER = "Synthetic data - fictional records"
REGISTER = "02_Sample_Data/register.csv"
FLAGS = "02_Sample_Data/expected_flags.csv"
QUESTIONS = "03_Eval_Questions.pdf"
DESIGN = ("01_Brief.pdf", "04_Sample_Output/VAR-07_review_brief.pdf")
PROJECT_IDS = {f"{prefix}-{n:02}" for prefix, count in (("VAR", 7), ("AYO", 3), ("BUN", 2))
               for n in range(1, count + 1)}
FLAG_COLUMNS = (
    "project_id", "milestone_id", "expected_flag", "reason", "register_source_row", "inspection_source_page",
)
CATEGORIES = {"risk flag": 8, "figure lookup": 5, "cleared blocker": 3, "missing information": 2, "trap": 2}
MILESTONE_ID = r"(?:VAR|AYO|BUN)-[0-9]{2}-M[1-9][0-9]*"


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digest(content):
    return hashlib.sha256(content).hexdigest()


def inspection_name(project_id):
    return f"{project_id}_inspection.pdf"


def runtime_sources():
    return {"register.csv": REGISTER, **{
        f"inspections/{inspection_name(project)}": f"02_Sample_Data/inspections/{inspection_name(project)}"
        for project in sorted(PROJECT_IDS)
    }}


def read_originals(root, expected):
    manifest = json.loads((root / "docs/SUBMISSION_SHA256SUMS.json").read_bytes())
    entries = {entry["path"]: entry for entry in manifest["files"]}
    paths = {f"submission/{path}" for path in expected}
    check(manifest["algorithm"] == "SHA-256" and len(entries) == len(manifest["files"]) and entries.keys() == paths,
          "Original SHA-256 manifest inventory does not match the approved submission")
    actual = {path.relative_to(root).as_posix() for path in (root / "submission").rglob("*") if path.is_file()}
    check(actual == paths, f"Original inventory differs: missing {sorted(paths - actual)}, extra {sorted(actual - paths)}")
    contents = {}
    for path in sorted(expected):
        relative = f"submission/{path}"
        source = root / relative
        check(source.resolve() == source, f"Redirected source path: {relative}")
        content = source.read_bytes()
        entry = entries[relative]
        check(len(content) == entry["size_bytes"] and digest(content) == entry["sha256"],
              f"Original checksum or size mismatch: {relative}")
        contents[path] = content
    return contents


def csv_rows(content, columns):
    reader = csv.DictReader(StringIO(content.decode("utf-8-sig"), newline=""), strict=True)
    check(reader.fieldnames == list(columns), f"Unexpected CSV columns. Expected {', '.join(columns)}")
    rows = list(reader)
    check(rows and all(None not in row and None not in row.values() for row in rows),
          "Every CSV data row must have the expected number of fields")
    return rows


def validate_register(content):
    rows = csv_rows(content, REGISTER_COLUMNS)
    projects = {}
    milestones = set()
    for ordinal, row in enumerate(rows, 1):
        project, milestone = row["project_id"], row["milestone_id"]
        check(re.fullmatch(r"(?:VAR|AYO|BUN)-[0-9]{2}", project), f"Row {ordinal}: invalid project ID")
        check(re.fullmatch(MILESTONE_ID, milestone) and milestone.startswith(project + "-M"),
              f"Row {ordinal}: milestone does not belong to project")
        check(milestone not in milestones, f"Duplicate milestone ID: {milestone}")
        milestones.add(milestone)
        name, separator, marker = row["project_name"].rpartition(" | ")
        check(separator and marker == SYNTHETIC_MARKER and row["district"].strip(),
              f"Row {ordinal}: missing synthetic label or district")
        ProjectCreate(external_id=project, name=name, district=row["district"])
        MilestoneCreate(external_id=milestone, project_id=1)
        effective = source_date(row["last_updated"])
        SourceEvidenceCreate(document_id=1, evidence_type="CSV_ROW", ordinal=ordinal,
                             row_values=row, source_date=effective)
        MilestoneSnapshotCreate(
            milestone_id=1, import_id=1, source_evidence_id=ordinal, original_description=row["milestone"],
            planned_due_date=source_date(row["due_date"]), source_effective_date=effective,
            register_status=row["status"].upper(), owner_role=row["owner_role"] or None,
        )
        approved, spent = rupees(row["approved_lakh"]), rupees(row["spent_lakh"])
        FinancialSnapshotCreate(project_id=1, import_id=1, source_effective_date=effective,
                                evidence_ids=(ordinal,), approved_rupees=approved, spent_rupees=spent)
        values = (row["project_name"], row["district"], approved, spent)
        previous = projects.setdefault(project, values)
        check(previous[2:] == values[2:], f"Conflicting financial values for {project} on row {ordinal}")
        check(previous[:2] == values[:2], f"Conflicting project name or district for {project} on row {ordinal}")
    return rows, projects


def pdf_pages(content, name):
    try:
        with pymupdf.open(stream=content, filetype="pdf") as document:
            check(document.is_pdf and not document.needs_pass and not document.is_repaired,
                  f"{name}: expected a readable, intact PDF")
            pages = [page.get_text().strip() for page in document]
    except (pymupdf.FileDataError, RuntimeError) as exc:
        raise ValueError(f"{name}: invalid PDF") from exc
    check(pages and all(pages), f"{name}: PDF has no extractable text on one or more pages")
    return pages


def validate_inspections(contents, projects):
    expected = {f"02_Sample_Data/inspections/{inspection_name(project)}" for project in projects}
    check(set(contents) == expected, "Inspection inventory must have one PDF for every project")
    inspections = {}
    for project in sorted(projects):
        name = inspection_name(project)
        content = contents[f"02_Sample_Data/inspections/{name}"]
        pages = pdf_pages(content, name)
        SourceDocumentCreate(document_type="INSPECTION_PDF", original_filename=name, storage_ref=f"inspections/{name}",
                             sha256=digest(content), size_bytes=len(content), page_count=len(pages))
        dates = []
        for ordinal, text in enumerate(pages, 1):
            check(f"Project ID: {project}" in text.splitlines() and SYNTHETIC_MARKER in text.splitlines(),
                  f"{name} page {ordinal}: missing matching project ID or synthetic label")
            check(f"Page {ordinal} of {len(pages)}" in text.splitlines(), f"{name}: printed page order differs")
            match = re.search(r"^Inspection date: (.+)$", text, re.MULTILINE)
            check(match, f"{name} page {ordinal}: missing inspection date")
            inspected = source_date(match[1])
            dates.append(inspected)
            SourceEvidenceCreate(document_id=1, evidence_type="PDF_PAGE", ordinal=ordinal,
                                 page_text=text, source_date=inspected)
        inspections[project] = (pages, dates)
    return inspections


def register_reference(rows, project, milestone, ordinal):
    check(1 <= ordinal <= len(rows), f"Register data row out of range: {ordinal}")
    row = rows[ordinal - 1]
    check((row["project_id"], row["milestone_id"]) == (project, milestone),
          f"Register data row {ordinal} does not match {project}/{milestone}")
    return row


def inspection_reference(inspections, project, ordinal):
    check(project in inspections and 1 <= ordinal <= len(inspections[project][0]),
          f"Inspection page out of range: {project} page {ordinal}")
    return inspections[project][0][ordinal - 1]


def validate_flags(content, rows, inspections):
    labels = csv_rows(content, FLAG_COLUMNS)
    milestones = {row["milestone_id"] for row in rows}
    seen = set()
    positive = set()
    for label in labels:
        project, milestone = label["project_id"], label["milestone_id"]
        check(milestone in milestones and milestone not in seen, f"Unknown or duplicate labelled milestone: {milestone}")
        seen.add(milestone)
        check(label["expected_flag"] in {"yes", "no"} and label["reason"].strip(), f"Invalid label for {milestone}")
        register_reference(rows, project, milestone, int(label["register_source_row"]))
        inspection_reference(inspections, project, int(label["inspection_source_page"]))
        if label["expected_flag"] == "yes":
            positive.add(milestone)
    check(seen == milestones, "Expected flags do not cover every milestone")
    return labels, positive


QUESTION_ROW = re.compile(
    rf"(?m)^(?P<id>[0-9]{{2}})\n(?P<body>[\s\S]+?)\n(?P<source>{MILESTONE_ID} / R[^\n]+)\n"
    rf"(?P<category>{'|'.join(CATEGORIES)})\s*(?=^[0-9]{{2}}$|\Z)"
)
SOURCE_REFERENCE = re.compile(rf"(?P<milestone>{MILESTONE_ID}) / R(?P<row>[0-9]+)(?: \+ P(?P<pages>[0-9, ]+))?")


def convert_questions(content, rows, inspections):
    questions, answers = [], []
    pages = pdf_pages(content, QUESTIONS)
    check(len(pages) == 4, "Expected four pages in the evaluation question PDF")
    for page in pages:
        context = re.search(r"^Project ID: (.+)$", page, re.MULTILINE)
        _, header, table = page.partition("\nCategory\n")
        check(context and header and "Review date: 24 November 2026" in page and "14-day window, inclusive" in page,
              "Unrecognized evaluation question page")
        group = set(context[1].split(", "))
        table = table.strip()
        offset = 0
        for match in QUESTION_ROW.finditer(table):
            check(match.start() == offset, "Unparsed evaluation table content")
            offset = match.end()
            question, mark, answer = " ".join(match["body"].split()).partition("?")
            check(mark and question and answer.strip(), f"Incomplete question or answer: {match['id']}")
            reference = SOURCE_REFERENCE.fullmatch(match["source"])
            check(reference, f"Unrecognized source reference: {match['source']}")
            milestone = reference["milestone"]
            project = milestone.rsplit("-M", 1)[0]
            check(project in group, f"Question context does not match its evaluation page group: {match['id']}")
            row_number = int(reference["row"])
            register_reference(rows, project, milestone, row_number)
            citations = [{"source_type": "CSV_ROW", "original_filename": "register.csv", "register_data_row": row_number,
                          "project_id": project, "milestone_id": milestone}]
            for page_number in map(int, reference["pages"].split(",")) if reference["pages"] else ():
                text = inspection_reference(inspections, project, page_number)
                citation = {"source_type": "PDF_PAGE", "original_filename": inspection_name(project),
                            "page_number": page_number, "project_id": project}
                mentioned = set(re.findall(MILESTONE_ID, text))
                if milestone in mentioned:
                    citation["milestone_id"] = milestone
                # Question 09 explicitly contrasts the cited walkway with the sibling railing milestone.
                if match["id"] == "09":
                    check("VAR-03-M2" in mentioned, "Question 09 sibling milestone is absent from the cited page")
                    citation["related_milestone_ids"] = ["VAR-03-M2"]
                citations.append(citation)
            questions.append({"question_id": match["id"], "question": question + mark, "project_id": project,
                              "milestone_id": milestone, "review_date": REVIEW_DATE})
            answers.append({"question_id": match["id"], "category": match["category"], "expected_answer": answer.strip(),
                            "original_source_reference": match["source"], "expected_citations": citations})
        check(offset == len(table) and offset > 0, "Unparsed evaluation table content")
    ids = [f"{value:02}" for value in range(1, 21)]
    check([q["question_id"] for q in questions] == ids == [a["question_id"] for a in answers],
          "Evaluation requires the ordered, unique question IDs 01–20 in both files")
    check(Counter(a["category"] for a in answers) == CATEGORIES, "Unexpected evaluation question category counts")
    for question, reference in {"03": "VAR-07-M2 / R7 + P1, 2", "07": "VAR-01-M1 / R1 + P1, 2",
                                "09": "VAR-03-M1 / R3 + P1", "10": "VAR-03-M2 / R14 + P1",
                                "11": "VAR-04-M1 / R4 + P1", "16": "BUN-01-M1 / R11"}.items():
        check(answers[int(question) - 1]["original_source_reference"] == reference,
              f"Question {question}: unexpected regression in source reference")
    return questions, answers


def json_bytes(value):
    return (json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()


def jsonl_bytes(rows):
    return "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows).encode()


def inventory(path, source_path, file_type, content, page_count=None):
    return {"path": path, "original_source_path": source_path, "file_type": file_type,
            "sha256": digest(content), "size_bytes": len(content), "page_count": page_count}


def check_destination(directory, outputs, *, require_all):
    check(directory.resolve() == directory, f"Redirected output directory: {directory}")
    allowed_dirs = {parent for path in outputs for parent in Path(path).parents}
    for entry in directory.rglob("*"):
        relative = entry.relative_to(directory)
        check(entry.resolve() == entry, f"Redirected output path: {entry}")
        if entry.is_dir():
            check(relative in allowed_dirs, f"Unexpected output directory: {entry}")
        else:
            check(entry.is_file() and relative.as_posix() in outputs, f"Unexpected output file: {entry}")
            check(entry.read_bytes() == outputs[relative.as_posix()], f"Refusing to overwrite modified output: {entry}")
    if require_all:
        for path in outputs:
            check((directory / path).is_file(), f"Missing prepared output: {directory / path}")


def publish(directory, outputs):
    directory.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".submission-", dir=directory.parent) as staging:
        for relative, content in outputs.items():
            target = directory / relative
            if target.is_file():
                check(target.resolve() == target and target.read_bytes() == content, f"Modified output: {target}")
                continue
            temporary = Path(staging) / "file"
            temporary.write_bytes(content)
            target.parent.mkdir(parents=True, exist_ok=True)
            check(target.resolve() == target, f"Redirected output path: {target}")
            try:
                # Linking publishes complete bytes and fails if a concurrent writer created the output.
                os.link(temporary, target)
            except FileExistsError:
                check(target.is_file() and target.resolve() == target and target.read_bytes() == content,
                      f"Refusing to overwrite modified output: {target}")
            temporary.unlink()


EVALUATION_README = """# Submission v1 evaluation fixtures

Synthetic data - fictional records.

Feed the evaluator question text and scope from `questions.jsonl`. Keep `answer_key.jsonl` and
`expected_flags.csv` available only to scoring code. Join question records using `question_id`.
The answer key preserves the source PDF's category, answer wording, and reference, with
line wrapping normalized. The PDF defines no answer-status enum. Citation row numbers exclude
the register header and PDF pages are one-based. The VAR-03 page in question 09 explains the
distinction between the requested milestone and its sibling.

Keep this directory outside runtime build contexts, mounts, ingestion and retrieval.
These are developer-visible reference cases. Keep future robustness inputs separately.
Results remain NOT RUN.

Regenerate or check these fixtures with `scripts/prepare_submission_dataset.py`.
"""


def prepare(root=ROOT, *, check_only=False):
    root = root.resolve()
    allowed = runtime_sources()
    originals = read_originals(root, {*allowed.values(), FLAGS, QUESTIONS, *DESIGN})
    rows, projects = validate_register(originals[REGISTER])
    check(set(projects) == PROJECT_IDS and len(rows) == 21, "Unexpected submitted project or milestone counts")
    districts = Counter(item[1] for item in projects.values())
    check(districts == {"Varanasi": 7, "Ayodhya": 3, "Bundelkhand": 2}, "Unexpected project districts")
    approved = sum(item[2] for item in projects.values())
    spent = sum(item[3] for item in projects.values())
    check((approved, spent) == (83_200_000, 58_700_000), "Unexpected submitted financial totals")
    check(projects["BUN-01"][2:] == (6_000_000, 6_300_000) and any(
        row["project_id"] == "BUN-01" and re.search(r"\b25\s*%", row["milestone"]) for row in rows
    ), "Submitted BUN-01 overrun or explicit progress is missing")
    inspections = validate_inspections({original: originals[original] for original in allowed.values()
                                        if original != REGISTER}, projects)
    page_count = sum(len(item[0]) for item in inspections.values())
    check(page_count == 14 and [str(day) for day in inspections["VAR-01"][1]] == ["2026-11-21", "2026-11-23"]
          and len(inspections["VAR-07"][0]) == 2 and "block the ramp approach" in inspections["VAR-07"][0][1],
          "Unexpected inspection page counts or chronology")
    labels, positive = validate_flags(originals[FLAGS], rows, inspections)
    check(positive == {"VAR-05-M1", "VAR-07-M2"}, "Unexpected submitted positive label set")
    questions, answers = convert_questions(originals[QUESTIONS], rows, inspections)
    SourceDocumentCreate(document_type="REGISTER_CSV", original_filename="register.csv", storage_ref="register.csv",
                         sha256=digest(originals[REGISTER]), size_bytes=len(originals[REGISTER]))
    dataset = {"dataset_id": DATASET_ID, "dataset_version": "v1", "synthetic": True,
               "synthetic_label": SYNTHETIC_MARKER + ".", "review_date": REVIEW_DATE,
               "risk_window_days": RISK_WINDOW_DAYS, "risk_window_inclusive": True}
    runtime = {path: originals[source] for path, source in allowed.items()}
    runtime["manifest.json"] = json_bytes({
        **dataset, "project_count": len(projects), "milestone_count": len(rows), "inspection_count": len(inspections),
        "inspection_page_count": page_count,
        "files": [inventory(path, source, "REGISTER_CSV", runtime[path]) if source == REGISTER else
                  inventory(path, source, "INSPECTION_PDF", runtime[path],
                            len(inspections[Path(path).stem.removesuffix("_inspection")][0]))
                  for path, source in sorted(allowed.items())],
    })
    evaluation = {"questions.jsonl": jsonl_bytes(questions), "answer_key.jsonl": jsonl_bytes(answers),
                  "expected_flags.csv": originals[FLAGS], "README.md": EVALUATION_README.encode()}
    evaluation["manifest.json"] = json_bytes({
        **dataset, "question_count": len(questions), "risk_label_count": len(labels),
        "originals": [inventory(FLAGS, FLAGS, "CSV", originals[FLAGS]),
                      inventory(QUESTIONS, QUESTIONS, "PDF", originals[QUESTIONS], 4)],
        "files": [{"path": path, "sha256": digest(content), "size_bytes": len(content)}
                  for path, content in sorted(evaluation.items())],
    })
    destinations = ((root / "data/synthetic", runtime), (root / "evaluation/datasets/submission_v1", evaluation))
    for directory, outputs in destinations:
        check_destination(directory, outputs, require_all=check_only)
    if not check_only:
        for directory, outputs in destinations:
            publish(directory, outputs)
            check_destination(directory, outputs, require_all=True)
    return (f"Verified {len(originals)} originals, {len(runtime) - 1} runtime files, {len(projects)} projects, "
            f"{len(rows)} milestones, {len(inspections)} inspections/{page_count} pages, "
            f"{len(labels)} labels ({len(positive)} positive), {len(questions)} questions. "
            f"INR {approved:,} approved, {spent:,} spent, {approved - spent:,} remaining "
            f"({Decimal(spent) * 100 / approved:.2f}% utilization).")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Validate sources and prepared outputs without writing")
    args = parser.parse_args()
    try:
        print(prepare(check_only=args.check))
    except (ValueError, OSError, csv.Error) as exc:
        parser.exit(1, f"Dataset validation failed: {exc}\n")


if __name__ == "__main__":
    main()
