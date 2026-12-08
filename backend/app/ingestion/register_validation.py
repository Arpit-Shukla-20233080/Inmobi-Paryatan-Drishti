from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
import csv
from io import StringIO
from pathlib import Path
import json
import re

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from typing import Literal

from app.ingestion.import_contracts import SourceImportResult, issue
from app.models.types import RegisterStatus
from app.schemas.persistence import ProjectCreate, MilestoneCreate, SourceDocumentCreate

COLUMNS = (
    "project_id", "project_name", "district", "milestone_id", "milestone",
    "due_date", "status", "owner_role", "approved_lakh", "spent_lakh", "last_updated",
)
V2_STATUS_FIELDS = ("physical_progress_pct", "handover_status", "evidence_verified")
DEFAULT_MAX_BYTES = 5 * 1024 * 1024
UNSAFE_FILENAME = re.compile(r'[\\/:<>|?*"\x00-\x1f\x7f]')


class ImportResult(SourceImportResult):
    mapping_checksum: str | None = None
    total_data_rows: int = 0
    valid_rows: int = 0
    invalid_rows: int = 0
    projects_created: int = 0
    projects_reused: int = 0
    milestones_created: int = 0
    milestones_reused: int = 0
    register_snapshots_created: int = 0
    register_snapshots_reused: int = 0
    financial_snapshots_created: int = 0
    financial_snapshots_reused: int = 0
    source_rows_created: int = 0


class ColumnMapping(BaseModel):
    model_config = ConfigDict(extra="forbid")
    columns: dict[str, str] = Field(default_factory=lambda: {column: column for column in COLUMNS})
    financial_scope: Literal["project_total", "milestone_allocated"] = "project_total"
    monetary_unit: Literal["lakh_rupees"] = "lakh_rupees"
    date_format: Literal["YYYY-MM-DD"] = "YYYY-MM-DD"


def unique_json_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Mapping JSON contains duplicate keys")
        result[key] = value
    return result


def up_gov_v2_mapping() -> ColumnMapping:
    """Built-in mapping for the offline UP milestone register export."""
    return load_mapping(Path(__file__).with_name("up-gov-v2.json").read_bytes())


def load_mapping(content: bytes) -> ColumnMapping:
    return ColumnMapping.model_validate(json.loads(content.decode("utf-8-sig"), object_pairs_hook=unique_json_keys))


def source_date(value):
    if not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("Expected an ISO calendar date (YYYY-MM-DD)")
    return date.fromisoformat(value)


def rupees(value):
    if not re.fullmatch(r"[+-]?[0-9]+(?:\.[0-9]+)?", value):
        raise ValueError("Expected a nonnegative decimal amount in lakh rupees")
    try:
        amount = Decimal(value)
        if not 0 <= amount <= Decimal(2**63 - 1) / 100_000:
            raise ValueError("Amount is negative or outside the integer rupee range")
        numerator, denominator = amount.as_integer_ratio()
        whole, remainder = divmod(numerator * 100_000, denominator)
        if remainder:
            raise ValueError("Amount cannot be represented in whole rupees")
        return whole
    except InvalidOperation as exc:
        raise ValueError("Invalid monetary amount") from exc


@dataclass(frozen=True)
class RegisterRow:
    ordinal: int
    raw: dict[str, str]
    project: ProjectCreate
    milestone_id: str
    facts: dict
    approved_rupees: int
    spent_rupees: int

    @property
    def effective(self):
        return self.facts["source_effective_date"]


