from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from hashlib import sha256
import json

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.models.records import AlertEvidence, Blocker, BlockerEvent, EventEvidence, MilestoneSnapshot, RiskAlert, SourceImport
from app.models.types import AlertState, AssociationStatus, BlockerClassification, ProcessingStatus, RiskClassification, ValidationStatus
from app.repositories.evidence import add, require, scoped_evidence
from app.schemas.persistence import BlockerCreate, BlockerEventCreate, RiskAlertCreate, RiskFilter

TRANSITIONS = {BlockerClassification.OPEN, BlockerClassification.RESOLVED}
HANDOVER = {RiskClassification.HIDDEN_HANDOVER_RISK, RiskClassification.OTHER_HANDOVER_RISK}


@dataclass(frozen=True)
class BlockerHistory:
    events: tuple[BlockerEvent, ...]
    conflicting_event_ids: frozenset[int]


class BlockerRepository:
    def __init__(self, session: Session):
        self.session = session

    def create(self, data: BlockerCreate) -> Blocker:
        return add(self.session, Blocker, data.model_dump())

    def record_event(self, data: BlockerEventCreate) -> BlockerEvent:
        verified = data.association_status == AssociationStatus.VERIFIED
        evidence_ids = {data.source_evidence_id, *(link.evidence_id for link in data.evidence)}
        for evidence_id in evidence_ids:
            scoped_evidence(
                self.session, evidence_id, data.project_id if verified else None,
                data.milestone_id if verified else None, verified=verified,
            )
        row = BlockerEvent(**data.model_dump(exclude={"evidence"}))
        row.evidence_links = [EventEvidence(**link.model_dump()) for link in data.evidence]
        self.session.add(row)
        self.session.flush()
        return row

    def events_for_milestone(
        self, project_id: int, milestone_id: int, *, as_of: date | None = None
    ) -> BlockerHistory:
        query = select(BlockerEvent).filter_by(project_id=project_id, milestone_id=milestone_id)
        if as_of is not None:
            query = query.where(BlockerEvent.source_effective_date <= as_of)
        rows = self.session.scalars(query.options(
            selectinload(BlockerEvent.source_evidence),
            selectinload(BlockerEvent.evidence_links).selectinload(EventEvidence.evidence),
        ).order_by(BlockerEvent.source_effective_date.asc().nulls_last(), BlockerEvent.id))
        events = tuple(row for row in rows if as_of is None or all(
            source.source_date is None or source.source_date <= as_of
            for source in (row.source_evidence, *(link.evidence for link in row.evidence_links))
        ))
        by_day = {}
        for row in events:
            if (
                row.blocker_id is not None and row.source_effective_date is not None
                and row.association_status == AssociationStatus.VERIFIED
                and row.validation_status == ValidationStatus.VERIFIED and row.classification in TRANSITIONS
            ):
                same_day = by_day.setdefault((row.blocker_id, row.source_effective_date), [])
                same_day.append(row)
        conflicts = frozenset(
            row.id for group in by_day.values() if len({value.classification for value in group}) > 1
            for row in group
        )
        return BlockerHistory(events, conflicts)


class RiskRepository:
    def __init__(self, session: Session):
        self.session = session

    def store(self, data: RiskAlertCreate) -> RiskAlert:
        if data.register_snapshot_id is not None:
            snapshot = require(self.session, MilestoneSnapshot, data.register_snapshot_id)
            source_import = require(self.session, SourceImport, snapshot.import_id)
            if (
                snapshot.milestone_id != data.milestone_id or snapshot.source_effective_date > data.review_date
                or source_import.status != ProcessingStatus.SUCCEEDED
            ):
                raise ValueError("Register snapshot is outside the alert scope or review date")
        if data.blocker_id is not None:
            blocker = require(self.session, Blocker, data.blocker_id)
            if (blocker.project_id, blocker.milestone_id) != (data.project_id, data.milestone_id):
                raise ValueError("Blocker is outside the alert scope")
        for ref in data.evidence:
            scoped_evidence(
                self.session, ref.evidence_id, data.project_id, data.milestone_id,
                verified=data.classification != RiskClassification.UNVERIFIED_EVIDENCE, as_of=data.review_date,
            )
        family = "HANDOVER" if data.classification in HANDOVER else data.classification.value
        key = sha256(json.dumps([
            data.project_id, data.milestone_id, data.blocker_id, family, data.review_date.isoformat(), data.rule_version,
        ]).encode()).hexdigest()
        latest = self.session.scalar(select(RiskAlert).filter_by(context_key=key).order_by(RiskAlert.revision.desc()).limit(1))
        fields = data.model_dump(exclude={"evidence"})
        if latest is not None and latest.state == AlertState.ACTIVE:
            stored = {(link.evidence_id, link.role, link.excerpt) for link in latest.evidence_links}
            incoming = {(ref.evidence_id, ref.role, ref.excerpt) for ref in data.evidence}
            if stored == incoming and all(getattr(latest, field) == value for field, value in fields.items()):
                return latest
            latest.state = AlertState.SUPERSEDED
            self.session.flush()
        alert = RiskAlert(
            **fields, context_key=key, revision=1 if latest is None else latest.revision + 1, state=AlertState.ACTIVE,
        )
        alert.evidence_links = [AlertEvidence(**ref.model_dump()) for ref in data.evidence]
        self.session.add(alert)
        self.session.flush()
        return alert

    def get(self, alert_id: int) -> RiskAlert | None:
        return self.session.get(RiskAlert, alert_id)

    def list(self, filters: RiskFilter) -> list[RiskAlert]:
        query = select(RiskAlert)
        for key in ("review_date", "classification", "project_id", "state"):
            value = getattr(filters, key)
            if value is not None:
                query = query.where(getattr(RiskAlert, key) == value)
        return list(self.session.scalars(query.order_by(RiskAlert.review_date.desc(), RiskAlert.id)
                                         .limit(filters.limit).offset(filters.offset)))

    def evidence(self, alert_id: int) -> list[AlertEvidence]:
        return list(self.session.scalars(select(AlertEvidence).filter_by(alert_id=alert_id)
                                         .order_by(AlertEvidence.evidence_id, AlertEvidence.role)))
