"""Persist merchant order, initially retaining the existing dining catalog order."""
from alembic import op
import sqlalchemy as sa

revision = "e1f2a3b4c5d6"
down_revision = "d0e1f2a3b4c5"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if not inspector.has_table("merchants") or "sort_order" in {
        column["name"] for column in inspector.get_columns("merchants")
    }:
        return
    with op.batch_alter_table("merchants") as batch:
        batch.add_column(sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"))
    table = sa.table("merchants", sa.column("id"), sa.column("name"), sa.column("sort_order"))
    # Freeze the old public-list defaults here, independent of future catalog edits.
    catalog = ["merchant-laoli", "merchant-zhangji", "merchant-liuji",
               "merchant-dakou", "merchant-xiaochen", "merchant-tiantian"]
    ranking = {key: index for index, key in enumerate(catalog)}
    connection = op.get_bind()
    rows = connection.execute(sa.select(table.c.id, table.c.name).order_by(table.c.name, table.c.id)).all()
    rows.sort(key=lambda row: (ranking.get(row.id, len(ranking)), row.name, row.id))
    for position, row in enumerate(rows):
        connection.execute(table.update().where(table.c.id == row.id).values(sort_order=position))


def downgrade():
    inspector = sa.inspect(op.get_bind())
    if inspector.has_table("merchants") and "sort_order" in {
        column["name"] for column in inspector.get_columns("merchants")
    }:
        with op.batch_alter_table("merchants") as batch:
            batch.drop_column("sort_order")
