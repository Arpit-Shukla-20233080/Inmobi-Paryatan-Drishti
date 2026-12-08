"""Preserve versioned, append-only canonical blocker associations."""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "blocker_reconciliations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("observation_id", sa.Integer(), sa.ForeignKey("blocker_events.id"), nullable=False),
        sa.Column("extraction_attempt_id", sa.Integer(), sa.ForeignKey("extraction_attempts.id"), nullable=False),
        sa.Column("blocker_id", sa.Integer(), sa.ForeignKey("blockers.id"), nullable=True),
        sa.Column("version", sa.String(80), nullable=False),
        sa.Column("status", sa.String(40), nullable=False),
        sa.Column("details", sa.JSON(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(), nullable=False),
    )
    op.create_index("ix_blocker_reconciliations_observation", "blocker_reconciliations",
                    ["observation_id", "extraction_attempt_id", "version"])
    op.create_index("ix_blocker_reconciliations_blocker_id", "blocker_reconciliations", ["blocker_id"])
    for action in ("UPDATE", "DELETE"):
        op.execute(f"""CREATE TRIGGER blocker_reconciliations_no_{action.lower()}
            BEFORE {action} ON blocker_reconciliations
            BEGIN SELECT RAISE(ABORT, 'immutable reconciliation decision'); END""")
    op.execute("""CREATE TRIGGER blocker_reconciliations_scope
        BEFORE INSERT ON blocker_reconciliations
        WHEN NOT EXISTS (
            SELECT 1 FROM blocker_events e JOIN extraction_attempts a ON a.evidence_id = e.source_evidence_id
            WHERE e.id = NEW.observation_id AND a.id = NEW.extraction_attempt_id
              AND EXISTS (SELECT 1 FROM json_each(a.result, '$.accepted') item
                          WHERE json_extract(item.value, '$.event_id') = e.id)
              AND ((NEW.status IN ('LINKED', 'CONFLICT') AND NEW.blocker_id IS NOT NULL
                    AND e.classification IN ('OPEN', 'RESOLVED')
                    AND EXISTS (SELECT 1 FROM blockers b WHERE b.id = NEW.blocker_id
                                AND b.project_id = e.project_id AND b.milestone_id = e.milestone_id))
                   OR (NEW.status IN ('NEEDS_REVIEW', 'CONTEXT_ONLY') AND NEW.blocker_id IS NULL))
        )
        BEGIN SELECT RAISE(ABORT, 'invalid reconciliation scope'); END""")


def downgrade():
    op.drop_table("blocker_reconciliations")

