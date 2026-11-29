from datetime import date, datetime, timedelta

from sqlalchemy import select
import pytest

from test_ticket_verification_flow import pay


def test_admin_ticket_interval_can_be_adjusted_and_is_used_for_room_conflicts(client, db, member_headers, admin_headers):
    from app.modules.rooms.models import RoomBlock, RoomUse
    from app.modules.payments.models import AuditEvent, Order
    booking, start = paid_booking(client, member_headers)
    end = start + timedelta(hours=6)
    db.add(RoomBlock(id="late-block", room_id="room-03", start_at=start + timedelta(hours=5),
                     end_at=end, kind="MANUAL", reason="后续占用"))
    db.commit()
    params = {"actual_start": start.isoformat(), "actual_end": end.isoformat()}
    path = f"/api/v1/operations/rooms/bookings/{booking['booking_id']}/available-rooms"
    choices = client.get(path, headers=admin_headers, params=params).json()
    assert choices["actual_end_at"] == end.isoformat()
    assert "room-03" not in {room["id"] for room in choices["rooms"]}
    payload = {**params, "code": booking["order_no"], "room_id": "room-03", "request_id": "manual-times", "reason": "管理员调整时间"}
    verify = "/api/v1/operations/rooms/verify-code"
    assert client.post(verify, headers=admin_headers, json=payload).status_code == 409
    payload["room_id"] = "room-04"
    result = client.post(verify, headers=admin_headers, json=payload)
    assert result.status_code == 200, result.text
    db.expire_all()
    use = db.scalar(select(RoomUse).where(RoomUse.booking_id == booking["booking_id"]))
    assert use.actual_start_at == start and use.actual_end_at == end
    assert use.cleaning_end_at == end + timedelta(minutes=30)
    assert db.scalar(select(Order).where(Order.order_no == booking["order_no"])).amount_cents == 24000
    event = db.scalar(select(AuditEvent).where(AuditEvent.action == "ROOM_ASSIGNED", AuditEvent.entity_id == booking["booking_id"]))
    assert start.isoformat() in event.reason and end.isoformat() in event.reason
    assert client.post(verify, headers=admin_headers, json=payload).json()["already_verified"] is True
    assert client.post(verify, headers=admin_headers, json={**payload, "actual_end": (end + timedelta(minutes=30)).isoformat()}).status_code == 409


@pytest.mark.parametrize("offset", [0, -1])
def test_manual_end_must_follow_start(client, member_headers, admin_headers, offset):
    booking, start = paid_booking(client, member_headers)
    result = client.post("/api/v1/operations/rooms/verify-code", headers=admin_headers, json={
        "code": booking["order_no"], "room_id": "room-03", "request_id": "invalid-interval",
        "actual_start": start.isoformat(), "actual_end": (start + timedelta(minutes=offset)).isoformat(),
    })
    assert result.status_code == 422


def test_frontdesk_can_use_ticket_times_but_cannot_adjust_them(client, member_headers, frontdesk_headers):
    booking, start = paid_booking(client, member_headers)
    path = f"/api/v1/operations/rooms/bookings/{booking['booking_id']}/available-rooms"
    params = {"actual_start": booking["start_at"], "actual_end": booking["end_at"]}
    assert client.get(path, headers=frontdesk_headers, params=params).status_code == 200
    changed = {**params, "actual_end": (start + timedelta(hours=6)).isoformat()}
    assert client.get(path, headers=frontdesk_headers, params=changed).status_code == 403
    assert client.post("/api/v1/operations/rooms/verify-code", headers=frontdesk_headers, json={
        **changed, "code": booking["order_no"], "room_id": "room-04", "request_id": "unauthorized-time",
    }).status_code == 403


def paid_booking(client, member_headers):
    visit = date.today() + timedelta(days=9)
    booking = client.post("/api/v1/rooms/bookings", headers=member_headers, json={
        "visit_date": str(visit), "slot_indices": [0, 1], "expected_arrival_at": f"{visit}T10:00:00", "contact_phone": "13800138000",
    }).json()
    pay(client, booking["order_no"], member_headers)
    return booking, datetime.combine(visit, datetime.min.time()).replace(hour=10)


