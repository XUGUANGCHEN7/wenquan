import os
from pathlib import Path
import subprocess
import sys

from sqlalchemy import select

from test_dining import activate_room


def test_upgrade_releases_ended_legacy_uses_but_keeps_active_uses(client, db):
    from app.modules.payments.models import AuditEvent
    from app.modules.rooms.models import PrivateBooking, RoomUse

    ended_booking, pending = activate_room(db, "member-demo")
    ended_booking.status = "COMPLETED"
    pending.status = "PENDING_CLEANING"
    other_booking, cleaning = activate_room(db, "member-demo")
    other_booking.status = "COMPLETED"
    cleaning.status = "CLEANING"
    _, active = activate_room(db, "member-demo")
    ids = [pending.id, cleaning.id, active.id]
    db.commit()
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, "DATABASE_URL": db.bind.url.render_as_string(hide_password=False)}
    for command, target in [("stamp", "a3b4c5d6e7f8"), ("upgrade", "b4c5d6e7f8a9"), ("upgrade", "b4c5d6e7f8a9")]:
        result = subprocess.run([sys.executable, "-m", "alembic", command, target], cwd=root,
                                env=env, capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
    db.expire_all()
    assert [db.get(RoomUse, use_id).status for use_id in ids] == ["COMPLETED", "COMPLETED", "ACTIVE"]
    assert db.get(PrivateBooking, ended_booking.id).status == "COMPLETED"
    events = db.scalars(select(AuditEvent).where(AuditEvent.action == "ROOM_USE_RELEASED_POLICY_UPDATE")).all()
    assert {event.entity_id for event in events} == set(ids[:2])
    assert {event.before_status for event in events} == {"PENDING_CLEANING", "CLEANING"}
