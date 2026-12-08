"""Archive dated milestone decisions and project financial evaluations."""
from alembic import op
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("monitoring_evaluations",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("scope", sa.String(80), nullable=False),
        sa.Column("review_date", sa.Date(), nullable=False),
        sa.Column("rule_version", sa.String(80), nullable=False),
        sa.Column("result", sa.JSON(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(), nullable=False))
    op.create_index("ix_monitoring_evaluation_context", "monitoring_evaluations", ["scope", "review_date", "rule_version"])
    for action in ("UPDATE", "DELETE"):
        op.execute(f"""CREATE TRIGGER monitoring_evaluations_no_{action.lower()}
            BEFORE {action} ON monitoring_evaluations
            BEGIN SELECT RAISE(ABORT, 'immutable evaluation'); END""")


def downgrade():
    op.drop_table("monitoring_evaluations")

