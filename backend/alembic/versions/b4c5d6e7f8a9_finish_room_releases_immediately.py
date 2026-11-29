"""Release rooms already ended under the former cleaning workflow.

Only completed bookings are included; active use, maintenance blocks and
unrelated reservations remain unchanged. Audit records preserve the transition.
"""
from datetime import UTC, datetime
from uuid import uuid4

from alembic import op
import sqlalchemy as sa

revision = "b4c5d6e7f8a9"
down_revision = "a3b4c5d6e7f8"
branch_labels = None
depends_on = None


def upgrade():
    connection = op.get_bind()
    uses = sa.table("room_uses", sa.column("id", sa.String), sa.column("booking_id", sa.String),
                    sa.column("status", sa.String))
    bookings = sa.table("private_bookings", sa.column("id", sa.String), sa.column("status", sa.String))
    events = sa.table("audit_events", sa.column("id", sa.String), sa.column("actor", sa.String),
                      sa.column("action", sa.String), sa.column("entity_type", sa.String),
                      sa.column("entity_id", sa.String), sa.column("before_status", sa.String),
                      sa.column("after_status", sa.String), sa.column("reason", sa.Text),
                      sa.column("request_id", sa.String), sa.column("created_at", sa.DateTime))
    ended = connection.execute(sa.select(uses.c.id, uses.c.status).join(
        bookings, bookings.c.id == uses.c.booking_id).where(
        uses.c.status.in_(["PENDING_CLEANING", "CLEANING"]), bookings.c.status == "COMPLETED")).all()
    for use_id, before in ended:
        connection.execute(uses.update().where(uses.c.id == use_id).values(status="COMPLETED"))
        connection.execute(events.insert().values(
            id=f"aud_{uuid4().hex}", actor="system", action="ROOM_USE_RELEASED_POLICY_UPDATE",
            entity_type="room_use", entity_id=use_id, before_status=before, after_status="COMPLETED",
            reason="2026-11-29 规则调整：结束使用后直接释放房间；补释放旧流程中已结束的房间",
            request_id=f"release-{revision}", created_at=datetime.now(UTC).replace(tzinfo=None)))


def downgrade():
    # A finished stay must not occupy a room again: it may already have a new guest.
    # Historical status recovery requires the pre-upgrade database backup.
    pass
