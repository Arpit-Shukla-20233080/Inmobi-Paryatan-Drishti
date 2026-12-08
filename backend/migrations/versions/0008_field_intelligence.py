"""Extend immutable source variants and store intake drafts and channel receipts."""
from alembic import op
import sqlalchemy as sa

revision = "0008"
down_revision = "0007"
branch_labels = depends_on = None


def source_constraints(extended):
    db = op.get_bind()
    # Preserve original guards on the rebuilt tables and referencing tables.
    triggers = db.exec_driver_sql("SELECT name, sql FROM sqlite_master WHERE type='trigger' ORDER BY name").all()
    db.exec_driver_sql("PRAGMA defer_foreign_keys=ON")
    for name, _ in triggers:
        db.exec_driver_sql('DROP TRIGGER "' + name.replace('"','""') + '"')
    variants = "document_type IN ('REGISTER_CSV','INSPECTION_PDF'" + (",'FIELD_REPORT')" if extended else ")")
    flat = "document_type IN ('REGISTER_CSV','FIELD_REPORT')" if extended else "document_type='REGISTER_CSV'"
    with op.batch_alter_table("source_documents") as batch:
        for name in ("document_type","page_count_by_type"):
            batch.drop_constraint(op.f("ck_source_documents_"+name), type_="check")
        batch.create_check_constraint(op.f("ck_source_documents_document_type"), variants)
        batch.create_check_constraint(op.f("ck_source_documents_page_count_by_type"),
            f"({flat} AND page_count IS NULL) OR "
            "(document_type='INSPECTION_PDF' AND (page_count IS NULL OR page_count>=1))")
    with op.batch_alter_table("source_evidence") as batch:
        for name in ("document_type","evidence_type","type_and_payload"):
            batch.drop_constraint(op.f("ck_source_evidence_"+name), type_="check")
        batch.create_check_constraint(op.f("ck_source_evidence_document_type"), variants)
        batch.alter_column("evidence_type", type_=sa.String(10 if extended else 8))
        batch.create_check_constraint(op.f("ck_source_evidence_evidence_type"),
            "evidence_type IN ('CSV_ROW','PDF_PAGE'" + (",'FIELD_TEXT')" if extended else ")"))
        batch.create_check_constraint(op.f("ck_source_evidence_type_and_payload"),
            "(document_type='REGISTER_CSV' AND evidence_type='CSV_ROW' AND row_values IS NOT NULL AND page_text IS NULL) OR "
            "(document_type='INSPECTION_PDF' AND evidence_type='PDF_PAGE' AND row_values IS NULL AND page_text IS NOT NULL)" +
            (" OR (document_type='FIELD_REPORT' AND evidence_type='FIELD_TEXT' AND ordinal=1 AND row_values IS NULL AND page_text IS NOT NULL)" if extended else ""))
    for _, sql in triggers:
        db.exec_driver_sql(sql)
    if db.exec_driver_sql("PRAGMA foreign_key_check").first():
        raise RuntimeError("Field evidence migration broke an existing relationship")
    db.exec_driver_sql("PRAGMA defer_foreign_keys=OFF")


def upgrade():
    source_constraints(True)
    op.create_table("field_drafts",sa.Column("id",sa.String(40),primary_key=True),sa.Column("review_date",sa.Date(),nullable=False),
        sa.Column("request",sa.JSON(),nullable=False),sa.Column("draft",sa.JSON(),nullable=False),sa.Column("filing",sa.JSON()))
    op.create_table("channel_events",sa.Column("id",sa.String(40),primary_key=True),sa.Column("channel",sa.String(12),nullable=False),
        sa.Column("simulated",sa.Boolean(),nullable=False),sa.Column("external_event_id",sa.String(120)),
        sa.Column("received_at",sa.DateTime(),nullable=False),sa.Column("review_date",sa.Date(),nullable=False),
        sa.Column("reply",sa.JSON(),nullable=False),sa.Column("feed_item",sa.JSON()),
        sa.Column("draft_id",sa.String(40),sa.ForeignKey("field_drafts.id")),sa.UniqueConstraint("channel","simulated","external_event_id"))


def downgrade():
    db = op.get_bind()
    if any(db.exec_driver_sql("SELECT 1 FROM "+table+" LIMIT 1").first() for table in ("field_drafts","channel_events")):
        raise RuntimeError("Existing intelligence records require schema 0008")
    source_constraints(False)
    op.drop_table("channel_events")
    op.drop_table("field_drafts")
