"""Reserve ticket contact phone and support manually managed zoned lockers."""
from alembic import op
import sqlalchemy as sa
revision = "e7f8a9b0c1d2"
down_revision = "d6e7f8a9b0c1"
branch_labels = None
depends_on = None

def upgrade():
    if "contact_phone" not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("ticket_batches")} :
        op.add_column("ticket_batches", sa.Column("contact_phone", sa.String(11), nullable=True))
    if "zone" not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("lockers")} :
        op.add_column("lockers", sa.Column("zone", sa.String(16), server_default="UNASSIGNED", nullable=False))
    if "manual_locker_uses" in sa.inspect(op.get_bind()).get_table_names(): return
    op.create_table("manual_locker_uses", sa.Column("id",sa.String(64),primary_key=True),
        sa.Column("locker_id",sa.String(64),sa.ForeignKey("lockers.id"),nullable=False,index=True),
        sa.Column("ticket_id",sa.String(64),sa.ForeignKey("tickets.id"),nullable=False,unique=True),
        sa.Column("status",sa.String(16),nullable=False),sa.Column("started_at",sa.DateTime(),nullable=False),
        sa.Column("ended_at",sa.DateTime(),nullable=True))

def downgrade():
    op.drop_table("manual_locker_uses")
    with op.batch_alter_table("lockers") as batch: batch.drop_column("zone")
    with op.batch_alter_table("ticket_batches") as batch: batch.drop_column("contact_phone")
