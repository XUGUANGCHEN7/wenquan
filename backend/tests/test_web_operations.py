from datetime import datetime, timedelta

from sqlalchemy import select


def test_private_revenue_enters_reports_on_successful_verification(
    client, db, member_headers, frontdesk_headers, finance_headers, monkeypatch
):
    from app.modules.catalog.business_hours import BEIJING
    from app.modules.payments.models import AuditEvent, Order
    from test_private_room_selection import paid_booking

    booking, _ = paid_booking(client, member_headers)
    order = db.scalar(select(Order).where(Order.order_no == booking["order_no"]))
    order.paid_at -= timedelta(days=400)
    payment_day = (order.paid_at + timedelta(hours=8)).date().isoformat()
    db.commit()
    reports = "/api/v1/operations/reports"

    def revenue(path):
        response = client.get(f"{reports}/{path}", headers=finance_headers)
        assert response.status_code == 200, response.text
        return response.json()["private_revenue_cents"]

    assert revenue(f"daily?report_date={payment_day}") == 0
    assert revenue("summary") == 0
    verify_path = "/api/v1/operations/rooms/verify-code"
    payload = {
        "code": order.order_no, "request_id": "finance-private-verification", "room_id": "room-03",
        "actual_start": booking["start_at"], "actual_end": booking["end_at"],
    }
    verified = client.post(verify_path, headers=frontdesk_headers, json=payload)
    assert verified.status_code == 200, verified.text
    assert client.post(verify_path, headers=frontdesk_headers, json=payload).json()["already_verified"] is True

    event = db.scalar(select(AuditEvent).where(AuditEvent.action == "ROOM_ASSIGNED",
                                               AuditEvent.entity_id == booking["booking_id"]))
    verification_day = (event.created_at + timedelta(hours=8)).date().isoformat()
    assert revenue(f"daily?report_date={payment_day}") == 0
    assert revenue(f"daily?report_date={booking['visit_date']}") == 0
    assert revenue(f"daily?report_date={verification_day}") == order.amount_cents
    for period in ("day", "week", "month", "year"):
        assert revenue(f"summary?period={period}&anchor={verification_day}") == order.amount_cents

    use_id = verified.json()["room_use_id"]
    finished = client.post(f"/api/v1/operations/rooms/uses/{use_id}/finish", headers=frontdesk_headers, json={})
    assert finished.status_code == 200, finished.text
    assert revenue(f"daily?report_date={verification_day}") == order.amount_cents

    # 16:15 UTC falls on the following business day in Beijing.
    event.created_at = datetime(2030, 12, 31, 16, 15)
    db.commit()
    monkeypatch.setattr("app.modules.operations.router.now_beijing",
                        lambda: datetime(2031, 1, 1, 0, 15, tzinfo=BEIJING))
    assert revenue("daily?report_date=2030-12-31") == 0
    assert revenue("daily?report_date=2031-01-01") == order.amount_cents
    assert revenue("daily") == revenue("summary") == order.amount_cents


def test_verification_summary_and_period_reports(client, frontdesk_headers, finance_headers):
    summary = client.get("/api/v1/operations/verification-summary", headers=frontdesk_headers)
    assert summary.status_code == 200, summary.text
    assert {"ticket_verifications", "private_verifications"} <= set(summary.json())

    report = client.get("/api/v1/operations/reports/summary?period=week", headers=finance_headers)
    assert report.status_code == 200, report.text
    body = report.json()
    assert body["period"] == "week"
    assert "ticket_revenue_cents" in body and "recharge_principal_cents" in body


def test_wallet_lookup_by_phone(client, db, finance_headers):
    from app.modules.common import utcnow
    from app.modules.identity.models import Member
    from app.modules.wallet.models import MemberAccount

    db.add(Member(id="member-phone-test", nickname="手机号会员", phone="+8613800000009",
                  phone_verified_at=utcnow()))
    db.add(MemberAccount(member_id="member-phone-test", principal_cents=0, gift_cents=0))
    db.commit()

    result = client.get("/api/v1/operations/wallet-by-phone?phone=13800000009", headers=finance_headers)
    assert result.status_code == 200, result.text
    assert result.json()["member_id"] == "member-phone-test"
    assert result.json()["phone_masked"] == "138****0009"


def test_order_lookup_and_ticket_price_config_keys(client, db, frontdesk_headers, admin_headers):
    from app.modules.catalog.models import BusinessConfig

    order = client.get("/api/v1/operations/orders/DEV-ROOM-USE", headers=frontdesk_headers)
    assert order.status_code == 200, order.text
    assert order.json()["private_booking"]["booking_id"] == "booking-demo-room-use"

    weekday_child = db.get(BusinessConfig, "ticket_weekday_child_cents")
    weekday_child.description = "公共浴池分票种儿童价格，单位：分"
    weekday_child.value = 2600
    db.commit()

    response = client.get("/api/v1/admin/config", headers=admin_headers)
    assert response.status_code == 200, response.text
    configs = {item["key"]: item for item in response.json()}
    assert {"ticket_weekday_cents", "ticket_weekend_cents", "ticket_child_cents"} <= configs.keys()
    assert configs["ticket_weekday_child_cents"]["description"] == "公共浴池分票种的儿童、老人票价，单位：分"
    assert configs["ticket_weekday_child_cents"]["value"] == 2600
    assert configs["ticket_holiday_child_cents"]["description"] == "公共浴池分票种的儿童、老人票价，单位：分"
