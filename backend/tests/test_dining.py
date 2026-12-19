from datetime import timedelta

import pytest
from sqlalchemy import select

from test_wallet_identity import make_member as make_member_base


def make_member(db):
    return make_member_base(db, "member-dining")


def activate_room(db, member_id="member-dining", slot=0):
    from app.modules.common import utcnow
    from app.modules.rooms.service import RoomService

    now = utcnow()
    booking, _ = RoomService.create_booking(
        db, member_id=member_id, visit_date=now.date(), slot_indices=[slot], expected_arrival_at=now
    )
    booking.status = "CONFIRMED"
    use = RoomService.assign_booking(
        db, booking.id, actual_start=now - timedelta(minutes=10), operator="test",
        reason="test active room", request_id=f"activate-{booking.id}",
    )
    return booking, use


def test_room_dining_ignores_occupancy_and_respects_maintenance(client, db):
    from app.modules.common import utcnow
    from app.modules.rooms.models import Room, RoomBlock, RoomUse

    path = "/api/v1/dining"
    payload = {"room_code": "ROOM-01", "items": [{"menu_item_id": "menu-noodles", "quantity": 1}]}

    def check(expected):
        rooms = {room["room_code"]: room["can_order"] for room in client.get(f"{path}/rooms").json()}
        assert rooms["ROOM-01"] is expected
        assert rooms["ROOM-02"] is True
        assert client.get(f"{path}/room-context/ROOM-01").json()["can_order"] is expected
        result = client.post(f"{path}/orders", json=payload)
        assert result.status_code == (201 if expected else 409), result.text
        if not expected:
            assert result.json()["code"] == "ROOM_NOT_AVAILABLE"

    check(True)
    room = db.get(Room, "room-01")
    room.active = False
    db.commit()
    check(False)
    room.active = True
    now = utcnow()
    block = RoomBlock(id="dining-maintenance", room_id=room.id, kind="MAINTENANCE",
                      reason="test", start_at=now - timedelta(minutes=1), end_at=now + timedelta(minutes=1))
    db.add(block)
    db.commit()
    check(False)
    db.delete(block)
    use = db.get(RoomUse, "room-use-demo")
    use.actual_end_at = utcnow()
    db.commit()
    check(True)


def test_visitor_payment_queues_once_with_server_price_snapshot(db):
    from app.modules.dining.models import FoodOrder, MenuItem
    from app.modules.dining.service import DiningService
    from app.modules.payments.service import PaymentService

    make_member(db)
    _, use = activate_room(db)
    food, order = DiningService.create_order(
        db, member_id=None, room_code=f"ROOM-{use.room.number}", items=[("menu-noodles", 2)]
    )
    assert order.member_id is None
    assert order.amount_cents == 7_600
    assert food.room_id == use.room_id and food.room_use_id is None
    payment = PaymentService.create_payment(db, order.order_no, None, "WECHAT")
    first = PaymentService.confirm_mock(db, payment.payment_no, member_id=None, mock_enabled=True)
    db.commit()
    assert first.status == "SUCCESS"
    assert food.fulfillment_status == "QUEUED"
    assert db.get(MenuItem, "menu-noodles").stock == 98

    PaymentService.confirm_mock(db, payment.payment_no, member_id=None, mock_enabled=True)
    assert db.get(MenuItem, "menu-noodles").stock == 98
    assert db.get(FoodOrder, food.id).queued_at == food.queued_at

    from app.core.errors import ApiError
    from app.modules.payments.refunds import RefundService

    with pytest.raises(ApiError, match="manual policy"):
        RefundService.request_for_order(db, order.order_no, reason="food policy pending")


def test_paid_food_order_queues_print_ticket_task_once(db):
    from app.modules.devices.models import DeviceTask
    from app.modules.dining.service import DiningService
    from app.modules.payments.service import PaymentService

    make_member(db)
    _, use = activate_room(db)
    food, order = DiningService.create_order(
        db, member_id=None, room_code=f"ROOM-{use.room.number}", items=[("menu-noodles", 2)]
    )
    payment = PaymentService.create_payment(db, order.order_no, None, "WECHAT")
    PaymentService.confirm_mock(db, payment.payment_no, member_id=None, mock_enabled=True)

    tasks = db.scalars(select(DeviceTask).where(DeviceTask.task_type == "PRINT_FOOD_TICKET")).all()
    assert len(tasks) == 1
    task = tasks[0]
    assert task.status == "PENDING"
    assert task.payload["pickup_no"] == f"Q{food.pickup_number:04d}"
    assert task.payload["merchant_name"] == "山泉食坊"
    assert task.payload["location"] == f"{use.room.number} 号私汤房"
    assert task.payload["items"] == [
        {"name": "暖汤荞麦面", "quantity": 2, "unit_price_cents": 3_800}]
    assert task.payload["amount_cents"] == 7_600

    PaymentService.confirm_mock(db, payment.payment_no, member_id=None, mock_enabled=True)
    assert len(db.scalars(select(DeviceTask).where(DeviceTask.task_type == "PRINT_FOOD_TICKET")).all()) == 1


