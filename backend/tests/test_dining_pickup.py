import re

import pytest
from sqlalchemy import select

from test_dining import activate_room, make_member


@pytest.mark.parametrize("scene", ["PRIVATE_ROOM", "PUBLIC_RESTAURANT"])
def test_dining_details_are_saved_and_shared_with_merchant(client, db, merchant_headers, scene):
    from app.modules.devices.models import DeviceTask

    remark = "少辣，不放香菜"
    payload = {"dining_scene": scene, "items": [{"menu_item_id": "menu-noodles", "quantity": 1}],
               "utensils": 3, "remark": f"  {remark}  "}
    if scene == "PRIVATE_ROOM":
        make_member(db)
        _, use = activate_room(db)
        payload["room_code"] = f"ROOM-{use.room.number}"
        db.commit()
    created = client.post("/api/v1/dining/orders", json=payload)
    assert created.status_code == 201
    order = created.json()
    assert re.fullmatch(r"Q\d{4,}", order["pickup_no"])
    assert order["utensils"] == (3 if scene == "PRIVATE_ROOM" else None)
    assert order["remark"] == remark
    order_no = order["order_no"]
    payment = client.post(f"/api/v1/orders/{order_no}/payments", json={"method": "wechat"})
    payment_no = payment.json()["payment_no"]
    for _ in range(2):
        assert client.post(f"/api/v1/payments/{payment_no}/mock-confirm").status_code == 200
    detail = client.get(f"/api/v1/dining/orders/{order_no}").json()
    assert detail["pickup_no"] == order["pickup_no"]
    assert detail["utensils"] == order["utensils"]
    assert detail["remark"] == remark
    queue = client.get("/api/v1/operations/dining/orders", headers=merchant_headers).json()
    entry = next(item for item in queue if item["order_no"] == order_no)
    assert entry["pickup_no"] == order["pickup_no"]
    assert entry["utensils"] == order["utensils"]
    assert entry["remark"] == remark

    printed = client.post(f"/api/v1/operations/dining/orders/{entry['id']}/print", headers=merchant_headers)
    assert printed.status_code == 200
    tasks = db.scalars(select(DeviceTask).where(DeviceTask.task_type == "PRINT_FOOD_TICKET")).all()
    assert [task.payload["remark"] for task in tasks] == [remark, remark]


def test_optional_remark_and_length_limit(client):
    payload = {"dining_scene": "PUBLIC_RESTAURANT", "items": [{"menu_item_id": "menu-noodles", "quantity": 1}]}
    for fields in ({}, {"remark": None}, {"remark": "   "}):
        response = client.post("/api/v1/dining/orders", json={**payload, **fields})
        assert response.status_code == 201
        assert response.json()["remark"] is None
    remark = "少辣" * 30
    accepted = client.post("/api/v1/dining/orders", json={**payload, "remark": remark})
    assert accepted.status_code == 201
    assert accepted.json()["remark"] == remark
    rejected = client.post("/api/v1/dining/orders", json={**payload, "remark": remark + "！"})
    assert rejected.status_code == 422


def test_separate_orders_receive_distinct_pickup_numbers(client):
    payload = {"dining_scene": "PUBLIC_RESTAURANT", "items": [{"menu_item_id": "menu-noodles", "quantity": 1}]}
    first = client.post("/api/v1/dining/orders", json=payload).json()
    second = client.post("/api/v1/dining/orders", json=payload).json()
    assert first["pickup_no"] != second["pickup_no"]
    assert client.get(f"/api/v1/dining/orders/{first['order_no']}").json()["pickup_no"] == first["pickup_no"]


@pytest.mark.parametrize("utensils", [-1, 11, 1.5])
def test_invalid_utensil_counts_are_rejected(client, utensils):
    response = client.post("/api/v1/dining/orders", json={
        "dining_scene": "PUBLIC_RESTAURANT", "utensils": utensils,
        "items": [{"menu_item_id": "menu-noodles", "quantity": 1}],
    })
    assert response.status_code == 422
