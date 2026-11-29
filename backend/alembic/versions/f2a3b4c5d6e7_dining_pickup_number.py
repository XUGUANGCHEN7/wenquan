"""Persist pickup numbers and private-room utensil counts, including old orders."""
from alembic import op
import sqlalchemy as sa

revision = "f2a3b4c5d6e7"
down_revision = "e1f2a3b4c5d6"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("dining_pickup_numbers",
                    sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
                    sqlite_autoincrement=True)
    with op.batch_alter_table("food_orders") as batch:
        batch.add_column(sa.Column("pickup_number", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("utensils", sa.Integer(), nullable=True))
    orders = sa.table("food_orders", sa.column("id", sa.String()), sa.column("created_at", sa.DateTime()),
                      sa.column("dining_scene", sa.String()), sa.column("pickup_number", sa.Integer()))
    numbers = sa.table("dining_pickup_numbers", sa.column("id", sa.Integer()))
    connection = op.get_bind()
    # Freeze the historical assignment order; only committed orders keep a number.
    rows = connection.execute(sa.select(orders.c.id).order_by(orders.c.created_at, orders.c.id)).all()
    for number, row in enumerate(rows, start=1):
        connection.execute(numbers.insert().values(id=number))
        connection.execute(orders.update().where(orders.c.id == row.id).values(pickup_number=number))
    with op.batch_alter_table("food_orders") as batch:
        batch.alter_column("pickup_number", existing_type=sa.Integer(), nullable=False)
        batch.create_unique_constraint("uq_food_orders_pickup_number", ["pickup_number"])
        batch.create_foreign_key("fk_food_orders_pickup_number", "dining_pickup_numbers", ["pickup_number"], ["id"])


def downgrade():
    with op.batch_alter_table("food_orders") as batch:
        batch.drop_constraint("fk_food_orders_pickup_number", type_="foreignkey")
        batch.drop_constraint("uq_food_orders_pickup_number", type_="unique")
        batch.drop_column("pickup_number")
        batch.drop_column("utensils")
    op.drop_table("dining_pickup_numbers")
