"""Save an independent contact phone for each private-room booking."""
from alembic import op
import sqlalchemy as sa

revision = "a3b4c5d6e7f8"
down_revision = "f2a3b4c5d6e7"
branch_labels = None
depends_on = None


def upgrade():
    inspector = sa.inspect(op.get_bind())
    if "contact_phone" not in {column["name"] for column in inspector.get_columns("private_bookings")}:
        op.add_column("private_bookings", sa.Column("contact_phone", sa.String(24), nullable=True))


def downgrade():
    with op.batch_alter_table("private_bookings") as batch:
        batch.drop_column("contact_phone")
