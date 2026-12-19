from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from threading import Barrier

import pytest


def pay(client, order_no, member_headers):
    payment = client.post(f"/api/v1/orders/{order_no}/payments", headers=member_headers,
                          json={"method": "wechat"})
    assert payment.status_code == 201, payment.text
    confirmed = client.post(f"/api/v1/payments/{payment.json()['payment_no']}/mock-confirm",
                            headers=member_headers)
    assert confirmed.status_code == 200, confirmed.text


def test_public_ticket_number_frontdesk_first_use_and_repeat(client, member_headers, frontdesk_headers):
    order = client.post("/api/v1/tickets/orders", headers=member_headers, json={"contact_phone": "13800138000",
        "visit_date": str(date.today()), "adult_count": 1, "child_count": 0}).json()
    path = f"/api/v1/tickets/orders/{order['order_no']}"
    assert client.get(path, headers=member_headers).json()["tickets"] == []
    pay(client, order["order_no"], member_headers)
    ticket_no = client.get(path, headers=member_headers).json()["tickets"][0]["ticket_no"]
    preview = client.get(f"/api/v1/operations/orders/{order['order_no']}", headers=frontdesk_headers)
    assert preview.status_code == 200
    assert preview.json()["tickets"][0]["ticket_no"] == ticket_no
    assert preview.json()["tickets"][0]["status"] == "UNUSED"
    assert client.get(path, headers=member_headers).json()["tickets"][0]["status"] == "UNUSED"
    assert client.get(f"/api/v1/operations/orders/{ticket_no}", headers=frontdesk_headers).json()["order_no"] == order["order_no"]
    payload = {"code": ticket_no, "request_id": "public-voucher-first"}
    assert client.post("/api/v1/operations/tickets/admit-code", headers=member_headers, json=payload).status_code == 403
    first = client.post("/api/v1/operations/tickets/admit-code", headers=frontdesk_headers, json=payload)
    assert first.status_code == 200, first.text
    assert first.json()["remaining_tickets"] == 0
    assert client.post("/api/v1/operations/tickets/admit-code", headers=frontdesk_headers, json=payload).status_code == 200
    payload["request_id"] = "public-voucher-repeat"
    repeat = client.post("/api/v1/operations/tickets/admit-code", headers=frontdesk_headers, json=payload)
    assert repeat.status_code == 409
    assert repeat.json()["code"] == "TICKET_ALREADY_USED"
    assert client.get(path, headers=member_headers).json()["tickets"][0]["status"] == "USED"


def test_private_voucher_frontdesk_first_use_and_repeat(client, member_headers, frontdesk_headers):
    visit = date.today() + timedelta(days=5)
    created = client.post("/api/v1/rooms/bookings", headers=member_headers, json={
        "visit_date": str(visit), "slot_indices": [0], "expected_arrival_at": f"{visit}T10:00:00", "contact_phone": "13800138000"})
    assert created.status_code == 201, created.text
    order = created.json()
    path = f"/api/v1/rooms/bookings/{order['booking_id']}"
    assert order.get("ticket_no") is None
    pay(client, order["order_no"], member_headers)
    paid = client.get(path, headers=member_headers).json()
    assert paid["ticket_no"] and paid["ticket_no"] != order["order_no"]
    assert paid["voucher_status"] == "UNUSED"
    preview = client.get(f"/api/v1/operations/orders/{order['order_no']}", headers=frontdesk_headers)
    assert preview.status_code == 200
    assert preview.json()["private_booking"]["ticket_no"] == paid["ticket_no"]
    assert preview.json()["private_booking"]["voucher_status"] == "UNUSED"
    assert client.get(path, headers=member_headers).json()["voucher_status"] == "UNUSED"
    assert client.get(f"/api/v1/operations/orders/{paid['ticket_no']}", headers=frontdesk_headers).json()["order_no"] == order["order_no"]
    payload = {"code": paid["ticket_no"], "request_id": "private-voucher-first", "actual_start": f"{visit}T10:00:00"}
    assert client.post("/api/v1/operations/rooms/verify-code", headers=member_headers, json=payload).status_code == 403
    first = client.post("/api/v1/operations/rooms/verify-code", headers=frontdesk_headers, json=payload)
    assert first.status_code == 200, first.text
    assert first.json()["room_number"]
    assert client.post("/api/v1/operations/rooms/verify-code", headers=frontdesk_headers, json=payload).status_code == 200
    payload["request_id"] = "private-voucher-repeat"
    repeat = client.post("/api/v1/operations/rooms/verify-code", headers=frontdesk_headers, json=payload)
    assert repeat.status_code == 409, repeat.text
    assert repeat.json()["code"] == "PRIVATE_TICKET_ALREADY_USED"
    assert client.get(path, headers=member_headers).json()["voucher_status"] == "USED"


