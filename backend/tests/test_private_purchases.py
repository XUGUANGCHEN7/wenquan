from datetime import date, datetime, timedelta

from test_wallet_identity import make_member


def test_private_purchases_show_only_unverified_paid_bookings_in_visit_order_with_pagination(client, db, frontdesk_headers):
    from app.modules.rooms.service import RoomService
    from app.modules.rooms.models import PrivateBooking
    # A recorded room use is authoritative even if an old booking status is stale.
    db.get(PrivateBooking, "booking-demo-room-use").status = "CONFIRMED"
    member = make_member(db, "buyer-test")
    member.nickname = "测试游客"
    day = date(2026, 12, 5)
    for index in range(6):
        booking, order = RoomService.create_booking(db, member_id=member.id, visit_date=day + timedelta(days=4-index),
            slot_indices=[0], expected_arrival_at=datetime(2026, 12, 5, 10), contact_phone="13800138000" if index else None)
        if index != 3:
            booking.status = "COMPLETED" if index == 2 else "CANCELLED" if index == 4 else "CONFIRMED"
            order.status = "PAID"
            order.paid_at = datetime(2026, 11, 29, 16 - index)
        if index == 5:
            order.status = "REFUNDED"
    db.commit()
    path = "/api/v1/operations/rooms/purchases"
    first = client.get(path, headers=frontdesk_headers, params={"page": 1, "page_size": 1})
    assert first.status_code == 200, first.text
    data = first.json()
    assert data["total"] == 2
    assert data["items"] == [{"username": "测试游客", "start_at": "2026-12-08T10:00:00",
        "end_at": "2026-12-08T12:00:00", "contact_phone": "13800138000"}]
    second = client.get(path, headers=frontdesk_headers, params={"page": 2, "page_size": 1}).json()
    assert second["items"][0]["contact_phone"] is None
    assert second["items"][0]["start_at"] == "2026-12-09T10:00:00"
    assert set(second["items"][0]) == {"username", "start_at", "end_at", "contact_phone"}


def test_verified_booking_disappears_from_private_purchase_list(client, member_headers, frontdesk_headers):
    from test_private_room_selection import paid_booking
    booking, _ = paid_booking(client, member_headers)
    path = "/api/v1/operations/rooms/purchases"
    assert client.get(path, headers=frontdesk_headers).json()["total"] == 1
    response = client.post("/api/v1/operations/rooms/verify-code", headers=frontdesk_headers, json={
        "code": booking["order_no"], "request_id": "list-remove-after-verify", "room_id": "room-03",
        "actual_start": booking["start_at"], "actual_end": booking["end_at"],
    })
    assert response.status_code == 200, response.text
    result = client.get(path, headers=frontdesk_headers).json()
    assert result["items"] == [] and result["total"] == 0


def test_private_purchases_are_restricted_to_frontdesk_and_admin(client, member_headers, merchant_headers, admin_headers):
    path = "/api/v1/operations/rooms/purchases"
    for headers in [member_headers, merchant_headers]:
        assert client.get(path, headers=headers).status_code == 403
    assert client.get(path, headers=admin_headers).status_code == 200
    assert client.get(path, headers=admin_headers, params={"page": 0}).status_code == 422
