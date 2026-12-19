import pytest


@pytest.mark.parametrize("phone", [None, "", "abc", "13800"])
def test_public_ticket_purchase_requires_mobile(client, member_headers, phone):
    payload = {"day_type": "WEEKDAY", "adult_count": 1, "child_count": 0}
    if phone is not None:
        payload["contact_phone"] = phone
    assert client.post("/api/v1/tickets/orders", headers=member_headers, json=payload).status_code == 422


def test_development_allows_eleven_digit_test_phone(client, member_headers):
    """开发环境允许任意 11 位数字，方便本地模拟支付。"""
    response = client.post("/api/v1/tickets/orders", headers=member_headers, json={
        "day_type": "WEEKDAY", "adult_count": 1, "child_count": 0, "contact_phone": "12232423423",
    })
    assert response.status_code == 201, response.text


def test_ticket_reserved_phone_survives_and_is_available_to_frontdesk(client, db, member_headers, frontdesk_headers):
    from app.modules.identity.models import Member
    previous = db.get(Member, "member-demo").phone
    response = client.post("/api/v1/tickets/orders", headers=member_headers, json={
        "day_type": "WEEKDAY", "adult_count": 2, "child_count": 0, "contact_phone": " 13800138000 ",
    })
    assert response.status_code == 201, response.text
    order_no = response.json()["order_no"]
    assert client.get(f"/api/v1/tickets/orders/{order_no}", headers=member_headers).json()["contact_phone"] == "13800138000"
    assert client.get(f"/api/v1/operations/orders/{order_no}", headers=frontdesk_headers).json()["contact_phone"] == "13800138000"
    db.expire_all()
    assert db.get(Member, "member-demo").phone == previous