def test_unused_public_ticket_refunds_automatically_and_blocks_admission(client, member_headers, frontdesk_headers, finance_headers):
    order = client.post("/api/v1/tickets/orders", headers=member_headers, json={"contact_phone": "13800138000",
        "visit_date": str(date.today()), "adult_count": 1, "child_count": 0}).json()
    pay(client, order["order_no"], member_headers)
    detail = client.get(f"/api/v1/tickets/orders/{order['order_no']}", headers=member_headers).json()
    path = f"/api/v1/orders/{order['order_no']}/refund-application"
    application = client.post(path, headers=member_headers, json={"reason": "行程变化"})
    assert application.status_code == 200, application.text
    result = application.json()
    assert result["status"] == "APPROVED" and result["reviewed_by"] == "system"
    assert result["refund_status"] == "SUCCESS"
    repeat = client.post(path, headers=member_headers, json={"reason": "重复申请"})
    assert repeat.status_code == 200 and repeat.json() == result
    queue = client.get("/api/v1/operations/refund-applications", headers=finance_headers).json()
    assert queue[0]["order_no"] == order["order_no"] and queue[0]["status"] == "APPROVED"
    refreshed = client.get(f"/api/v1/orders/{order['order_no']}", headers=member_headers).json()
    assert refreshed["status"] == "REFUNDED"
    verify = {"code": detail["tickets"][0]["ticket_no"], "request_id": "auto-refunded-ticket-scan"}
    blocked = client.post("/api/v1/operations/tickets/admit-code", headers=frontdesk_headers, json=verify)
    assert blocked.status_code == 409
    assert blocked.json()["code"] == "TICKET_NOT_ADMITTABLE"


def test_used_ticket_cannot_request_refund(client, member_headers, frontdesk_headers):
    order = client.post("/api/v1/tickets/orders", headers=member_headers, json={"contact_phone": "13800138000",
        "visit_date": str(date.today()), "adult_count": 2, "child_count": 0}).json()
    pay(client, order["order_no"], member_headers)
    ticket_no = client.get(f"/api/v1/tickets/orders/{order['order_no']}", headers=member_headers).json()["tickets"][0]["ticket_no"]
    assert client.post("/api/v1/operations/tickets/admit-code", headers=frontdesk_headers,
                       json={"code": ticket_no, "request_id": "used-refund-test"}).status_code == 200
    response = client.post(f"/api/v1/orders/{order['order_no']}/refund-application", headers=member_headers, json={"reason": "已使用不应退款"})
    assert response.status_code == 409
    assert response.json()["code"] == "TICKET_NOT_REFUNDABLE"


def test_concurrent_refund_and_admission_cannot_both_succeed(client, member_headers, frontdesk_headers):
    order = client.post("/api/v1/tickets/orders", headers=member_headers, json={"contact_phone": "13800138000",
        "visit_date": str(date.today()), "adult_count": 1, "child_count": 0}).json()
    order_no = order["order_no"]
    pay(client, order_no, member_headers)
    ticket_no = client.get(f"/api/v1/tickets/orders/{order_no}", headers=member_headers).json()["tickets"][0]["ticket_no"]
    start = Barrier(2)

    def post(path, headers, body):
        start.wait(timeout=5)
        return client.post(path, headers=headers, json=body)

    with ThreadPoolExecutor(max_workers=2) as pool:
        refund = pool.submit(post, f"/api/v1/orders/{order_no}/refund-application", member_headers,
                             {"reason": "行程变化"})
        scan = pool.submit(post, "/api/v1/operations/tickets/admit-code", frontdesk_headers,
                           {"code": ticket_no, "request_id": "refund-admission-race"})
        outcomes = [refund.result(), scan.result()]
    assert sorted(response.status_code for response in outcomes) == [200, 409], [r.text for r in outcomes]


