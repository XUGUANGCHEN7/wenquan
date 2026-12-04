from datetime import datetime

from test_batch_ticket_verification import make_order
from test_private_room_selection import paid_booking


def test_ticket_history_shows_each_admission_once_and_keeps_released_locker(
    client, member_headers, frontdesk_headers
):
    order_no, tickets = make_order(client, member_headers)
    history = "/api/v1/operations/tickets/verification-history"
    assert client.get(history, headers=member_headers).status_code == 403
    assert client.get(history, headers=frontdesk_headers, params={"code": order_no}).json()["total"] == 0

    lockers = client.post("/api/v1/operations/lockers/expand", headers=frontdesk_headers,
                          json={"zone": "FEMALE", "count": 1})
    assert lockers.status_code == 201, lockers.text
    locker = lockers.json()["lockers"][0]
    payload = {"order_no": order_no, "ticket_nos": tickets[:1], "request_id": "ticket-history-batch",
               "locker_assignments": {tickets[0]: locker["id"]}}
    path = "/api/v1/operations/tickets/admit-batch"
    for _ in range(2):
        result = client.post(path, headers=frontdesk_headers, json=payload)
        assert result.status_code == 200, result.text
    result = client.post("/api/v1/operations/tickets/admit-code", headers=frontdesk_headers,
                         json={"code": tickets[1], "request_id": "ticket-history-single"})
    assert result.status_code == 200, result.text

    access = client.get("/api/v1/operations/access/overview", headers=frontdesk_headers).json()
    use = next(row["manual_use_id"] for row in access["lockers"] if row["id"] == locker["id"])
    finished = client.post(f"/api/v1/operations/lockers/{locker['id']}/finish", headers=frontdesk_headers,
                           json={"manual_use_id": use, "reason": "顾客归还柜位"})
    assert finished.status_code == 200, finished.text

    params = {"code": order_no, "page_size": 1}
    first = client.get(history, headers=frontdesk_headers, params=params).json()
    second = client.get(history, headers=frontdesk_headers, params={**params, "page": 2}).json()
    assert first["total"] == second["total"] == 2
    assert first["items"][0]["ticket_no"] == tickets[1]
    assert first["items"][0]["locker_number"] is None
    earlier = second["items"][0]
    assert earlier["ticket_no"] == tickets[0] and earlier["locker_number"] == locker["number"]
    assert earlier["contact_phone"] == first["items"][0]["contact_phone"] == "13800138000"
    assert datetime.fromisoformat(earlier["verified_at"]).tzinfo is not None
    filtered = client.get(history, headers=frontdesk_headers, params={"code": tickets[0]}).json()
    assert filtered["items"] == [earlier]
    phone_page = client.get(history, headers=frontdesk_headers,
                            params={"code": "+86 138-0013-8000", "page_size": 1}).json()
    assert phone_page == first
    assert client.get(history, headers=frontdesk_headers, params={"code": "13800138001"}).json()["items"] == []


def test_private_history_shows_finished_use_and_preserves_legacy_records(
    client, member_headers, frontdesk_headers
):
    contact_phone = "+86 138-0013-8000"
    booking, _ = paid_booking(client, member_headers, contact_phone=contact_phone)
    history = "/api/v1/operations/rooms/verification-history"
    assert client.get(history, headers=member_headers).status_code == 403
    assert client.get(history, headers=frontdesk_headers, params={"code": booking["order_no"]}).json()["total"] == 0
    ticket_no = f"PV-{booking['booking_id']}"
    payload = {"code": ticket_no, "request_id": "private-history-verified", "room_id": "room-03",
               "actual_start": booking["start_at"], "actual_end": booking["end_at"]}
    path = "/api/v1/operations/rooms/verify-code"
    first = client.post(path, headers=frontdesk_headers, json=payload)
    assert first.status_code == 200, first.text
    replay = client.post(path, headers=frontdesk_headers, json=payload)
    assert replay.status_code == 200 and replay.json()["already_verified"]
    room_use_id = first.json()["room_use_id"]
    result = client.post(f"/api/v1/operations/rooms/uses/{room_use_id}/finish", headers=frontdesk_headers,
                         json={"reason": "使用结束"})
    assert result.status_code == 200, result.text

    page = client.get(history, headers=frontdesk_headers, params={"page_size": 1}).json()
    row = page["items"][0]
    assert row["id"] == room_use_id and row["order_no"] == booking["order_no"]
    assert row["ticket_no"] == ticket_no and row["room_number"] == first.json()["room_number"]
    assert row["contact_phone"] == contact_phone
    assert row["status"] == "COMPLETED"
    assert row["actual_start_at"] == booking["start_at"] and row["actual_end_at"] == booking["end_at"]
    assert datetime.fromisoformat(row["verified_at"]).date() < datetime.fromisoformat(row["actual_start_at"]).date()
    filtered = client.get(history, headers=frontdesk_headers, params={"code": ticket_no}).json()
    assert filtered["items"] == [row]
    phone_results = client.get(history, headers=frontdesk_headers, params={"code": "13800138000"}).json()
    assert phone_results["items"] == [row] and phone_results["total"] == 1
    legacy = client.get(history, headers=frontdesk_headers, params={"code": "DEV-ROOM-USE"}).json()["items"][0]
    assert legacy["room_number"] == "01" and legacy["verified_at"] is None
    assert legacy["contact_phone"] is None
