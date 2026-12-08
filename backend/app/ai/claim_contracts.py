"""Phase 13 release diagnostics. Decisions never contain rejected prose."""
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field


class Kind(StrEnum):
    SOURCE = "SOURCE_FACT"
    NUMBER = "NUMERICAL_FACT"
    DATE = "DATE_FACT"
    REGISTER = "REGISTER_STATUS"
    RISK = "RISK_DECISION"
    STATE = "BLOCKER_STATE"
    EVENT = "HISTORICAL_EVENT"
    QUOTE = "QUOTATION"
    CALCULATION = "DERIVED_CALCULATION"
    MISSING = "MISSING_INFORMATION"
    ACTION = "RECOMMENDATION"


class Outcome(StrEnum):
    OK = "SUPPORTED"
    UNSUPPORTED = "UNSUPPORTED"
    CONTRADICTED = "CONTRADICTED"
    INSUFFICIENT = "INSUFFICIENT_EVIDENCE"
    CITATION = "INVALID_CITATION"
    SCOPE = "SCOPE_MISMATCH"
    TIME = "TEMPORAL_MISMATCH"
    VALUE = "VALUE_MISMATCH"
    REVIEW = "NEEDS_REVIEW"


class Decision(BaseModel):
    claim_id: str
    outcome: Outcome
    method: str
    reason: str
    citation_ids: list[str] = Field(default_factory=list)


class ValidationReport(BaseModel):
    request_id: str
    validation_policy_version: Literal["local-evidence/1"] = "local-evidence/1"
    validation_status: Literal["PASSED","FILTERED","ABSTAINED"] = "PASSED"
    total_claims: int = 0
    supported_claims: int = 0
    unsupported_claims: int = 0
    contradicted_claims: int = 0
    unresolved_claims: int = 0
    validated_citation_count: int = 0
    rejected_citation_count: int = 0
    scope_validation_result: str = "NOT_APPLICABLE"
    chronology_validation_result: str = "NOT_APPLICABLE"
    coverage_status: list[str] = Field(default_factory=list)
    correction_attempted: bool = False
    fallback_used: bool = False
    abstention_reason: str | None = None
    validation_duration_ms: float = 0
    additional_mcp_calls: Literal[0] = 0
    additional_model_calls: Literal[0] = 0
    decisions: list[Decision] = Field(default_factory=list)
