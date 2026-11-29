"""Support public restaurant dining orders without room binding."""
from alembic import op
import sqlalchemy as sa

revision = "a7b8c9d0e1f2"
down_revision = "f4a5b6c7d8e9"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("food_orders"):
        return
    existing = {column["name"] for column in inspector.get_columns("food_orders")}
    with op.batch_alter_table("food_orders") as batch:
        batch.alter_column("room_use_id", existing_type=sa.String(64), nullable=True)
        batch.alter_column("room_id", existing_type=sa.String(64), nullable=True)
        if "dining_scene" not in existing:
            batch.add_column(sa.Column("dining_scene", sa.String(24), nullable=False,
                                       server_default="PRIVATE_ROOM"))
        if "fulfillment_target" not in existing:
            batch.add_column(sa.Column("fulfillment_target", sa.String(120), nullable=True))


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("food_orders"):
        return
    existing = {column["name"] for column in inspector.get_columns("food_orders")}
    with op.batch_alter_table("food_orders") as batch:
        if "fulfillment_target" in existing:
            batch.drop_column("fulfillment_target")
        if "dining_scene" in existing:
            batch.drop_column("dining_scene")
        batch.alter_column("room_id", existing_type=sa.String(64), nullable=False)
        batch.alter_column("room_use_id", existing_type=sa.String(64), nullable=False)
