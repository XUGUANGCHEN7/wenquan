from datetime import timedelta

from sqlalchemy import select

from test_dining import activate_room


def room_board(client, headers, room_id):
    return next(row for row in client.get("/api/v1/operations/rooms/board", headers=headers).json() if row["id"] == room_id)


def test_maintenance_has_no_date_range_and_blocks_assignment_until_cancelled(client, db, frontdesk_headers):
    from app.modules.common import utcnow
    from app.modules.rooms.service import RoomService
    path = "/api/v1/operations/rooms/room-03/maintenance"
    response = client.post(path, headers=frontdesk_headers, json={"enabled": True, "reason": "设备维修"})
    assert response.status_code == 200, response.text
    assert room_board(client, frontdesk_headers, "room-03")["status"] == "MAINTENANCE"
    booking, _ = RoomService.create_booking(db, member_id="member-demo", visit_date=utcnow().date(),
                                           slot_indices=[0], expected_arrival_at=utcnow())
    booking.status = "CONFIRMED"
    db.commit()
    assign = f"/api/v1/operations/rooms/bookings/{booking.id}/assign"
    payload = {"room_id": "room-03", "actual_start": utcnow().isoformat(), "reason": "选择03号房"}
    assert client.post(assign, headers=frontdesk_headers, json=payload).status_code == 409
    assert client.post(path, headers=frontdesk_headers, json={"enabled": False, "reason": "维修结束"}).status_code == 200
    assert room_board(client, frontdesk_headers, "room-03")["status"] == "FREE"
    assert client.post(assign, headers=frontdesk_headers, json=payload).status_code == 200


def test_cancelling_maintenance_preserves_current_guest_and_is_repeatable(client, db, admin_headers):
    from app.modules.payments.models import AuditEvent
    from app.modules.rooms.models import PrivateBooking, RoomUse
    booking, use = activate_room(db, "member-demo")
    db.commit()
    path = f"/api/v1/operations/rooms/{use.room_id}/maintenance"
    for enabled in [True, True, False, False]:
        assert client.post(path, headers=admin_headers, json={"enabled": enabled, "reason": "维修切换"}).status_code == 200
        row = room_board(client, admin_headers, use.room_id)
        assert row["status"] == ("MAINTENANCE" if enabled else "ACTIVE")
        assert row["room_use_id"] == use.id
    db.expire_all()
    assert db.get(RoomUse, use.id).status == "ACTIVE"
    assert db.get(PrivateBooking, booking.id).status == "IN_USE"
    events = db.scalars(select(AuditEvent).where(AuditEvent.entity_id == use.room_id,
        AuditEvent.action.in_(["ROOM_MAINTENANCE_STARTED", "ROOM_MAINTENANCE_CANCELLED"]))).all()
    assert len(events) == 2


def test_cancel_ends_legacy_manual_maintenance_without_removing_other_holds(client, db, frontdesk_headers):
    from app.modules.common import utcnow
    from app.modules.rooms.models import RoomBlock
    now = utcnow()
    for kind in ["MANUAL", "MAINTENANCE", "EXTENSION_HOLD"]:
        db.add(RoomBlock(id=kind, room_id="room-04", start_at=now - timedelta(hours=1),
                         end_at=now + timedelta(hours=1), kind=kind, reason="旧记录"))
    db.commit()
    response = client.post("/api/v1/operations/rooms/room-04/maintenance", headers=frontdesk_headers,
                           json={"enabled": False, "reason": "取消旧维修"})
    assert response.status_code == 200
    db.expire_all()
    assert db.get(RoomBlock, "MANUAL").end_at <= utcnow()
    assert db.get(RoomBlock, "MAINTENANCE").end_at <= utcnow()
    assert db.get(RoomBlock, "EXTENSION_HOLD").end_at == now + timedelta(hours=1)


def test_maintenance_requires_frontdesk_or_admin_and_valid_room(client, member_headers, merchant_headers, admin_headers):
    path = "/api/v1/operations/rooms/room-03/maintenance"
    for headers in [member_headers, merchant_headers]:
        assert client.post(path, headers=headers, json={"enabled": True}).status_code == 403
    assert client.post("/api/v1/operations/rooms/missing/maintenance", headers=admin_headers,
                       json={"enabled": True}).status_code == 404
