"""Persist per-merchant menu order while retaining the previous display order."""
from alembic import op
import sqlalchemy as sa

revision = "d0e1f2a3b4c5"
down_revision = "c9d0e1f2a3b4"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("menu_items") or "sort_order" in {
        column["name"] for column in inspector.get_columns("menu_items")
    }:
        return
    with op.batch_alter_table("menu_items") as batch:
        batch.add_column(sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"))
    table = sa.table("menu_items", sa.column("id"), sa.column("merchant_id"),
                     sa.column("category"), sa.column("name"), sa.column("sort_order"))
    connection = op.get_bind()
    rows = connection.execute(sa.select(table.c.id, table.c.merchant_id).order_by(
        table.c.merchant_id, table.c.category, table.c.name, table.c.id)).all()
    positions = {}
    for item_id, merchant_id in rows:
        position = positions.get(merchant_id, 0)
        connection.execute(table.update().where(table.c.id == item_id).values(sort_order=position))
        positions[merchant_id] = position + 1


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("menu_items") and "sort_order" in {
        column["name"] for column in inspector.get_columns("menu_items")
    }:
        with op.batch_alter_table("menu_items") as batch:
            batch.drop_column("sort_order")
