"""Keep customer remarks on private room and public restaurant orders."""
from alembic import op
import sqlalchemy as sa

revision = "d1e2f3a4b5c6"
down_revision = "c7d8e9f0a1b2"
branch_labels = None
depends_on = None


def upgrade():
    # Development databases may already have the column from create_all().
    columns = sa.inspect(op.get_bind()).get_columns("food_orders")
    if not any(column["name"] == "remark" for column in columns):
        op.add_column("food_orders", sa.Column("remark", sa.String(60), nullable=True))


def downgrade():
    op.drop_column("food_orders", "remark")
