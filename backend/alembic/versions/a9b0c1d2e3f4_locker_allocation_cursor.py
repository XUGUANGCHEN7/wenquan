"""Persist independent round-robin allocation positions for locker zones."""
from alembic import op
import sqlalchemy as sa

revision = "a9b0c1d2e3f4"
down_revision = "f8a9b0c1d2e3"
branch_labels = None
depends_on = None


def upgrade():
    if "locker_allocation_cursors" not in sa.inspect(op.get_bind()).get_table_names():
        op.create_table(
            "locker_allocation_cursors",
            sa.Column("zone", sa.String(16), primary_key=True),
            sa.Column("last_number", sa.String(24), nullable=False),
        )


def downgrade():
    op.drop_table("locker_allocation_cursors")
