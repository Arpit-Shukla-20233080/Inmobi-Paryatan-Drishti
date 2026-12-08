"""Agent governance actions and verification tasks tables."""
from alembic import op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "agent_actions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("action_key", sa.String(160), nullable=False),
        sa.Column("action_type", sa.String(40), nullable=False),
        sa.Column("status", sa.String(30), nullable=False, server_default="PENDING_APPROVAL"),
        sa.Column("trigger_source", sa.String(40), nullable=False, server_default="COPILOT"),
        sa.Column("project_id", sa.String(120), nullable=True),
        sa.Column("milestone_id", sa.String(120), nullable=True),
        sa.Column("district", sa.String(120), nullable=True),
        sa.Column("owner_role", sa.Text(), nullable=True),
        sa.Column("review_date", sa.Date(), nullable=False),
        sa.Column("priority", sa.String(20), nullable=False, server_default="HIGH"),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("result_data", sa.JSON(), nullable=False),
        sa.Column("evidence_ids", sa.JSON(), nullable=False),
        sa.Column("created_by_model", sa.String(160), nullable=False, server_default="agent"),
        sa.Column("approved_by", sa.String(120), nullable=True),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("data_revision", sa.String(120), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("decided_at", sa.DateTime(), nullable=True),
        sa.UniqueConstraint("action_key", name="uq_agent_actions_action_key"),
    )
    op.create_index("ix_agent_actions_action_type", "agent_actions", ["action_type"])
    op.create_index("ix_agent_actions_status", "agent_actions", ["status"])
    op.create_index("ix_agent_actions_project_id", "agent_actions", ["project_id"])
    op.create_index("ix_agent_actions_district", "agent_actions", ["district"])

    op.create_table(
        "follow_up_tasks",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("task_key", sa.String(160), nullable=False),
        sa.Column("project_id", sa.String(120), nullable=False),
        sa.Column("milestone_id", sa.String(120), nullable=True),
        sa.Column("district", sa.String(120), nullable=True),
        sa.Column("owner_role", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("priority", sa.String(20), nullable=False, server_default="HIGH"),
        sa.Column("status", sa.String(30), nullable=False, server_default="OPEN"),
        sa.Column("source_action_id", sa.Integer(), sa.ForeignKey("agent_actions.id"), nullable=True),
        sa.Column("evidence_ids", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("task_key", name="uq_follow_up_tasks_task_key"),
    )
    op.create_index("ix_follow_up_tasks_project_id", "follow_up_tasks", ["project_id"])
    op.create_index("ix_follow_up_tasks_district", "follow_up_tasks", ["district"])
    op.create_index("ix_follow_up_tasks_status", "follow_up_tasks", ["status"])


def downgrade():
    op.drop_table("follow_up_tasks")
    op.drop_table("agent_actions")
