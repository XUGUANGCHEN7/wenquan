import os
from pathlib import Path
import subprocess
import sys

from sqlalchemy import inspect, text


def test_remark_upgrade_preserves_orders_without_notes(client, db):
    payload = {"dining_scene": "PUBLIC_RESTAURANT", "items": [{"menu_item_id": "menu-noodles", "quantity": 1}]}
    old = client.post("/api/v1/dining/orders", json=payload).json()
    env = {**os.environ, "DATABASE_URL": db.bind.url.render_as_string(hide_password=False)}
    root = Path(__file__).resolve().parents[1]
    for command, target in [("stamp", "d1e2f3a4b5c6"), ("downgrade", "c7d8e9f0a1b2"), ("upgrade", "head")]:
        result = subprocess.run([sys.executable, "-m", "alembic", command, target],
                                cwd=root, env=env, capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
        if command == "downgrade":
            assert "remark" not in {col["name"] for col in inspect(db.bind).get_columns("food_orders")}
    assert client.get(f"/api/v1/dining/orders/{old['order_no']}").json() == old
    assert old["remark"] is None
    new = client.post("/api/v1/dining/orders", json={**payload, "remark": "不要葱"}).json()
    assert client.get(f"/api/v1/dining/orders/{new['order_no']}").json()["remark"] == "不要葱"


def test_pickup_migration_preserves_old_orders_and_allocates_after_backfill(client, db):
    payload = {"dining_scene": "PUBLIC_RESTAURANT", "items": [{"menu_item_id": "menu-noodles", "quantity": 1}]}
    first = client.post("/api/v1/dining/orders", json=payload).json()
    second = client.post("/api/v1/dining/orders", json=payload).json()
    url = db.bind.url.render_as_string(hide_password=False)
    root = Path(__file__).resolve().parents[1]
    env = {**os.environ, "DATABASE_URL": url}
    # Test startup creates the current metadata directly, so mark its version first.
    for command, target in [("stamp", "b4c5d6e7f8a9"), ("downgrade", "e1f2a3b4c5d6"), ("upgrade", "head")]:
        result = subprocess.run([sys.executable, "-m", "alembic", command, target],
                                cwd=root, env=env, capture_output=True, text=True)
        assert result.returncode == 0, result.stderr
    details = [client.get(f"/api/v1/dining/orders/{row['order_no']}").json() for row in [first, second]]
    assert {row["pickup_no"] for row in details} == {"Q0001", "Q0002"}
    assert all(row["amount_cents"] == 3800 and row["items"][0]["quantity"] == 1 for row in details)
    new_order = client.post("/api/v1/dining/orders", json=payload).json()
    assert new_order["pickup_no"] == "Q0003"
    assert db.execute(text("SELECT count(*) FROM food_order_items")).scalar_one() == 3
