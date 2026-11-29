from datetime import date, timedelta

import pytest


@pytest.mark.parametrize("phone", [None, "", "       ", "abc1234567", "123", "1" * 25])
def test_new_private_booking_requires_a_valid_contact_phone(client, member_headers, phone):
    visit = str(date.today() + timedelta(days=3))
    payload = {"visit_date": visit, "slot_indices": [0], "expected_arrival_at": f"{visit}T10:00:00"}
    if phone is not None:
        payload["contact_phone"] = phone
    response = client.post("/api/v1/rooms/bookings", headers=member_headers, json=payload)
    assert response.status_code == 422


@pytest.mark.parametrize("phone", ["13800138000", "0831-1234567"])
def test_booking_contact_is_saved_on_the_order_and_visible_to_frontdesk(client, db, member_headers, frontdesk_headers, phone):
    from app.modules.identity.models import Member
    from app.modules.rooms.models import PrivateBooking
    visit = str(date.today() + timedelta(days=3))
    member_phone = db.get(Member, "member-demo").phone
    created = client.post("/api/v1/rooms/bookings", headers=member_headers, json={
        "visit_date": visit, "slot_indices": [0], "expected_arrival_at": f"{visit}T10:00:00", "contact_phone": phone,
    })
    assert created.status_code == 201, created.text
    order = created.json()
    assert order["contact_phone"] == phone
    assert db.get(PrivateBooking, order["booking_id"]).contact_phone == phone
    detail = client.get(f"/api/v1/rooms/bookings/{order['booking_id']}", headers=member_headers).json()
    assert detail["contact_phone"] == phone
    order_detail = client.get(f"/api/v1/orders/{order['order_no']}", headers=member_headers).json()
    assert order_detail["contact_phone"] == phone
    lookup = client.get(f"/api/v1/operations/orders/{order['order_no']}", headers=frontdesk_headers).json()
    assert lookup["private_booking"]["contact_phone"] == phone
    db.expire_all()
    assert db.get(Member, "member-demo").phone == member_phone
