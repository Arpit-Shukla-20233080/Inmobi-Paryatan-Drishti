"""Durable source processing jobs."""
from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "processing_jobs",
        sa.Column("id", sa.String(32), primary_key=True),
        sa.Column("fingerprint", sa.String(64), nullable=False, unique=True),
        sa.Column("job_type", sa.String(20), nullable=False),
        sa.Column("status", sa.String(30), nullable=False),
        sa.Column("review_date", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.Column("started_at", sa.DateTime()),
        sa.Column("completed_at", sa.DateTime()),
        sa.Column("attempted_count", sa.Integer(), nullable=False),
        sa.Column("current_stage", sa.String(20)),
        sa.Column("files", sa.JSON(), nullable=False),
        sa.Column("column_mapping", sa.JSON(), nullable=True),
        sa.Column("affected_project_ids", sa.JSON(), nullable=False),
        sa.Column("stage_results", sa.JSON(), nullable=False),
        sa.Column("error_code", sa.String(80)),
        sa.Column("retryable", sa.Boolean(), nullable=False),
        sa.Column("processing_version", sa.String(40), nullable=False),
    )
    op.create_index("ix_processing_jobs_status", "processing_jobs", ["status"])


def downgrade():
    op.drop_table("processing_jobs")