def test_reprint_endpoint_requires_paid_order_and_queues_new_task(client, merchant_headers):
    created = client.post("/api/v1/dining/orders", json={
        "dining_scene": "PUBLIC_RESTAURANT", "fulfillment_target": "到店取餐",
        "items": [{"menu_item_id": "menu-noodles", "quantity": 1}],
    })
    body = created.json()
    denied = client.post(f"/api/v1/operations/dining/orders/{body['food_order_id']}/print",
                         headers=merchant_headers)
    assert denied.status_code == 409

    payment = client.post(f"/api/v1/orders/{body['order_no']}/payments", json={"method": "wechat"})
    client.post(f"/api/v1/payments/{payment.json()['payment_no']}/mock-confirm")
    printed = client.post(f"/api/v1/operations/dining/orders/{body['food_order_id']}/print",
                          headers=merchant_headers)
    assert printed.status_code == 200
    assert printed.json()["status"] == "PENDING"


def test_legacy_order_still_delivers_to_its_room_after_guest_change(db):
    from app.modules.dining.service import DiningService
    from app.modules.payments.models import Order
    from app.modules.payments.service import PaymentService
    from app.modules.rooms.models import Room, RoomBlock
    from app.modules.rooms.service import RoomService

    make_member(db)
    first_booking, old_use = activate_room(db)
    food, order = DiningService.create_order(
        db, member_id=None, room_code=f"ROOM-{old_use.room.number}", items=[("menu-noodles", 1)]
    )
    food.room_use_id = old_use.id  # Orders created before room-based delivery recorded the stay.
    payment = PaymentService.create_payment(db, order.order_no, None, "WECHAT")
    old_use.status = "COMPLETED"
    first_booking.status = "COMPLETED"

    rooms = db.scalars(select(Room).where(Room.id != old_use.room_id)).all()
    for room in rooms:
        db.add(RoomBlock(id=f"dining-block-{room.id}", room_id=room.id,
                         start_at=old_use.actual_start_at - timedelta(days=1),
                         end_at=old_use.actual_end_at + timedelta(days=1), reason="test", kind="MANUAL"))
    db.flush()
    second_booking, new_use = activate_room(db, slot=1)
    assert new_use.room_id == old_use.room_id
    assert new_use.id != food.room_use_id

    PaymentService.confirm_mock(db, payment.payment_no, member_id=None, mock_enabled=True)
    db.commit()
    assert food.fulfillment_status == "QUEUED"
    assert db.get(Order, order.id).status == "PAID"
    assert food.room_id == old_use.room_id and food.queued_at is not None


def test_inactive_merchant_cannot_receive_new_food_order(db):
    from app.core.errors import ApiError
    from app.modules.dining.models import Merchant
    from app.modules.dining.service import DiningService

    make_member(db)
    _, use = activate_room(db)
    db.get(Merchant, "merchant-spring").active = False
    db.flush()
    with pytest.raises(ApiError, match="Merchant is not accepting orders"):
        DiningService.create_order(
            db, member_id=None, room_code=f"ROOM-{use.room.number}", items=[("menu-noodles", 1)]
        )


def test_room_taken_out_of_service_before_payment_is_not_queued(db):
    from app.modules.dining.service import DiningService
    from app.modules.payments.service import PaymentService
    from app.modules.rooms.models import Room

    food, order = DiningService.create_order(
        db, member_id=None, room_code="ROOM-02", items=[("menu-noodles", 1)],
    )
    payment = PaymentService.create_payment(db, order.order_no, None, "WECHAT")
    db.get(Room, "room-02").active = False
    db.flush()

    PaymentService.confirm_mock(db, payment.payment_no, member_id=None, mock_enabled=True)
    assert food.fulfillment_status == order.status == "EXCEPTION"
    assert food.queued_at is None


def test_private_room_order_still_requires_room_code(db):
    from app.core.errors import ApiError
    from app.modules.dining.service import DiningService

    make_member(db)
    with pytest.raises(ApiError, match="require a room code"):
        DiningService.create_order(db, member_id=None, room_code=None, items=[("menu-noodles", 1)])


