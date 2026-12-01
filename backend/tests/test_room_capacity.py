from datetime import timedelta


PATH = "/api/v1/operations/rooms"


def test_resize_updates_board_booking_and_dining(client, admin_headers, frontdesk_headers):
    from app.modules.common import utcnow

    def resize(total):
        return client.put(f"{PATH}/capacity", headers=admin_headers, json={"total": total})

    def numbers():
        return [item["number"] for item in client.get(f"{PATH}/board", headers=frontdesk_headers).json()]

    day = (utcnow() + timedelta(days=4)).date()
    for total in (19, 12, 19, 19):
        result = resize(total)
        assert result.status_code == 200, result.text
        assert numbers() == [f"{i:02d}" for i in range(1, total + 1)]
        assert client.get("/api/v1/rooms/availability", params={"visit_date": day, "slots": "0"}).json()["available"] == total
        dining = client.get("/api/v1/dining/rooms").json()
        assert [item["room_number"] for item in dining] == numbers()
        context = client.get("/api/v1/dining/room-context/ROOM-19")
        assert context.status_code == (404 if total == 12 else 200)

    assert client.put(f"{PATH}/capacity", headers=frontdesk_headers, json={"total": 12}).status_code == 403
    assert resize(-1).status_code == 422


def test_shrink_rejects_held_bookings_and_unfinished_uses_atomically(client, db, admin_headers):
    from app.modules.common import utcnow
    from app.modules.rooms.service import RoomService

    now = utcnow()
    booking, _ = RoomService.create_booking(db, member_id="member-demo", visit_date=now.date(),
                                             slot_indices=[1], expected_arrival_at=now)
    booking.internal_room_id = "room-16"
    db.commit()
    conflict = client.put(f"{PATH}/capacity", headers=admin_headers, json={"total": 15})
    assert conflict.status_code == 409 and "16" in conflict.text
    assert len(client.get(f"{PATH}/board", headers=admin_headers).json()) == 17
    booking.expires_at = now - timedelta(minutes=1)
    db.commit()
    assert client.put(f"{PATH}/capacity", headers=admin_headers, json={"total": 15}).status_code == 200
    assert client.put(f"{PATH}/capacity", headers=admin_headers, json={"total": 0}).status_code == 409


def test_capacity_conflicts_and_restore_keep_history(client, db, admin_headers):
    from app.modules.rooms.models import RoomUse

    def resize(total, previous):
        return client.put(f"{PATH}/capacity", headers=admin_headers,
                          json={"total": total, "previous_total": previous})

    assert resize(16, 18).status_code == 409
    path = f"{PATH}/room-17/maintenance"
    assert client.post(path, headers=admin_headers, json={"enabled": True}).status_code == 200
    assert resize(16, 17).status_code == 409
    assert client.post(path, headers=admin_headers, json={"enabled": False}).status_code == 200
    assert client.post(f"{PATH}/uses/room-use-demo/finish", headers=admin_headers, json={}).status_code == 200
    assert resize(0, 17).status_code == 200
    assert client.get(f"{PATH}/board", headers=admin_headers).json() == []
    assert client.post(path, headers=admin_headers, json={"enabled": True}).status_code == 404
    assert resize(17, 0).status_code == 200
    assert db.get(RoomUse, "room-use-demo").room.number == "01"
    assert db.get(RoomUse, "room-use-demo").status == "COMPLETED"