def test_private_review_freezes_verification_and_rejection_restores_it(client, member_headers, frontdesk_headers, finance_headers):
    visit = date.today() + timedelta(days=7)
    created = client.post("/api/v1/rooms/bookings", headers=member_headers, json={
        "visit_date": str(visit), "slot_indices": [0], "expected_arrival_at": f"{visit}T10:00:00", "contact_phone": "13800138000"}).json()
    pay(client, created["order_no"], member_headers)
    paid = client.get(f"/api/v1/rooms/bookings/{created['booking_id']}", headers=member_headers).json()
    application = f"/api/v1/orders/{created['order_no']}/refund-application"
    assert client.post(application, headers=member_headers, json={"reason": "退订"}).status_code == 200
    payload = {"code": paid["ticket_no"], "request_id": "private-refund-freeze", "actual_start": f"{visit}T10:00:00"}
    response = client.post("/api/v1/operations/rooms/verify-code", headers=frontdesk_headers, json=payload)
    assert response.status_code == 409
    assert response.json()["code"] == "REFUND_REVIEW_PENDING"
    assert client.get("/api/v1/operations/refund-applications", headers=member_headers).status_code == 403
    queue = client.get("/api/v1/operations/refund-applications", headers=finance_headers).json()
    assert queue[0]["order_no"] == created["order_no"]
    assert client.post(f"/api/v1/operations/refund-applications/{created['order_no']}/review", headers=finance_headers,
                       json={"approve": False, "reason": "旅客确认继续使用"}).status_code == 200
    assert client.post("/api/v1/operations/rooms/verify-code", headers=frontdesk_headers, json=payload).status_code == 200
    assert client.post(application, headers=member_headers, json={"reason": "已核销后申请"}).status_code == 409


@pytest.mark.parametrize("method", ["balance", "wechat"])
def test_private_order_refunds_only_after_web_approval(
    client, db, member_headers, frontdesk_headers, finance_headers, method
):
    from app.modules.wallet.service import WalletService

    WalletService.credit(db, "member-demo", 30_000, 0, "private-review-credit")
    db.commit()
    visit = date.today() + timedelta(days=8)
    booking = client.post("/api/v1/rooms/bookings", headers=member_headers, json={
        "visit_date": str(visit), "slot_indices": [0], "expected_arrival_at": f"{visit}T10:00:00",
        "contact_phone": "13800138000",
    }).json()
    order_no = booking["order_no"]
    order_path = f"/api/v1/orders/{order_no}"
    if method == "balance":
        assert client.post(f"{order_path}/payments", headers=member_headers, json={"method": method}).status_code == 201
    else:
        pay(client, order_no, member_headers)
    wallet_path = "/api/v1/wallet/balance"
    paid_balance = client.get(wallet_path, headers=member_headers).json()["available_cents"]
    application_path = f"{order_path}/refund-application"
    direct_path = f"/api/v1/operations/orders/{order_no}/refunds"
    review_path = f"/api/v1/operations/refund-applications/{order_no}/review"
    refund = {"reason": "行程变化"}
    approve = {"approve": True}

    direct = client.post(direct_path, headers=finance_headers, json=refund)
    assert direct.status_code == 409 and direct.json()["code"] == "PRIVATE_REFUND_APPROVAL_REQUIRED"
    applied = client.post(application_path, headers=member_headers, json=refund)
    assert applied.status_code == 200, applied.text
    assert applied.json()["status"] == "PENDING"
    assert applied.json()["refund_no"] is None
    assert client.get(order_path, headers=member_headers).json()["status"] == "PAID"
    assert client.post(direct_path, headers=finance_headers, json=refund).status_code == 409
    for headers in (member_headers, frontdesk_headers):
        assert client.post(review_path, headers=headers, json=approve).status_code == 403
    assert client.get(wallet_path, headers=member_headers).json()["available_cents"] == paid_balance

    rejected = client.post(review_path, headers=finance_headers, json={"approve": False, "reason": "   "})
    assert rejected.status_code == 200 and rejected.json()["status"] == "REJECTED"
    assert rejected.json()["review_reason"] == ""
    assert client.post(direct_path, headers=finance_headers, json=refund).json()["code"] == "PRIVATE_REFUND_APPROVAL_REQUIRED"
    assert client.post(application_path, headers=member_headers, json=refund).json()["status"] == "PENDING"

    approved = client.post(review_path, headers=finance_headers, json=approve)
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "APPROVED"
    assert approved.json()["reviewed_by"] == "finance"
    assert approved.json()["review_reason"] == ""
    assert approved.json()["refund_status"] == "SUCCESS"
    retry = client.post(review_path, headers=finance_headers, json=approve)
    assert retry.status_code == 200 and retry.json() == approved.json()
    assert client.get(order_path, headers=member_headers).json()["status"] == "REFUNDED"
    returned = booking["amount_cents"] if method == "balance" else 0
    assert client.get(wallet_path, headers=member_headers).json()["available_cents"] == paid_balance + returned


