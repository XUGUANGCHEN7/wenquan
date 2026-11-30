"""The same HTTP contracts used by both mini-programs and the operations Web."""
from datetime import date, timedelta


def test_recharge_ticket_room_dining_refund_and_ledger(
    client, member_headers, admin_headers, frontdesk_headers, merchant_headers, finance_headers,
):
    def post(path, payload=None, headers=None, status=200):
        response = client.post("/api/v1" + path, json=payload, headers=headers)
        assert response.status_code == status, response.text
        return response.json()

    def get(path, headers=None):
        response = client.get("/api/v1" + path, headers=headers)
        assert response.status_code == 200, response.text
        return response.json()

    def pay(order, headers=member_headers, method="balance"):
        payment = post(f"/orders/{order['order_no']}/payments", {"method": method}, headers, 201)
        if method == "wechat":
            post(f"/payments/{payment['payment_no']}/mock-confirm", headers=headers)
        else:
            assert payment["status"] == "success"

    initial = get("/wallet/balance", member_headers)["available_cents"]
    recharge = post("/wallet/recharges", {"activity_id": "recharge-500"}, member_headers, 201)
    post(f"/payments/{recharge['payment_no']}/mock-confirm", headers=member_headers)
    funded = get("/wallet/balance", member_headers)["available_cents"]
    assert funded == initial + 58000

    ticket = post("/tickets/orders", {"contact_phone": "13800138000", "visit_date": str(date.today()), "adult_count": 1,
                                    "child_count": 0}, member_headers, 201)
    pay(ticket)
    admitted = post("/operations/tickets/admit-code", {"code": ticket["order_no"],
                    "request_id": "stage1-ticket"}, frontdesk_headers)
    assert admitted["remaining_tickets"] == 0

    visit = date.today() + timedelta(days=1)
    booking = post("/rooms/bookings", {"visit_date": str(visit), "slot_indices": [0],
                   "expected_arrival_at": f"{visit}T10:00:00", "contact_phone": "13800138000"},
                   member_headers, 201)
    pay(booking)
    from app.modules.common import utcnow
    start = utcnow() - timedelta(minutes=1)
    assigned = post("/operations/rooms/verify-code", {"code": booking["order_no"],
                    "room_id": "room-02", "actual_start": start.isoformat(),
                    "actual_end": (start + timedelta(hours=2)).isoformat(),
                    "request_id": "stage1-room", "reason": "Development integration"}, admin_headers)
    assert assigned["room_number"] == "02"
    assert get("/dining/room-context/ROOM-02")["can_order"] is True

    room_food = post("/dining/orders", {"room_code": "ROOM-02", "utensils": 2,
                     "items": [{"menu_item_id": "menu-noodles", "quantity": 1}]}, member_headers, 201)
    pay(room_food)
    public_food = post("/dining/orders", {"dining_scene": "PUBLIC_RESTAURANT",
                       "items": [{"menu_item_id": "menu-noodles", "quantity": 1}]}, status=201)
    pay(public_food, headers=None, method="wechat")
    queue = get("/operations/dining/orders", merchant_headers)
    for food in (room_food, public_food):
        entry = next(row for row in queue if row["order_no"] == food["order_no"])
        assert entry["pickup_no"] == food["pickup_no"]
        for state in ("ACCEPTED", "PREPARING", "DELIVERED"):
            post(f"/operations/dining/orders/{entry['id']}/transition",
                 {"status": state, "reason": "Development integration"}, merchant_headers)

    post(f"/operations/rooms/uses/{assigned['room_use_id']}/finish",
         {"reason": "Development integration"}, frontdesk_headers)
    room = next(row for row in get("/operations/rooms/board", frontdesk_headers) if row["number"] == "02")
    assert room["status"] == "FREE"
    assert get("/dining/room-context/ROOM-02")["can_order"] is False

    refundable = post("/tickets/orders", {"contact_phone": "13800138000", "visit_date": str(visit), "adult_count": 1,
                        "child_count": 0}, member_headers, 201)
    pay(refundable)
    refund = post(f"/operations/orders/{refundable['order_no']}/refunds",
                  {"reason": "Development integration"}, finance_headers)
    assert refund["status"] == "SUCCESS"
    expected = funded - ticket["amount_cents"] - booking["amount_cents"] - room_food["amount_cents"]
    assert get("/wallet/balance", member_headers)["available_cents"] == expected
    wallet = get("/operations/wallet/member-demo", finance_headers)
    assert wallet["principal_cents"] + wallet["gift_cents"] == expected
    entries = get("/wallet/entries", member_headers)
    assert initial + sum(row["delta_cents"] for row in entries) == expected
