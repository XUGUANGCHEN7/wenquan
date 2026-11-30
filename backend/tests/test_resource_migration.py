import os
from pathlib import Path
import subprocess
import sys

from sqlalchemy import inspect, text


def migrate(url, *args):
    return subprocess.run([sys.executable, "-m", "alembic", *args],
                          cwd=Path(__file__).resolve().parents[1],
                          env={**os.environ, "DATABASE_URL": url}, capture_output=True, text=True)


def test_upgrade_removes_legacy_storage_preserves_orders_and_releases_old_resources(client, db):
    url = db.bind.url.render_as_string(hide_password=False)
    # Reconstruct only the removed legacy schema on the isolated fixture database.
    with db.bind.begin() as conn:
        inspector = inspect(conn)
        if "cleaning_records" not in inspector.get_table_names():
            conn.execute(text("CREATE TABLE cleaning_records (id VARCHAR(64) PRIMARY KEY)"))
        for table in ("private_bookings", "room_uses"):
            if "cleaning_end_at" not in {c["name"] for c in inspector.get_columns(table)}:
                conn.execute(text(f"ALTER TABLE {table} ADD COLUMN cleaning_end_at DATETIME"))
        conn.execute(text("INSERT INTO cleaning_records (id) VALUES ('legacy-record')"))
        conn.execute(text("UPDATE room_uses SET status='CLEANING' WHERE id='room-use-demo'"))
        conn.execute(text("UPDATE lockers SET status='CLEANING' WHERE id='locker-001'"))
        conn.execute(text("INSERT INTO audit_events (id,actor,action,entity_type,entity_id,reason,request_id,created_at) "
                          "VALUES ('legacy-event','test','ROOM_CLEANING_STARTED','room_use','room-use-demo','清洁','test',CURRENT_TIMESTAMP)"))
        before = conn.execute(text("SELECT id,amount_cents,status FROM orders ORDER BY id")).all()
    for args in (("stamp", "b4c5d6e7f8a9"), ("upgrade", "head"), ("upgrade", "head")):
        result = migrate(url, *args)
        assert result.returncode == 0, result.stderr
    with db.bind.connect() as conn:
        assert "cleaning_records" not in inspect(conn).get_table_names()
        for table in ("private_bookings", "room_uses"):
            assert "cleaning_end_at" not in {c["name"] for c in inspect(conn).get_columns(table)}
        assert conn.execute(text("SELECT id,amount_cents,status FROM orders ORDER BY id")).all() == before
        assert conn.execute(text("SELECT status FROM room_uses WHERE id='room-use-demo'")).scalar() == "COMPLETED"
        assert conn.execute(text("SELECT status FROM private_bookings WHERE id='booking-demo-room-use'")).scalar() == "COMPLETED"
        assert conn.execute(text("SELECT COUNT(*) FROM audit_events WHERE id='legacy-event'")).scalar() == 0
        assert conn.execute(text("SELECT status FROM lockers WHERE id='locker-001'")).scalar() == "FREE"
        assert conn.execute(text("PRAGMA foreign_key_check")).all() == []


def test_fresh_database_upgrade_matches_current_schema(tmp_path):
    from sqlalchemy import create_engine
    from app.models import Base

    url = f"sqlite+pysqlite:///{tmp_path / 'fresh.sqlite3'}"
    result = migrate(url, "upgrade", "head")
    assert result.returncode == 0, result.stderr
    engine = create_engine(url)
    with engine.connect() as conn:
        inspector = inspect(conn)
        assert set(inspector.get_table_names()) == set(Base.metadata.tables) | {"alembic_version"}
        for table in Base.metadata.tables.values():
            assert {c['name'] for c in inspector.get_columns(table.name)} == set(table.columns.keys())
        assert conn.execute(text("PRAGMA foreign_key_check")).all() == []
    result = migrate(url, "downgrade", "b4c5d6e7f8a9")
    assert result.returncode != 0 and "restore a pre-upgrade backup" in result.stderr
    engine.dispose()
