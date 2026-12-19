from test_batch_ticket_verification import make_order
from test_private_room_selection import paid_booking


def test_refund_review_lists_and_completed_search(client, db, member_headers, frontdesk_headers, finance_headers):
    from app.modules.identity.models import Member

    db.get(Member, "member-demo").phone = "+8613900000100"
    db.commit()
    ticket_order, _ = make_order(client, member_headers, count=1)
    private, _ = paid_booking(client, member_headers, contact_phone="+86 137-0000-0200")
    pending, _ = paid_booking(client, member_headers, contact_phone="13600000300")
    for order_no in (ticket_order, private["order_no"], pending["order_no"]):
        response = client.post(f"/api/v1/orders/{order_no}/refund-application", headers=member_headers,
                               json={"reason": "行程有变"})
        assert response.status_code == 200, response.text
    root = "/api/v1/operations/refund-applications"
    reviewed = client.post(f"{root}/{private['order_no']}/review", headers=finance_headers,
                           json={"approve": False})
    assert reviewed.status_code == 200, reviewed.text

    def listing(section, **params):
        response = client.get(f"{root}/{section}", headers=finance_headers, params=params)
        assert response.status_code == 200, response.text
        return response.json()

    assert client.get(f"{root}/completed", headers=frontdesk_headers).status_code == 403
    waiting = listing("pending")
    assert waiting["total"] == 1
    assert waiting["items"][0]["order_no"] == pending["order_no"]

    first = listing("completed", page_size=1)
    second = listing("completed", page=2, page_size=1)
    assert first["total"] == second["total"] == 2
    assert first["items"][0]["status"] == "REJECTED"
    assert second["items"][0]["status"] == "APPROVED"
    assert listing("completed", code=private["order_no"].lower())["items"] == first["items"]
    assert listing("completed", code="13700000200")["items"] == first["items"]
    assert first["items"][0]["contact_phone"] == "+86 137-0000-0200"
    assert listing("completed", code="+86 138-0013-8000")["items"] == second["items"]
    assert listing("completed", code="13900000100")["total"] == 2
    assert listing("completed", code="13600000300")["total"] == 0
