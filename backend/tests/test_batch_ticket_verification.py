from datetime import date, datetime

from test_ticket_verification_flow import pay


def make_order(client, member_headers, count=3):
    response = client.post("/api/v1/tickets/orders", headers=member_headers, json={"contact_phone": "13800138000",
        "visit_date": str(date.today()), "adult_count": count, "child_count": 0})
    assert response.status_code == 201, response.text
    order = response.json()
    pay(client, order["order_no"], member_headers)
    detail = client.get(f"/api/v1/tickets/orders/{order['order_no']}", headers=member_headers).json()
    return order["order_no"], [ticket["ticket_no"] for ticket in detail["tickets"]]


def test_ticket_revenue_follows_each_successful_admission(client, member_headers, frontdesk_headers,
                                                        finance_headers, monkeypatch):
    from app.modules.tickets import service

    order_no, tickets = make_order(client, member_headers)
    order = client.get(f"/api/v1/operations/orders/{order_no}", headers=frontdesk_headers).json()
    unit_price = order["tickets"][0]["price_cents"]
    reports = "/api/v1/operations/reports"

    def revenue(query):
        result = client.get(f"{reports}/{query}", headers=finance_headers)
        assert result.status_code == 200, result.text
        return result.json()["ticket_revenue_cents"]

    assert revenue("daily") == 0
    path = "/api/v1/operations/tickets/admit-batch"
    monkeypatch.setattr(service, "utcnow", lambda: datetime(2030, 12, 31, 10))
    first = {"order_no": order_no, "ticket_nos": tickets[:1], "request_id": "finance-first-admission"}
    assert client.post(path, headers=frontdesk_headers, json=first).status_code == 200
    assert client.post(path, headers=frontdesk_headers, json=first).status_code == 200
    monkeypatch.setattr(service, "utcnow", lambda: datetime(2031, 1, 1, 10))
    second = {**first, "ticket_nos": tickets[1:2], "request_id": "finance-second-admission"}
    assert client.post(path, headers=frontdesk_headers, json=second).status_code == 200
    for day in ("2030-12-31", "2031-01-01"):
        assert revenue(f"daily?report_date={day}") == unit_price
        for period in ("day", "month", "year"):
            assert revenue(f"summary?period={period}&anchor={day}") == unit_price
    assert revenue("summary?period=week&anchor=2031-01-01") == 2 * unit_price


def test_lookup_by_ticket_then_admit_selected_tickets(client, member_headers, frontdesk_headers):
    order_no, tickets = make_order(client, member_headers)
    lookup = client.get(f"/api/v1/operations/orders/{tickets[0]}", headers=frontdesk_headers)
    assert lookup.status_code == 200
    assert lookup.json()["order_no"] == order_no
    assert all(ticket["can_admit"] for ticket in lookup.json()["tickets"])
    payload = {"order_no": order_no, "ticket_nos": tickets[:2], "request_id": "batch-selected-1", "reason": "游客确认两人入园"}
    path = "/api/v1/operations/tickets/admit-batch"
    assert client.post(path, headers=member_headers, json=payload).status_code == 403
    first = client.post(path, headers=frontdesk_headers, json=payload)
    assert first.status_code == 200, first.text
    assert first.json()["admitted_count"] == 2
    assert first.json()["remaining_tickets"] == 1
    repeated = client.post(path, headers=frontdesk_headers, json={**payload, "ticket_nos": list(reversed(tickets[:2]))})
    assert repeated.status_code == 200
    assert repeated.json() == first.json()
    assert client.post(path, headers=frontdesk_headers, json={**payload, "ticket_nos": tickets}).status_code == 409
    refreshed = client.get(f"/api/v1/operations/orders/{order_no}", headers=frontdesk_headers).json()
    assert [ticket["status"] for ticket in refreshed["tickets"]] == ["USED", "USED", "UNUSED"]
    assert [ticket["can_admit"] for ticket in refreshed["tickets"]] == [False, False, True]
    other_order, other_tickets = make_order(client, member_headers, 1)
    conflict = client.post(path, headers=frontdesk_headers, json={**payload, "order_no": other_order, "ticket_nos": other_tickets})
    assert conflict.status_code == 409
    assert conflict.json()["code"] == "BATCH_REQUEST_CONFLICT"


