from sqlalchemy import select, func


def test_configured_catalog_has_six_merchants_and_23_real_products(client, db):
    from app.modules.dining.configure_catalog import configure_catalog
    from app.modules.dining.catalog import MERCHANT_CATALOG
    from app.modules.dining.models import Merchant, MenuItem
    from app.modules.dining.service import DiningService
    from test_dining import make_member, activate_room

    make_member(db)
    _, use = activate_room(db)
    food, order = DiningService.create_order(db, member_id=None, room_code=f"ROOM-{use.room.number}",
                                            items=[("menu-noodles", 1)])
    db.commit()
    configure_catalog(db)
    db.commit()
    response = client.get("/api/v1/dining/merchants")
    assert response.status_code == 200
    merchants = response.json()
    assert [row["name"] for row in merchants] == [row["name"] for row in MERCHANT_CATALOG]
    assert [row["description"] for row in merchants] == [row["description"] for row in MERCHANT_CATALOG]
    assert [row["item_count"] for row in merchants] == [4, 4, 3, 4, 4, 4]
    items = client.get("/api/v1/dining/menu").json()
    assert len(items) == 23
    assert all(item["price_cents"] > 0 and item["available"] for item in items)
    assert db.get(Merchant, "merchant-spring").active is False
    assert db.get(MenuItem, "menu-noodles").available is False
    historical = client.get(f"/api/v1/dining/orders/{order.order_no}")
    assert historical.status_code == 200
    assert historical.json()["items"][0]["name_snapshot"] == "暖汤荞麦面"
    assert historical.json()["amount_cents"] == 3800


def test_catalog_reapplication_is_idempotent_and_normal_startup_preserves_admin_prices(client, db):
    from app.modules.dining.configure_catalog import configure_catalog
    from app.modules.dining.models import Merchant, MenuItem
    from app.modules.seed import seed_development_data
    configure_catalog(db)
    configure_catalog(db)
    db.commit()
    assert db.scalar(select(func.count()).select_from(Merchant).where(Merchant.active.is_(True))) == 6
    assert db.scalar(select(func.count()).select_from(MenuItem).where(MenuItem.available.is_(True))) == 23
    product = db.get(MenuItem, "menu-laoli-1")
    product.price_cents = 1999
    db.commit()
    seed_development_data(db)
    assert db.get(MenuItem, "menu-laoli-1").price_cents == 1999
    assert db.get(Merchant, "merchant-spring").active is False
