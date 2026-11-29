"""Persist merchant storefront image URLs."""
from alembic import op
import sqlalchemy as sa

revision = "b8c9d0e1f2a3"
down_revision = "a7b8c9d0e1f2"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("merchants"):
        return
    if "image_url" in {column["name"] for column in inspector.get_columns("merchants")}:
        return
    with op.batch_alter_table("merchants") as batch:
        batch.add_column(sa.Column("image_url", sa.String(500), nullable=True))


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("merchants"):
        return
    if "image_url" not in {column["name"] for column in inspector.get_columns("merchants")}:
        return
    with op.batch_alter_table("merchants") as batch:
        batch.drop_column("image_url")
