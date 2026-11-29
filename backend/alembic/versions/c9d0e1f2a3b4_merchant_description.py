"""Persist editable merchant subtitles, preserving catalog defaults for old rows."""
from alembic import op
import sqlalchemy as sa

revision = "c9d0e1f2a3b4"
down_revision = "b8c9d0e1f2a3"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("merchants") and "description" not in {
        column["name"] for column in inspector.get_columns("merchants")
    }:
        with op.batch_alter_table("merchants") as batch:
            batch.add_column(sa.Column("description", sa.String(100), nullable=True))


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("merchants") and "description" in {
        column["name"] for column in inspector.get_columns("merchants")
    }:
        with op.batch_alter_table("merchants") as batch:
            batch.drop_column("description")
