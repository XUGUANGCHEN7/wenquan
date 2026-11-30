from datetime import datetime, timedelta

import pytest
from sqlalchemy import inspect, select

from test_access import prepare, succeed_issue
from test_rooms import create_booking
from test_wallet_identity import make_member


def test_booking_can_end_exactly_when_maintenance_starts(db):
    from app.modules.rooms.models import Room, RoomBlock
    from app.modules.rooms.service import RoomService

    make_member(db, "member-rooms")
    end = datetime(2026, 11, 3, 12)
    for room in db.scalars(select(Room)):
        db.add(RoomBlock(id=f"after-{room.id}", room_id=room.id, start_at=end,
                         end_at=end + timedelta(hours=1), kind="MAINTENANCE", reason="maintenance"))
    db.flush()
    assert RoomService.availability(db, end.date(), [0]) == 17
    booking, _ = create_booking(db)
    assert booking.end_at == end
    assert RoomService._available(db, booking.internal_room_id, end - timedelta(minutes=1),
                                  end + timedelta(minutes=1), now=end) is False


def test_current_schema_and_api_have_only_usage_times(client, db, frontdesk_headers):
    schema = inspect(db.bind)
    assert "cleaning_records" not in schema.get_table_names()
    for table in ("private_bookings", "room_uses"):
        assert "cleaning_end_at" not in {column["name"] for column in schema.get_columns(table)}
    assert not any("cleaning" in path or "cleaned" in path for path in client.app.openapi()["paths"])
    board = client.get("/api/v1/operations/rooms/board", headers=frontdesk_headers).json()
    assert all("cleaning_end_at" not in room for room in board)


def test_unfinished_stay_keeps_room_unavailable_after_its_ticket_end(db):
    from app.modules.rooms.service import RoomService

    make_member(db, "member-rooms")
    booking, _ = create_booking(db)
    booking.status = "CONFIRMED"
    use = RoomService.assign_booking(db, booking.id, actual_start=datetime(2026, 11, 3, 10),
                                    operator="test", reason="arrival", request_id="overrun")
    # Ticket and actual use are venue wall times; the expiry clock remains UTC.
    assert not RoomService._available(db, use.room_id, datetime(2026, 11, 3, 12, 30),
        datetime(2026, 11, 3, 14, 30), now=datetime(2026, 11, 3, 5), exclude_booking_id=booking.id)
    assert not RoomService._available(db, use.room_id, use.actual_end_at,
        use.actual_end_at + timedelta(hours=2), now=datetime(2026, 11, 3, 5), exclude_booking_id=booking.id)
    RoomService.finish_use(db, use.id, operator="test", reason="departed", request_id="overrun-finish")
    assert RoomService._available(db, use.room_id, use.actual_end_at,
        use.actual_end_at + timedelta(hours=2), now=datetime(2026, 11, 3, 5))


@pytest.mark.parametrize("result,expected", [("SUCCEEDED", "FREE"), ("FAILED", "FREE"), ("UNKNOWN", "AWAITING_CARD_CLEAR")])
def test_returned_locker_waits_for_definite_device_result(db, result, expected):
    from app.modules.access.models import Locker, LockerReservation
    from app.modules.access.service import AccessService
    from app.modules.devices.service import DeviceService
    from app.modules.payments.service import PaymentService

    _, group, order = prepare(db)
    payment = PaymentService.create_payment(db, order.order_no, "member-access", "WECHAT")
    PaymentService.confirm_mock(db, payment.payment_no, member_id="member-access", mock_enabled=True)
    binding, task = AccessService.issue_card(db, group.deposits[0].id, card_id="card-01",
                                             operator="frontdesk", request_id="issue-resource")
    succeed_issue(db, task)
    _, _, clear = AccessService.return_card(db, binding.id, operator="frontdesk",
                                           reason="returned", request_id="return-resource")
    locker = db.get(Locker, binding.locker_id)
    assert locker.status == "AWAITING_CARD_CLEAR"
    DeviceService.claim(db, clear.id, worker_id="resource-worker", reader_id="resource-reader")
    DeviceService.start(db, clear.id, worker_id="resource-worker")
    DeviceService.report(db, clear.id, worker_id="resource-worker", result=result)
    assert locker.status == expected
    reservation = db.scalar(select(LockerReservation).where(LockerReservation.binding_id == binding.id))
    assert reservation.status == ("RELEASED" if expected == "FREE" else "CONFIRMED")
    DeviceService.report(db, clear.id, worker_id="resource-worker", result=result)
    assert locker.status == expected