def test_batch_is_atomic_when_any_ticket_was_already_used(client, member_headers, frontdesk_headers):
    order_no, tickets = make_order(client, member_headers)
    assert client.post("/api/v1/operations/tickets/admit-code", headers=frontdesk_headers,
                       json={"code": tickets[1], "request_id": "single-before-bulk"}).status_code == 200
    payload = {"order_no": order_no, "ticket_nos": tickets, "request_id": "batch-stale-selection"}
    result = client.post("/api/v1/operations/tickets/admit-batch", headers=frontdesk_headers, json=payload)
    assert result.status_code == 409, result.text
    detail = client.get(f"/api/v1/tickets/orders/{order_no}", headers=member_headers).json()
    assert [ticket["status"] for ticket in detail["tickets"]] == ["UNUSED", "USED", "UNUSED"]


def test_batch_rejects_other_orders_duplicates_and_empty_selection(client, member_headers, frontdesk_headers):
    order_no, tickets = make_order(client, member_headers)
    _, other_tickets = make_order(client, member_headers, 1)
    path = "/api/v1/operations/tickets/admit-batch"
    for selected in [[], [tickets[0], tickets[0]], [tickets[0], other_tickets[0]]]:
        response = client.post(path, headers=frontdesk_headers, json={
            "order_no": order_no, "ticket_nos": selected, "request_id": "invalid-bulk-selection"})
        assert response.status_code in (409, 422), response.text
    detail = client.get(f"/api/v1/tickets/orders/{order_no}", headers=member_headers).json()
    assert all(ticket["status"] == "UNUSED" for ticket in detail["tickets"])


def test_legacy_pending_refund_disables_selection_and_batch_admission(client, db, member_headers, frontdesk_headers):
    from sqlalchemy import select
    from app.modules.payments.models import Order, RefundApplication

    order_no, tickets = make_order(client, member_headers)
    order_id = db.scalar(select(Order.id).where(Order.order_no == order_no))
    db.add(RefundApplication(order_id=order_id, reason="行程有变"))
    db.commit()
    lookup = client.get(f"/api/v1/operations/orders/{tickets[0]}", headers=frontdesk_headers).json()
    assert not any(ticket["can_admit"] for ticket in lookup["tickets"])
    result = client.post("/api/v1/operations/tickets/admit-batch", headers=frontdesk_headers, json={
        "order_no": order_no, "ticket_nos": tickets, "request_id": "batch-pending-refund"})
    assert result.status_code == 409
    assert result.json()["code"] == "REFUND_REVIEW_PENDING"


def test_failure_during_batch_rolls_back_already_written_admission(client, member_headers, frontdesk_headers, monkeypatch):
    order_no, tickets = make_order(client, member_headers)
    from app.modules.tickets.service import TicketService
    from app.core.errors import ApiError
    original = TicketService.admit
    calls = 0

    def fail_second(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise ApiError(409, "TEST_BATCH_FAILURE", "second admission failed")
        return original(*args, **kwargs)

    monkeypatch.setattr(TicketService, "admit", fail_second)
    result = client.post("/api/v1/operations/tickets/admit-batch", headers=frontdesk_headers, json={
        "order_no": order_no, "ticket_nos": tickets, "request_id": "batch-rollback-test"})
    assert result.status_code == 409
    detail = client.get(f"/api/v1/tickets/orders/{order_no}", headers=member_headers).json()
    assert all(ticket["status"] == "UNUSED" for ticket in detail["tickets"])


def test_verification_records_are_queryable_by_date(client, member_headers, frontdesk_headers):
    from datetime import datetime

    from app.modules.catalog.business_hours import BEIJING

    order_no, tickets = make_order(client, member_headers)
    admitted = client.post("/api/v1/operations/tickets/admit-batch", headers=frontdesk_headers, json={
        "order_no": order_no, "ticket_nos": tickets[:2], "request_id": "records-list"})
    assert admitted.status_code == 200, admitted.text
    today = datetime.now(BEIJING).date()
    response = client.get(f"/api/v1/operations/verification-records?report_date={today}",
                          headers=frontdesk_headers)
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["report_date"] == str(today)
    assert data["ticket_verifications"] == 2
    assert {record["ticket_no"] for record in data["records"]} == set(tickets[:2])
    assert all(record["order_no"] == order_no for record in data["records"])
    empty = client.get("/api/v1/operations/verification-records?report_date=2000-01-01",
                       headers=frontdesk_headers)
    assert empty.json()["ticket_verifications"] == 0
    assert client.get(f"/api/v1/operations/verification-records?report_date={today}",
                      headers=member_headers).status_code == 403
