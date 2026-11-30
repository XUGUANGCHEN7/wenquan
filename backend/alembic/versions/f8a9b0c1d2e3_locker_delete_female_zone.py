"""Retire lockers without losing history, move existing unassigned lockers to female zone."""
from datetime import UTC,datetime
from uuid import uuid4
from alembic import op
import sqlalchemy as sa
revision="f8a9b0c1d2e3"
down_revision="e7f8a9b0c1d2"
branch_labels=None
depends_on=None

def upgrade():
    bind=op.get_bind()
    if "active" not in {c["name"] for c in sa.inspect(bind).get_columns("lockers")}:
        op.add_column("lockers",sa.Column("active",sa.Boolean(),nullable=False,server_default=sa.true()))
    with op.batch_alter_table("lockers") as batch:
        batch.alter_column("zone",existing_type=sa.String(16),existing_nullable=False,server_default="FEMALE")
    rows=bind.execute(sa.text("SELECT id FROM lockers WHERE zone = 'UNASSIGNED'")).all()
    for row in rows:
        bind.execute(sa.text("UPDATE lockers SET zone='FEMALE' WHERE id=:id"),{"id":row.id})
        bind.execute(sa.text("INSERT INTO audit_events (id,actor,action,entity_type,entity_id,before_status,after_status,reason,request_id,created_at) VALUES (:id,'system','LOCKER_ZONE_CHANGED','locker',:locker,'UNASSIGNED','FEMALE',:reason,:request,:now)"),
            {"id":f"aud_{uuid4().hex}","locker":row.id,"reason":"用户要求未分区柜号全部划入女柜区","request":revision,"now":datetime.now(UTC).replace(tzinfo=None)})

def downgrade():
    with op.batch_alter_table("lockers") as batch:
        batch.drop_column("active")
        batch.alter_column("zone",existing_type=sa.String(16),existing_nullable=False,server_default="UNASSIGNED")
