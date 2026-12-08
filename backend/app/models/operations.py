"""Relational ownership, case timelines and Telegram outbox for the scoped demo."""

from datetime import date, datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.records import Base
from app.models.types import UTCDateTime, utc_now


class Officer(Base):
    __tablename__ = "officers"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    token_digest: Mapped[str] = mapped_column(String(64), unique=True)
    active: Mapped[bool] = mapped_column(default=True)
    role: Mapped[str] = mapped_column(default="officer")
    language: Mapped[str] = mapped_column(default="en")
    telegram_chat: Mapped[str | None] = mapped_column(unique=True)


class Assignment(Base):
    __tablename__ = "officer_assignments"
    __table_args__ = (CheckConstraint("level IN ('project','city','district','state')", name="level"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    officer_id: Mapped[str] = mapped_column(ForeignKey("officers.id"), index=True)
    level: Mapped[str]
    jurisdiction: Mapped[str]
    category: Mapped[str] = mapped_column(default="*")
    active: Mapped[bool] = mapped_column(default=True)


class ProjectCity(Base):
    __tablename__ = "project_cities"
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), primary_key=True)
    city: Mapped[str] = mapped_column(index=True)
    source: Mapped[str]


class Case(Base):
    __tablename__ = "operational_cases"
    id: Mapped[int] = mapped_column(primary_key=True)
    condition: Mapped[str] = mapped_column(unique=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"), index=True)
    milestone_id: Mapped[int | None] = mapped_column(ForeignKey("milestones.id"))
    category: Mapped[str]


class CaseEvent(Base):
    __tablename__ = "case_events"
    __table_args__ = (Index("ix_case_timeline", "case_id", "effective", "id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    case_id: Mapped[int] = mapped_column(ForeignKey("operational_cases.id"))
    kind: Mapped[str]
    effective: Mapped[date]
    recorded: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
    actor: Mapped[str]
    # Each event freezes the resulting state and its supporting decision.
    state: Mapped[str]
    recipient: Mapped[str | None] = mapped_column(ForeignKey("officers.id"))
    facts: Mapped[dict] = mapped_column(JSON)


class DraftOwner(Base):
    __tablename__ = "officer_drafts"
    draft_id: Mapped[str] = mapped_column(ForeignKey("field_drafts.id"), primary_key=True)
    officer_id: Mapped[str] = mapped_column(ForeignKey("officers.id"))
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id"))
    revision: Mapped[int] = mapped_column(default=1)
    fields: Mapped[dict] = mapped_column(JSON)
    case_id: Mapped[int | None] = mapped_column(ForeignKey("operational_cases.id"))


class Delivery(Base):
    __tablename__ = "telegram_deliveries"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(unique=True)
    officer_id: Mapped[str] = mapped_column(ForeignKey("officers.id"))
    chat: Mapped[str]
    text: Mapped[str]
    status: Mapped[str] = mapped_column(default="PENDING", index=True)
    attempts: Mapped[int] = mapped_column(default=0)
    due: Mapped[datetime] = mapped_column(UTCDateTime, default=utc_now)
