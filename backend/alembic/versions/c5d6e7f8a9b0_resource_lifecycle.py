"""Remove retired resource workflow storage and normalize existing resources.

Legacy identifiers below are used exclusively to upgrade existing databases.
"""
from datetime import timedelta
import re

from alembic import op
import sqlalchemy as sa

revision = "c5d6e7f8a9b0"
down_revision = "b4c5d6e7f8a9"
branch_labels = None
depends_on = None

LEGACY_STATES = ("PENDING_CLEANING", "CLEANING")
LEGACY_TEXT = re.compile(r"pending_cleaning|cleaning(?:_end_at|_records)?|cleaned|清洁|保洁|清扫|打扫", re.I)


def migrate_connection(connection):
    """Also supports older local snapshots without adding unrelated schema."""
    metadata = sa.MetaData()
    metadata.reflect(bind=connection)
    tables = metadata.tables
    uses = tables.get("room_uses")
    bookings = tables.get("private_bookings")
    if uses is not None:
        ended_ids = list(connection.scalars(sa.select(uses.c.booking_id).where(uses.c.status.in_(LEGACY_STATES))))
        connection.execute(uses.update().where(uses.c.status.in_(LEGACY_STATES)).values(status="COMPLETED"))
        if bookings is not None and ended_ids:
            connection.execute(bookings.update().where(bookings.c.id.in_(ended_ids)).values(status="COMPLETED"))

    lockers = tables.get("lockers")
    bindings = tables.get("card_bindings")
    reservations = tables.get("locker_reservations")
    if lockers is not None:
        for locker_id in list(connection.scalars(sa.select(lockers.c.id).where(lockers.c.status.in_(LEGACY_STATES)))):
            binding = connection.execute(sa.select(bindings).where(bindings.c.locker_id == locker_id)
                .order_by(bindings.c.created_at.desc()).limit(1)).mappings().first() if bindings is not None else None
            # A definite recovery result is required before reusing an assigned locker.
            released = binding is None or binding["status"] in ("CLEARED", "CLEAR_FAILED")
            connection.execute(lockers.update().where(lockers.c.id == locker_id).values(
                status="FREE" if released else "AWAITING_CARD_CLEAR"))
            if released and reservations is not None:
                connection.execute(reservations.update().where(reservations.c.locker_id == locker_id).values(status="RELEASED"))

    blocks = tables.get("room_blocks")
    if blocks is not None:
        connection.execute(blocks.delete().where(blocks.c.kind.in_(LEGACY_STATES)))
        extensions = tables.get("room_extensions")
        if extensions is not None:
            for row in connection.execute(sa.select(extensions)).mappings():
                block = connection.execute(sa.select(blocks).where(
                    blocks.c.id == f"extension-hold-{row['id']}", blocks.c.kind == "EXTENSION_HOLD")).mappings().first()
                if block:
                    connection.execute(blocks.update().where(blocks.c.id == block["id"]).values(
                        end_at=block["start_at"] + timedelta(minutes=row["minutes"])))

    events = tables.get("audit_events")
    if events is not None:
        for event in connection.execute(sa.select(events)).mappings().all():
            if LEGACY_TEXT.search(event["action"]) or LEGACY_TEXT.search(event["entity_type"]):
                connection.execute(events.delete().where(events.c.id == event["id"]))
                continue
            changes = {}
            for column in events.columns:
                value = event[column.name]
                if isinstance(value, str) and LEGACY_TEXT.search(value):
                    if column.name in ("before_status", "after_status") and value in LEGACY_STATES:
                        changes[column.name] = "COMPLETED" if event["entity_type"] == "room_use" else "AWAITING_CARD_CLEAR"
                    else:
                        changes[column.name] = LEGACY_TEXT.sub("retired", value)
            if changes:
                connection.execute(events.update().where(events.c.id == event["id"]).values(**changes))

    configs = tables.get("business_configs")
    if configs is not None:
        for row in connection.execute(sa.select(configs)).mappings().all():
            if LEGACY_TEXT.search(row["key"]) or LEGACY_TEXT.search(row["description"] or ""):
                connection.execute(configs.delete().where(configs.c.key == row["key"]))

    records = tables.get("cleaning_records")
    if records is not None:
        records.drop(bind=connection)
    quote = connection.dialect.identifier_preparer.quote
    for table_name in ("private_bookings", "room_uses"):
        if table_name in tables and "cleaning_end_at" in tables[table_name].c:
            connection.exec_driver_sql(f"ALTER TABLE {quote(table_name)} DROP COLUMN {quote('cleaning_end_at')}")


def upgrade():
    migrate_connection(op.get_bind())


def downgrade():
    raise RuntimeError("Removed historical records cannot be reconstructed; restore a pre-upgrade backup.")
