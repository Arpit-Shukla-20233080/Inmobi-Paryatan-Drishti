"""Optional exact rupee allocations on immutable milestone snapshots."""
from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = depends_on = None


def upgrade():
    for field in ("approved_rupees", "spent_rupees"):
        op.add_column("milestone_register_snapshots", sa.Column(field, sa.BigInteger(), nullable=True))


def downgrade():
    for field in ("spent_rupees", "approved_rupees"):
        op.drop_column("milestone_register_snapshots", field)
