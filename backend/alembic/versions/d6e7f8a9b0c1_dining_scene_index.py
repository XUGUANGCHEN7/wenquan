"""Align the dining scene index with the application model."""
from alembic import op
import sqlalchemy as sa

revision = "d6e7f8a9b0c1"
down_revision = "c5d6e7f8a9b0"
branch_labels = None
depends_on = None

INDEX_NAME = "ix_food_orders_dining_scene"


def upgrade():
    indexes = sa.inspect(op.get_bind()).get_indexes("food_orders")
    # Development databases initialized with create_all already have this index.
    if not any(index["name"] == INDEX_NAME for index in indexes):
        op.create_index(INDEX_NAME, "food_orders", ["dining_scene"])


def downgrade():
    op.drop_index(INDEX_NAME, table_name="food_orders")
