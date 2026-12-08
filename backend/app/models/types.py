from datetime import datetime, timezone
from enum import StrEnum

from sqlalchemy import DateTime, TypeDecorator


class UTCDateTime(TypeDecorator):
    """Serialize naive UTC in SQLite and restore timezone-aware UTC on read."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.utcoffset() is None:
            raise ValueError("An aware timestamp is required")
        return value.astimezone(timezone.utc).replace(tzinfo=None)

    def process_result_value(self, value, dialect):
        return value.replace(tzinfo=timezone.utc) if value is not None else None


def utc_now():
    return datetime.now(timezone.utc)


class DocumentType(StrEnum):
    REGISTER_CSV = "REGISTER_CSV"
    INSPECTION_PDF = "INSPECTION_PDF"
    FIELD_REPORT = "FIELD_REPORT"


class EvidenceType(StrEnum):
    CSV_ROW = "CSV_ROW"
    PDF_PAGE = "PDF_PAGE"
    FIELD_TEXT = "FIELD_TEXT"


class ProcessingStatus(StrEnum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    REJECTED = "REJECTED"
    DUPLICATE = "DUPLICATE"


class AssociationStatus(StrEnum):
    UNVERIFIED = "UNVERIFIED"
    AMBIGUOUS = "AMBIGUOUS"
    VERIFIED = "VERIFIED"


class ValidationStatus(StrEnum):
    PENDING = "PENDING"
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"


class RegisterStatus(StrEnum):
    GREEN = "GREEN"
    AMBER = "AMBER"
    RED = "RED"
    UNKNOWN = "UNKNOWN"


class BlockerClassification(StrEnum):
    OPEN = "OPEN"
    RESOLVED = "RESOLVED"
    POTENTIAL_CONCERN = "POTENTIAL_CONCERN"
    NO_BLOCKER = "NO_BLOCKER"
    UNKNOWN = "UNKNOWN"


class RiskClassification(StrEnum):
    HIDDEN_HANDOVER_RISK = "HIDDEN_HANDOVER_RISK"
    OTHER_HANDOVER_RISK = "OTHER_HANDOVER_RISK"
    FINANCIAL_ANOMALY = "FINANCIAL_ANOMALY"
    OVERDUE_MILESTONE = "OVERDUE_MILESTONE"
    UNVERIFIED_EVIDENCE = "UNVERIFIED_EVIDENCE"


class EvidenceRole(StrEnum):
    REGISTER_STATUS = "REGISTER_STATUS"
    DEADLINE = "DEADLINE"
    BLOCKER_OPEN = "BLOCKER_OPEN"
    BLOCKER_RESOLUTION = "BLOCKER_RESOLUTION"
    FINANCIAL_VALUE = "FINANCIAL_VALUE"
    RESPONSIBLE_OWNER = "RESPONSIBLE_OWNER"
    SUPPORTING_CONTEXT = "SUPPORTING_CONTEXT"


class AlertState(StrEnum):
    ACTIVE = "ACTIVE"
    SUPERSEDED = "SUPERSEDED"
    CLOSED = "CLOSED"


class ReportState(StrEnum):
    DRAFT = "DRAFT"
    APPROVED = "APPROVED"
    ARCHIVED = "ARCHIVED"
