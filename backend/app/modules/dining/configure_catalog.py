"""Explicit development catalog replacement; retains historical rows."""
from sqlalchemy import select
from app.modules.dining.catalog import MERCHANT_CATALOG
from app.modules.dining.models import Merchant, MenuItem
from app.modules.audit import audit
from app.modules.common import new_id


def configure_catalog(session):
    ids = {row["id"] for row in MERCHANT_CATALOG}
    old = session.scalars(select(Merchant).where(Merchant.active.is_(True))).all()
    for merchant in old:
        if merchant.id not in ids:
            merchant.active = False
    for item in session.scalars(select(MenuItem).where(MenuItem.merchant_id.not_in(ids))).all():
        item.available = False
    for index, definition in enumerate(MERCHANT_CATALOG):
        merchant = session.get(Merchant, definition["id"])
        if merchant is None:
            merchant = Merchant(id=definition["id"], name=definition["name"], active=True, sort_order=index)
            session.add(merchant)
        else:
            merchant.name = definition["name"]
            merchant.active = True
        session.flush()
        for product in definition["items"]:
            item = session.get(MenuItem, product["id"])
            if item is None:
                item = MenuItem(id=product["id"], merchant_id=merchant.id,
                                name=product["name"], price_cents=product["price_cents"], stock=None)
                session.add(item)
            item.name = product["name"]
            item.category = product["category"]
            item.price_cents = product["price_cents"]
            item.available = True
    session.flush()
    audit(session, actor="admin", action="DINING_CATALOG_CONFIGURED", entity_type="dining_catalog",
          entity_id="six-merchants-v1", before=",".join(row.id for row in old),
          after=",".join(row["id"] for row in MERCHANT_CATALOG),
          reason="用户指定六家商家和参考商品，授权配置初始售价；旧记录停用保留", request_id=new_id("catalog"))


if __name__ == "__main__":
    import sqlite3
    from datetime import datetime
    from pathlib import Path
    import app.models  # noqa: F401
    from app.core.config import get_settings
    from app.core.database import engine, SessionLocal
    if get_settings().is_production or engine.url.get_backend_name() != "sqlite":
        raise SystemExit("This command only applies to the local development SQLite database")
    database = Path(engine.url.database).resolve()
    backup = database.with_name(database.name + ".backup-six-merchants-" + datetime.now().strftime("%Y%m%d-%H%M%S"))
    with sqlite3.connect(str(database)) as source, sqlite3.connect(str(backup)) as destination:
        source.backup(destination)
    with SessionLocal() as session:
        configure_catalog(session)
        session.commit()
    print(f"Backup: {backup}")
    print("Configured 6 active merchants and 23 products; historical rows retained")