def test_public_restaurant_order_pays_and_queues_without_room_binding(db):
    from app.modules.dining.models import FoodOrder, MenuItem
    from app.modules.dining.service import DiningService
    from app.modules.payments.service import PaymentService

    make_member(db)
    food, order = DiningService.create_order(
        db, member_id=None, room_code=None, items=[("menu-noodles", 1)],
        dining_scene="PUBLIC_RESTAURANT", fulfillment_target="到店取餐",
    )
    assert order.member_id is None
    assert order.amount_cents == 3_800
    assert food.dining_scene == "PUBLIC_RESTAURANT"
    assert food.room_use_id is None and food.room_id is None
    assert food.fulfillment_target == "到店取餐"

    payment = PaymentService.create_payment(db, order.order_no, None, "WECHAT")
    PaymentService.confirm_mock(db, payment.payment_no, member_id=None, mock_enabled=True)
    db.commit()
    assert food.fulfillment_status == "QUEUED"
    assert db.get(FoodOrder, food.id).queued_at is not None
    assert db.get(MenuItem, "menu-noodles").stock == 99


def test_public_restaurant_order_rejects_room_code_and_inactive_merchant(db):
    from app.core.errors import ApiError
    from app.modules.dining.models import Merchant
    from app.modules.dining.service import DiningService

    make_member(db)
    with pytest.raises(ApiError, match="must not carry a room code"):
        DiningService.create_order(
            db, member_id=None, room_code="ROOM-01", items=[("menu-noodles", 1)],
            dining_scene="PUBLIC_RESTAURANT",
        )
    db.get(Merchant, "merchant-spring").active = False
    db.flush()
    with pytest.raises(ApiError, match="Merchant is not accepting orders"):
        DiningService.create_order(
            db, member_id=None, room_code=None, items=[("menu-noodles", 1)],
            dining_scene="PUBLIC_RESTAURANT",
        )


def test_public_restaurant_guest_payment_flow_via_api(client, merchant_headers):
    created = client.post("/api/v1/dining/orders", json={
        "dining_scene": "PUBLIC_RESTAURANT", "fulfillment_target": "到店取餐",
        "items": [{"menu_item_id": "menu-noodles", "quantity": 2}],
    })
    assert created.status_code == 201
    body = created.json()
    assert body["dining_scene"] == "PUBLIC_RESTAURANT"
    assert body["room_number"] is None
    assert body["location_label"] == "到店取餐"
    order_no = body["order_no"]

    payment = client.post(f"/api/v1/orders/{order_no}/payments", json={"method": "wechat"})
    assert payment.status_code == 201
    confirmed = client.post(f"/api/v1/payments/{payment.json()['payment_no']}/mock-confirm")
    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "success"

    detail = client.get(f"/api/v1/dining/orders/{order_no}")
    assert detail.status_code == 200
    assert detail.json()["fulfillment_status"] == "QUEUED"

    queue = client.get("/api/v1/operations/dining/orders", headers=merchant_headers)
    assert queue.status_code == 200
    entry = next(item for item in queue.json() if item["order_no"] == order_no)
    assert entry["dining_scene"] == "PUBLIC_RESTAURANT"
    assert entry["location_label"] == "到店取餐"


def test_empty_room_can_be_selected_by_code_and_ordered_through_payment(client, db, merchant_headers):
    from app.modules.dining.models import RoomQrCode

    path = "/api/v1/dining"
    rooms = client.get(f"{path}/rooms").json()
    assert rooms and all(room["can_order"] for room in rooms)
    missing_room = client.post("/api/v1/dining/orders", json={
        "dining_scene": "PRIVATE_ROOM", "items": [{"menu_item_id": "menu-noodles", "quantity": 1}],
    })
    assert missing_room.status_code == 422
    assert missing_room.json()["code"] == "ROOM_CODE_REQUIRED"

    context = client.get(f"{path}/room-context/ROOM-17").json()
    assert context["can_order"] is True and context["room_number"] == "17"
    payload = {"room_code": context["room_code"], "items": [{"menu_item_id": "menu-noodles", "quantity": 1}]}
    created = client.post(f"{path}/orders", json=payload)
    assert created.status_code == 201, created.text
    order_no = created.json()["order_no"]
    payment = client.post(f"/api/v1/orders/{order_no}/payments", json={"method": "wechat"})
    assert payment.status_code == 201, payment.text
    assert client.post(f"/api/v1/payments/{payment.json()['payment_no']}/mock-confirm").status_code == 200
    queue = client.get("/api/v1/operations/dining/orders", headers=merchant_headers).json()
    entry = next(item for item in queue if item["order_no"] == order_no)
    assert entry["fulfillment_status"] == "QUEUED" and entry["room_number"] == "17"

    qr = db.scalar(select(RoomQrCode).where(RoomQrCode.code == "ROOM-17"))
    qr.active = False
    db.commit()
    assert client.get(f"{path}/room-context/ROOM-17").status_code == 404
    assert client.post(f"{path}/orders", json=payload).status_code == 404
