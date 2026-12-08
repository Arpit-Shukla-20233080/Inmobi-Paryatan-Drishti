from datetime import date

import pytest

from app.ingestion.pdf_extractor import _metadata
from app.ingestion.inspection_importer import InspectionImporter, page_keys


@pytest.mark.parametrize("label", ["Date of Inspection", "Date of Submission", "As of"])
def test_date_labels(label):
    assert _metadata(f"{label}: 24/11/2026", 1).inspection_date == date(2026, 11, 24)
    assert _metadata(f"{label}: 31/11/2026", 1).date_status == "INVALID"
    assert _metadata(f"{label}: 24/11/2026\nInspection date: 2026-12-01", 1).date_status == "AMBIGUOUS"


@pytest.mark.parametrize("label", ["Number of bridge (if any)", "Number of culvert (if any)",
    "Bridge/Culvert Structural Number", "Bridge Structural/ID Number", "Name of the Bridge/ID of the bridge"])
def test_exact_structural_reference(label):
    assert page_keys(f"{label}: Local bridge / BR01@10.5") == {"BR01@10.5"}


def test_explicit_project_and_package_must_agree(tmp_path):
    importer = InspectionImporter(None, tmp_path, reference_projects={"C1": {"P1"}, "GO1": {"P1"}})
    text = "Contract / Package No.: C1\nShasanadesh (G.O.) No. & Date: GO1 dated 21/11/2026"
    matched = _metadata(text, 1)
    importer._resolve_references(text, matched, None)
    assert matched.project_references == ["P1"]
    conflict = _metadata("Project ID: P2\n" + text, 1)
    importer._resolve_references(text, conflict, None)
    assert conflict.project_references == ["P1", "P2"]