def test_assignment_choices_cover_full_usage_and_cleaning_and_exclude_inactive_rooms(client, db, member_headers, frontdesk_headers):
    from app.modules.rooms.models import Room, RoomBlock
    booking, start = paid_booking(client, member_headers)
    db.get(Room, "room-02").active = False
    db.add(RoomBlock(id="cleaning-conflict", room_id="room-03", start_at=start + timedelta(hours=4, minutes=10),
                     end_at=start + timedelta(hours=4, minutes=20), kind="MAINTENANCE", reason="清洁区间冲突"))
    db.commit()
    path = f"/api/v1/operations/rooms/bookings/{booking['booking_id']}/available-rooms"
    assert client.get(path, headers=member_headers).status_code == 403
    response = client.get(path, headers=frontdesk_headers, params={"actual_start": start.isoformat()})
    assert response.status_code == 200, response.text
    data = response.json()
    choices = {room["id"] for room in data["rooms"]}
    assert "room-01" in choices  # Its own inventory hold must not exclude it.
    assert "room-02" not in choices and "room-03" not in choices
    assert len(choices) == 15
    assert datetime.fromisoformat(data["actual_end_at"]) == start + timedelta(hours=4)
    assert datetime.fromisoformat(data["cleaning_end_at"]) == start + timedelta(hours=4, minutes=30)


def test_verification_binds_explicit_room_and_replay_cannot_change_it(client, db, member_headers, frontdesk_headers):
    from app.modules.rooms.models import PrivateBooking, RoomUse
    booking, start = paid_booking(client, member_headers)
    payload = {"code": booking["order_no"], "request_id": "explicit-room-choice", "room_id": "room-03",
               "actual_start": start.isoformat(), "reason": "游客选择03号房"}
    path = "/api/v1/operations/rooms/verify-code"
    response = client.post(path, headers=frontdesk_headers, json=payload)
    assert response.status_code == 200, response.text
    assert response.json()["room_number"] == "03"
    db.expire_all()
    assert db.get(PrivateBooking, booking["booking_id"]).internal_room_id == "room-03"
    use = db.scalar(select(RoomUse).where(RoomUse.booking_id == booking["booking_id"]))
    assert use.room_id == "room-03" and use.actual_start_at == start
    assert client.post(path, headers=frontdesk_headers, json=payload).json()["already_verified"] is True
    changed = client.post(path, headers=frontdesk_headers, json={**payload, "room_id": "room-04"})
    assert changed.status_code == 409


def test_room_that_becomes_unavailable_is_not_silently_replaced_or_marked_used(client, db, member_headers, frontdesk_headers):
    from app.modules.rooms.models import PrivateBooking, RoomBlock, RoomUse
    booking, start = paid_booking(client, member_headers)
    path = f"/api/v1/operations/rooms/bookings/{booking['booking_id']}/available-rooms"
    choices = client.get(path, headers=frontdesk_headers, params={"actual_start": start.isoformat()}).json()
    assert any(room["id"] == "room-02" for room in choices["rooms"])
    db.add(RoomBlock(id="new-occupation", room_id="room-02", start_at=start,
                     end_at=start + timedelta(hours=1), kind="MANUAL", reason="查询后被占用"))
    db.commit()
    response = client.post("/api/v1/operations/rooms/verify-code", headers=frontdesk_headers, json={
        "code": booking["order_no"], "request_id": "occupied-selected-room", "room_id": "room-02",
        "actual_start": start.isoformat(),
    })
    assert response.status_code == 409
    assert response.json()["code"] == "SELECTED_ROOM_UNAVAILABLE"
    db.expire_all()
    assert db.get(PrivateBooking, booking["booking_id"]).status == "CONFIRMED"
    assert db.scalar(select(RoomUse).where(RoomUse.booking_id == booking["booking_id"])) is None
