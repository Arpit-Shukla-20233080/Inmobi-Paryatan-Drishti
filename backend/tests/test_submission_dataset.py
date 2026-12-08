from collections import Counter
import csv
from io import StringIO
import json
from pathlib import Path
import shutil
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from scripts import prepare_submission_dataset as dataset


def csv_bytes(columns, rows):
    stream = StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=columns)
    writer.writeheader()
    writer.writerows(rows)
    return stream.getvalue().encode()


def register_row(**overrides):
    return {
        "project_id": "VAR-99", "project_name": "Test | Synthetic data - fictional records",
        "district": "Varanasi", "milestone_id": "VAR-99-M2", "milestone": "Test handover",
        "due_date": "2026-12-03", "status": "green", "owner_role": "reviewer",
        "approved_lakh": "1.125", "spent_lakh": "2", "last_updated": "2026-11-20",
        **overrides,
    }


def flag_row(**overrides):
    return {
        "project_id": "VAR-99", "milestone_id": "VAR-99-M2", "expected_flag": "no", "reason": "Test",
        "register_source_row": "1", "inspection_source_page": "1", **overrides,
    }


def jsonl(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_original_checksum_and_changed_bytes(tmp_path):
    original = tmp_path / "submission/register.csv"
    original.parent.mkdir()
    original.write_bytes(b"original")
    manifest = tmp_path / "docs/SUBMISSION_SHA256SUMS.json"
    manifest.parent.mkdir()
    manifest.write_bytes(dataset.json_bytes({
        "algorithm": "SHA-256", "files": [{
            "path": "submission/register.csv", "size_bytes": 8, "sha256": dataset.digest(b"original"),
        }],
    }))
    assert dataset.read_originals(tmp_path, {"register.csv"}) == {"register.csv": b"original"}
    original.write_bytes(b"modified")
    with pytest.raises(ValueError, match="checksum or size mismatch"):
        dataset.read_originals(tmp_path, {"register.csv"})


@pytest.mark.parametrize("columns", [dataset.REGISTER_COLUMNS[:-1], ("wrong", *dataset.REGISTER_COLUMNS[1:])])
def test_register_rejects_incomplete_or_wrong_headers(columns):
    row = {key: value for key, value in register_row().items() if key in columns}
    with pytest.raises(ValueError, match="Unexpected CSV columns"):
        dataset.validate_register(csv_bytes(columns, [row]))


@pytest.mark.parametrize(("second", "message"), [
    (register_row(), "Duplicate milestone"),
    (register_row(milestone_id="VAR-99-M4", spent_lakh="1"), "Conflicting financial values"),
    (register_row(milestone_id="VAR-98-M4"), "milestone does not belong"),
])
def test_register_rejects_invalid_identity_or_conflicting_finances(second, message):
    with pytest.raises(ValueError, match=message):
        dataset.validate_register(csv_bytes(dataset.REGISTER_COLUMNS, [register_row(), second]))


@pytest.mark.parametrize("amount", ["-1", "NaN", "0.000001"])
def test_reject_invalid_money(amount):
    with pytest.raises(ValueError):
        dataset.rupees(amount)


def test_register_counts_finances_once_and_allows_overrun():
    first, second = register_row(), register_row(milestone_id="VAR-99-M4")
    rows, projects = dataset.validate_register(csv_bytes(dataset.REGISTER_COLUMNS, [first, second]))
    assert rows == [first, second]
    assert [values[2:] for values in projects.values()] == [(112_500, 200_000)]


def test_reject_missing_or_invalid_inspections():
    with pytest.raises(ValueError, match="Inspection inventory"):
        dataset.validate_inspections({}, {"VAR-99"})
    with pytest.raises(ValueError, match="invalid PDF"):
        dataset.validate_inspections({"02_Sample_Data/inspections/VAR-99_inspection.pdf": b"bad PDF"}, {"VAR-99"})


@pytest.mark.parametrize(("changes", "message"), [
    ({"inspection_source_page": "2"}, "Inspection page out of range"),
    ({"register_source_row": "0"}, "Register data row out of range"),
    ({"milestone_id": "VAR-99-M9"}, "Unknown or duplicate labelled milestone"),
    ({"project_id": "VAR-98"}, "Register data row 1 does not match"),
])
def test_validate_flag_references(changes, message):
    row = register_row()
    with pytest.raises(ValueError, match=message):
        dataset.validate_flags(csv_bytes(dataset.FLAG_COLUMNS, [flag_row(**changes)]),
                               [row], {"VAR-99": (["page"], [])})
    assert dataset.register_reference([row], "VAR-99", "VAR-99-M2", 1) == row


def test_unsafe_outputs_are_never_overwritten(tmp_path):
    output = tmp_path / "runtime"
    output.mkdir()
    expected = {"register.csv": b"approved"}
    target = output / "register.csv"
    target.write_bytes(b"edited")
    with pytest.raises(ValueError, match="Refusing to overwrite modified output"):
        dataset.check_destination(output, expected, require_all=False)
    assert target.read_bytes() == b"edited"
    target.write_bytes(b"approved")
    (output / "answer_key.jsonl").write_bytes(b"held out")
    with pytest.raises(ValueError, match="Unexpected output file"):
        dataset.check_destination(output, expected, require_all=False)


def test_reproducible_original_submission_preparation(tmp_path):
    shutil.copytree(ROOT / "submission", tmp_path / "submission")
    (tmp_path / "docs").mkdir()
    manifest = tmp_path / "docs/SUBMISSION_SHA256SUMS.json"
    shutil.copyfile(ROOT / "docs" / manifest.name, manifest)
    originals = {file: file.read_bytes() for file in (tmp_path / "submission").rglob("*") if file.is_file()}
    original_manifest = manifest.read_bytes()
    summary = dataset.prepare(tmp_path)
    runtime = tmp_path / "data/synthetic"
    evaluation = tmp_path / "evaluation/datasets/submission_v1"
    outputs = {file: (file.read_bytes(), file.stat().st_mtime_ns)
               for folder in (runtime, evaluation) for file in folder.rglob("*") if file.is_file()}
    assert len(outputs) == 19
    assert "20 questions" in summary and "70.55%" in summary
    assert dataset.prepare(tmp_path) == summary == dataset.prepare(tmp_path, check_only=True)
    assert all((file.read_bytes(), file.stat().st_mtime_ns) == value for file, value in outputs.items())
    assert all(file.read_bytes() == content for file, content in originals.items())
    assert manifest.read_bytes() == original_manifest
    assert not (tmp_path / "storage").exists()

    runtime_manifest = json.loads((runtime / "manifest.json").read_bytes())
    assert {file["path"] for file in runtime_manifest["files"]} == set(dataset.runtime_sources())
    assert set(runtime_manifest) == {
        "dataset_id", "dataset_version", "synthetic", "synthetic_label", "review_date", "risk_window_days",
        "risk_window_inclusive", "project_count", "milestone_count", "inspection_count", "inspection_page_count", "files",
    }
    for entry in runtime_manifest["files"]:
        assert set(entry) == {"path", "original_source_path", "file_type", "size_bytes", "sha256", "page_count"}
        data = (runtime / entry["path"]).read_bytes()
        assert data == originals[tmp_path / "submission" / entry["original_source_path"]]
        assert dataset.digest(data) == entry["sha256"]
    assert (evaluation / "expected_flags.csv").read_bytes() == originals[tmp_path / "submission" / dataset.FLAGS]

    questions, answers = jsonl(evaluation / "questions.jsonl"), jsonl(evaluation / "answer_key.jsonl")
    assert [row["question_id"] for row in questions] == [row["question_id"] for row in answers] == [
        f"{number:02}" for number in range(1, 21)
    ]
    assert all(set(row) == {"question_id", "question", "project_id", "milestone_id", "review_date"} for row in questions)
    assert Counter(row["category"] for row in answers) == dataset.CATEGORIES
    assert questions[1]["project_id"] == "VAR-07"
    assert [item["page_number"] for item in answers[2]["expected_citations"][1:]] == [1, 2]
    assert "Not stated" in answers[2]["expected_answer"]
    assert answers[8]["expected_citations"][1]["related_milestone_ids"] == ["VAR-03-M2"]

    (runtime / "answer_key.jsonl").write_bytes(b"disallowed")
    with pytest.raises(ValueError, match="Unexpected output file"):
        dataset.prepare(tmp_path)