def parse_register(content: bytes, filename: str, checksum: str, mapping: ColumnMapping, max_bytes: int):
    if not filename.lower().endswith(".csv") or UNSAFE_FILENAME.search(filename):
        return [], 0, [issue("INVALID_FILE_TYPE", "Supply a safe CSV filename")]
    try:
        SourceDocumentCreate(document_type="REGISTER_CSV", original_filename=filename,
                             storage_ref=f"registers/{checksum}.csv", sha256=checksum, size_bytes=len(content))
    except ValidationError:
        return [], 0, [issue("INELIGIBLE_SOURCE", "Filename is invalid or reserved for evaluation material")]
    if len(content) > max_bytes:
        return [], 0, [issue("FILE_TOO_LARGE", "CSV exceeds the configured byte limit")]
    try:
        decoded = content.decode("utf-8-sig")
    except UnicodeError:
        return [], 0, [issue("INVALID_ENCODING", "CSV must use UTF-8, optionally with BOM")]
    if not decoded.strip():
        return [], 0, [issue("EMPTY_FILE", "CSV is empty")]
    if "\x00" in decoded:
        return [], 0, [issue("INVALID_ENCODING", "CSV contains NUL bytes")]
    external = mapping.columns
    if (set(external.values()) != set(COLUMNS) or len(external) != len(COLUMNS)
            or any(not column.strip() for column in external)
            or len({column.strip().casefold() for column in external}) != len(external)):
        return [], 0, [issue("INVALID_MAPPING", "Map each required field exactly once from a distinct header")]
    reader = csv.reader(StringIO(decoded, newline=""), strict=True)
    try:
        headers = next(reader)
    except (csv.Error, StopIteration):
        return [], 0, [issue("MALFORMED_CSV", "Could not read the CSV header")]
    normalized = [header.strip().casefold() for header in headers]
    if any(not header for header in normalized) or len(set(normalized)) != len(headers):
        return [], 0, [issue("AMBIGUOUS_HEADER", "CSV headers must be nonempty and unique")]
    if {"expected_flag", "register_source_row", "inspection_source_page"}.intersection(normalized):
        return [], 0, [issue("INELIGIBLE_SOURCE", "Evaluation label columns are outside the runtime register")]
    if len(headers) == 1 and any(sep in headers[0] for sep in (";", "\t", "|")):
        return [], 0, [issue("UNSUPPORTED_DELIMITER", "Use a comma-delimited CSV")]
    missing = set(external) - set(headers)
    if missing:
        return [], 0, [issue("MISSING_COLUMN", "Required mapped column is missing", field=external[name])
                        for name in sorted(missing)]
    errors, rows = [], []
    ordinal = 0
    try:
        for ordinal, fields in enumerate(reader, 1):
            if len(fields) != len(headers):
                errors.append(issue("ROW_WIDTH", "Data row does not match header width", ordinal))
                continue
            raw = dict(zip(headers, fields, strict=True))
            canonical = {field: raw[header] for header, field in external.items()}
            row, row_errors = normalize_row(ordinal, raw, canonical)
            if row and mapping.financial_scope == "milestone_allocated":
                progress = raw.get("physical_progress_pct")
                if progress is not None and (not re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]+)?", progress)
                                             or Decimal(progress) > 100):
                    row_errors.append(issue("INVALID_VALUE", "Expected milestone progress from 0 to 100", ordinal,
                                            "physical_progress_pct"))
                if "evidence_verified" in raw and raw["evidence_verified"] not in {"0", "1"}:
                    row_errors.append(issue("INVALID_VALUE", "Expected 0 or 1", ordinal, "evidence_verified"))
                if "handover_status" in raw and raw["handover_status"] not in {"Completed", "Pending"}:
                    row_errors.append(issue("INVALID_VALUE", "Expected Completed or Pending", ordinal, "handover_status"))
                row.facts.update(approved_rupees=row.approved_rupees, spent_rupees=row.spent_rupees)
            errors.extend(row_errors)
            if row is not None:
                rows.append(row)
    except csv.Error:
        ordinal += 1
        errors.append(issue("MALFORMED_CSV", "Malformed CSV data record", ordinal))
    if ordinal == 0:
        errors.append(issue("EMPTY_REGISTER", "CSV contains no data rows"))
    errors.extend(cross_row_errors(rows, mapping.financial_scope))
    return rows, ordinal, errors


def normalize_row(ordinal, raw, canonical):
    errors, values = [], {}
    for field, original in canonical.items():
        value = original.strip()
        try:
            if not value:
                raise ValueError("Required value is missing")
            if field in {"project_id", "milestone_id"}:
                if len(value) > 120 or any(ord(character) < 32 or ord(character) == 127 for character in original):
                    raise ValueError("Identifier exceeds 120 characters or contains control characters")
            elif field in {"due_date", "last_updated"}:
                value = source_date(value)
            elif field == "status":
                value = RegisterStatus(value.upper())
            elif field in {"approved_lakh", "spent_lakh"}:
                value = rupees(value)
            elif field == "owner_role" and any(ord(character) < 32 or ord(character) == 127 for character in original):
                raise ValueError("Owner role contains control characters")
            values[field] = value
        except ValueError as exc:
            message = "Use GREEN, AMBER, RED or UNKNOWN" if field == "status" else str(exc)
            if field in {"due_date", "last_updated"}:
                message = "Use a valid ISO calendar date (YYYY-MM-DD)"
            errors.append(issue("INVALID_VALUE", message, ordinal, field))
    if errors:
        return None, errors
    name = values["project_name"].removesuffix(" | Synthetic data - fictional records").strip()
    if not name:
        return None, [issue("INVALID_VALUE", "A display name is required", ordinal, "project_name")]
    project = ProjectCreate(external_id=values["project_id"], name=name, district=values["district"])
    MilestoneCreate(external_id=values["milestone_id"], project_id=1)
    facts = dict(original_description=canonical["milestone"], normalized_description=values["milestone"],
                 planned_due_date=values["due_date"], source_effective_date=values["last_updated"],
                 register_status=values["status"], owner_role=values["owner_role"])
    return RegisterRow(ordinal, raw, project, values["milestone_id"], facts,
                       values["approved_lakh"], values["spent_lakh"]), []


def cross_row_errors(rows, financial_scope="project_total"):
    issues, projects, scopes, snapshots = [], {}, {}, {}
    for row in rows:
        project = row.project.external_id
        prior = projects.setdefault(project, row)
        if prior.project != row.project:
            issues.append(issue("PROJECT_CONFLICT", "Name or district conflicts with an earlier project row",
                                row.ordinal, "project_id"))
        if financial_scope == "project_total" and (prior.approved_rupees, prior.spent_rupees) != (row.approved_rupees, row.spent_rupees):
            issues.append(issue("FINANCIAL_CONFLICT", "Project financial totals differ across the file",
                                row.ordinal, "approved_lakh"))
        if scopes.setdefault(row.milestone_id, project) != project:
            issues.append(issue("MILESTONE_SCOPE_CONFLICT", "Milestone belongs to more than one project",
                                row.ordinal, "milestone_id"))
        first = snapshots.setdefault((row.milestone_id, row.effective), row)
        different_status = financial_scope == "milestone_allocated" and any(
            first.raw.get(field) != row.raw.get(field) for field in V2_STATUS_FIELDS)
        if first.facts != row.facts or different_status:
            issues.append(issue("SNAPSHOT_CONFLICT", "Milestone records disagree at the same source date",
                                row.ordinal, "milestone_id"))
    return issues
