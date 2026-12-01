"""Keep withdrawn private rooms and their historical references."""
from alembic import op
import sqlalchemy as sa

revision = "c7d8e9f0a1b2"
down_revision = "b0c1d2e3f4a5"
branch_labels = None
depends_on = None


def upgrade():
    if "in_inventory" not in {col["name"] for col in sa.inspect(op.get_bind()).get_columns("rooms")}:
        op.add_column("rooms", sa.Column("in_inventory", sa.Boolean(), nullable=False, server_default=sa.true()))


def downgrade():
    op.drop_column("rooms", "in_inventory")