def test_recharge_has_no_refund_and_members_cannot_apply_for_another_order(client, db, member_headers):
    activities = client.get("/api/v1/catalog/recharge-activities").json()
    recharge = client.post("/api/v1/wallet/recharges", headers=member_headers, json={"activity_id": activities[0]["id"]}).json()
    pay(client, recharge["order_no"], member_headers)
    path = f"/api/v1/orders/{recharge['order_no']}/refund-application"
    assert client.post(path, headers=member_headers, json={"reason": "不允许储值退款"}).status_code == 409
    from app.core.auth import AuthContext, Role, get_current_auth
    client.app.dependency_overrides[get_current_auth] = lambda: AuthContext(role=Role.MEMBER, member_id="other-member")
    assert client.get(path, headers=member_headers).status_code == 404
    assert client.post(path, headers=member_headers, json={"reason": "越权申请"}).status_code == 404


def test_unused_public_ticket_refunds_original_balance_once(client, db, member_headers):
    from app.modules.wallet.service import WalletService
    WalletService.credit(db, "member-demo", 10000, 0, "review-test-credit")
    db.commit()
    original = client.get("/api/v1/wallet/balance", headers=member_headers).json()["available_cents"]
    order = client.post("/api/v1/tickets/orders", headers=member_headers, json={"contact_phone": "13800138000",
        "visit_date": str(date.today()), "adult_count": 1, "child_count": 0}).json()
    assert client.post(f"/api/v1/orders/{order['order_no']}/payments", headers=member_headers, json={"method": "balance"}).status_code == 201
    after_payment = original - order["amount_cents"]
    path = f"/api/v1/orders/{order['order_no']}/refund-application"
    assert client.get("/api/v1/wallet/balance", headers=member_headers).json()["available_cents"] == after_payment
    result = client.post(path, headers=member_headers, json={"reason": "余额原路退回"})
    assert result.status_code == 200, result.text
    assert result.json()["refund_status"] == "SUCCESS"
    assert client.get("/api/v1/wallet/balance", headers=member_headers).json()["available_cents"] == original
    repeat = client.post(path, headers=member_headers, json={"reason": "重复"})
    assert repeat.status_code == 200 and repeat.json()["refund_no"] == result.json()["refund_no"]
    assert client.get("/api/v1/wallet/balance", headers=member_headers).json()["available_cents"] == original


def test_channel_timeout_keeps_the_refund_and_ticket_lock(client, member_headers, frontdesk_headers, monkeypatch):
    from app.core.errors import ApiError
    from app.modules.payments.refunds import RefundService

    created = client.post("/api/v1/tickets/orders", headers=member_headers, json={"contact_phone": "13800138000",
        "visit_date": str(date.today()), "adult_count": 1, "child_count": 0}).json()
    order_no = created["order_no"]
    pay(client, order_no, member_headers)
    request_for_order = RefundService.request_for_order

    def time_out_after_dispatch(session, order_no, **kwargs):
        request_for_order(session, order_no, **kwargs)
        raise ApiError(502, "WECHAT_PAY_UNAVAILABLE", "Channel timeout")

    monkeypatch.setattr(RefundService, "request_for_order", staticmethod(time_out_after_dispatch))
    path = f"/api/v1/orders/{order_no}/refund-application"
    result = client.post(path, headers=member_headers, json={"reason": "行程变化"})
    assert result.status_code == 200 and result.json()["refund_status"] == "UNKNOWN"
    assert client.post(path, headers=member_headers, json={"reason": "重试"}).json() == result.json()
    lookup = client.get(f"/api/v1/operations/orders/{order_no}", headers=frontdesk_headers).json()
    assert lookup["status"] == "PAID"
    assert lookup["tickets"][0]["status"] == "VOID"
    assert not lookup["tickets"][0]["can_admit"]
