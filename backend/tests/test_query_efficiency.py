from contextlib import contextmanager

from sqlalchemy import event


@contextmanager
def count_selects():
    from app.core.database import engine

    statements = []

    def record(conn, cursor, statement, params, context, many):
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append(statement)

    event.listen(engine, "before_cursor_execute", record)
    try:
        yield statements
    finally:
        event.remove(engine, "before_cursor_execute", record)


def test_price_table_reads_once_and_follows_changes(client, db):
    from app.modules.catalog.models import BusinessConfig

    weekday = db.get(BusinessConfig, "ticket_weekday_cents")
    weekday.value = 3366
    db.commit()
    with count_selects() as queries:
        products = client.get("/api/v1/catalog/ticket-products").raise_for_status().json()
    assert len(queries) == 1
    assert products[0]["adult_cents"] == 3366
    weekday.value = 3377
    db.commit()
    assert client.get("/api/v1/catalog/ticket-products").json()[0]["adult_cents"] == 3377


def test_order_list_uses_one_query_including_refund_state(client, db, member_headers):
    from app.modules.wallet.service import WalletService

    WalletService.credit(db, "member-demo", 50000, 0, "test-credit")
    db.commit()
    numbers = []
    for _ in range(4):
        order = client.post("/api/v1/tickets/orders", headers=member_headers, json={
            "contact_phone": "13800138000", "day_type": "WEEKDAY", "adult_count": 1, "child_count": 0,
        }).raise_for_status().json()
        numbers.append(order["order_no"])
    url = f"/api/v1/orders/{numbers[0]}"
    client.post(url + "/payments", json={"method": "balance"}, headers=member_headers).raise_for_status()
    refund = client.post(url + "/refund-application", json={"reason": "测试"},
                         headers=member_headers).raise_for_status().json()
    with count_selects() as queries:
        orders = client.get("/api/v1/orders", headers=member_headers).raise_for_status().json()
    assert len(queries) == 1
    by_no = {row["order_no"]: row["refund_application"] for row in orders}
    assert by_no[numbers[0]] == refund
    assert all(by_no[number] is None for number in numbers[1:])
