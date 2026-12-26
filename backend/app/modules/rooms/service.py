from datetime import date, datetime, time, timedelta

from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.modules.audit import audit
from app.modules.catalog.models import BusinessConfig
from app.modules.common import new_business_no, new_id, utcnow
from app.modules.payments.models import AuditEvent, Order
from app.modules.rooms.models import PrivateBooking, Room, RoomBlock, RoomUse

SLOT_TIMES = (
    (time(10, 0), time(12, 0)), (time(12, 30), time(14, 30)),
    (time(15, 0), time(17, 0)), (time(17, 30), time(19, 30)),
    (time(20, 0), time(22, 0)),
)
ACTIVE_BOOKING_STATES = ("CONFIRMED", "IN_USE")


class RoomService:
    @staticmethod
    def assignment_recorded_at():
        # Assignment is recorded at the operation time, independent of the room use interval.
        return (
            select(func.min(AuditEvent.created_at))
            .where(AuditEvent.action == "ROOM_ASSIGNED", AuditEvent.entity_type == "private_booking",
                   AuditEvent.entity_id == PrivateBooking.id)
            .correlate(PrivateBooking)
            .scalar_subquery()
        )

    @staticmethod
    def resize(session: Session, total: int, *, previous_total: int | None, operator: str, request_id: str):
        from app.modules.dining.models import RoomQrCode

        rooms = session.scalars(select(Room).order_by(func.length(Room.number), Room.number).with_for_update()).all()
        current = [room for room in rooms if room.in_inventory]
        before = len(current)
        if total == before:
            return
        if previous_total is not None and before != previous_total:
            raise ApiError(409, "ROOM_COUNT_CHANGED", "房间总数已被修改，请刷新房态后重试")
        if total < before:
            withdrawn = current[total:]
            ids = [room.id for room in withdrawn]
            now = utcnow()
            busy = set(session.scalars(select(PrivateBooking.internal_room_id).where(
                PrivateBooking.internal_room_id.in_(ids),
                or_(PrivateBooking.status.in_((*ACTIVE_BOOKING_STATES, "CONFLICT")),
                    and_(PrivateBooking.status == "HELD", PrivateBooking.expires_at > now))).with_for_update()))
            busy.update(session.scalars(select(RoomUse.room_id).where(
                RoomUse.room_id.in_(ids), RoomUse.status != "COMPLETED")))
            busy.update(session.scalars(select(RoomBlock.room_id).where(
                RoomBlock.room_id.in_(ids), RoomBlock.end_at > now)))
            blocked = [room.number for room in withdrawn if room.id in busy or not room.active]
            if blocked:
                raise ApiError(409, "ROOM_COUNT_CONFLICT",
                               f"{'、'.join(blocked)} 号房存在预约、使用、维修或占用记录，暂不能缩减")
            for room in withdrawn:
                room.in_inventory = False
        else:
            remaining = total - before
            restore = [room for room in rooms if not room.in_inventory][:remaining]
            for room in restore:
                room.in_inventory = True
            existing = {room.number for room in rooms}
            next_number = 1
            for _ in range(remaining - len(restore)):
                while f"{next_number:02d}" in existing:
                    next_number += 1
                number = f"{next_number:02d}"
                room = Room(id=f"room-{number}", number=number)
                session.add(room)
                session.flush()
                session.add(RoomQrCode(id=f"qr-{number}", room_id=room.id, code=f"ROOM-{number}"))
                next_number += 1
        audit(session, actor=operator, action="ROOM_CAPACITY_CHANGED", entity_type="room_inventory",
              entity_id="private", before=str(before), after=str(total), reason="调整私汤房间总数",
              request_id=request_id)

    @staticmethod
    def set_maintenance(session: Session, room_id: str, *, enabled: bool, operator: str,
                        reason: str, request_id: str) -> Room:
        room = session.get(Room, room_id, with_for_update=True)
        if room is None or not room.in_inventory:
            raise ApiError(404, "ROOM_NOT_FOUND", "房间不存在")
        changed = room.active != (not enabled)
        room.active = not enabled
        if not enabled:
            now = utcnow()
            # The former Web form registered both kinds as repair/manual occupation.
            # Close only effective legacy intervals; never clear payment/extension holds.
            blocks = session.scalars(select(RoomBlock).where(
                RoomBlock.room_id == room_id, RoomBlock.kind.in_(["MAINTENANCE", "MANUAL"]),
                RoomBlock.start_at <= now, RoomBlock.end_at > now).with_for_update()).all()
            for block in blocks:
                original_end = block.end_at
                block.end_at = now
                audit(session, actor=operator, action="ROOM_BLOCK_ENDED", entity_type="room_block",
                      entity_id=block.id, before="RECORDED", after="ENDED",
                      reason=f"{reason}；原计划结束 {original_end.isoformat()}", request_id=request_id)
            changed = changed or bool(blocks)
        if changed:
            audit(session, actor=operator,
                  action="ROOM_MAINTENANCE_STARTED" if enabled else "ROOM_MAINTENANCE_CANCELLED",
                  entity_type="room", entity_id=room_id, before="OFF" if enabled else "ON",
                  after="ON" if enabled else "OFF", reason=reason, request_id=request_id)
        session.flush()
        return room

    @staticmethod
    def verification_interval(booking: PrivateBooking, actual_start: datetime | None,
                              actual_end: datetime | None, operator: str) -> tuple[datetime | None, datetime | None]:
        """Explicit verification times use the same venue clock as the printed ticket."""
        if actual_end is None:
            return actual_start, None  # Existing assignment clients retain their original contract.
        if actual_start is None:
            raise ApiError(422, "USE_INTERVAL_INVALID", "请同时填写使用开始和结束时间")
        from app.modules.catalog.business_hours import BEIJING
        start = actual_start.astimezone(BEIJING).replace(tzinfo=None) if actual_start.tzinfo else actual_start
        end = actual_end.astimezone(BEIJING).replace(tzinfo=None) if actual_end.tzinfo else actual_end
        if end <= start:
            raise ApiError(422, "USE_INTERVAL_INVALID", "结束时间必须晚于开始时间")
        if operator != "admin" and (start != booking.start_at or end != booking.end_at):
            raise ApiError(403, "USE_TIME_ADMIN_REQUIRED", "仅管理员可以调整票面使用时间")
        return start, end

    @staticmethod
    def interval(visit_date: date, slot_indices: list[int]) -> tuple[datetime, datetime]:
        if not slot_indices or any(not isinstance(index, int) or index < 0 or index >= len(SLOT_TIMES) for index in slot_indices):
            raise ApiError(422, "SLOT_INVALID", "At least one valid slot is required")
        if slot_indices != sorted(set(slot_indices)) or any(
            later != earlier + 1 for earlier, later in zip(slot_indices, slot_indices[1:])
        ):
            raise ApiError(422, "SLOTS_NOT_CONSECUTIVE", "Private-room slots must be consecutive")
        start = datetime.combine(visit_date, SLOT_TIMES[slot_indices[0]][0])
        end = datetime.combine(visit_date, SLOT_TIMES[slot_indices[-1]][1])
        return start, end

    @staticmethod
    def _available(session: Session, room_id: str, start: datetime, end: datetime,
                   *, now: datetime, lock: bool = False, exclude_booking_id: str | None = None,
                   exclude_use_id: str | None = None) -> bool:
        def occupied(query) -> bool:
            # InnoDB REPEATABLE READ can retain the pre-lock snapshot from authentication.
            # A writer must also read the occupancy rows as of acquiring the room lock.
            if lock:
                query = query.with_for_update()
            return session.scalar(query.limit(1)) is not None

        block = select(RoomBlock.id).where(
            RoomBlock.room_id == room_id, RoomBlock.start_at < end, RoomBlock.end_at > start)
        if occupied(block):
            return False
        booking = select(PrivateBooking.id).where(
            PrivateBooking.internal_room_id == room_id,
            PrivateBooking.start_at < end, PrivateBooking.end_at > start,
            or_(and_(PrivateBooking.status == "HELD", PrivateBooking.expires_at > now),
                PrivateBooking.status.in_(ACTIVE_BOOKING_STATES)))
        if exclude_booking_id:
            booking = booking.where(PrivateBooking.id != exclude_booking_id)
        if occupied(booking):
            return False
        live_use = select(RoomUse.id).where(
            RoomUse.room_id == room_id,
            RoomUse.status == "ACTIVE",
            RoomUse.actual_start_at < end,
            RoomUse.actual_end_at > start - timedelta(hours=6),
        )
        if exclude_use_id:
            live_use = live_use.where(RoomUse.id != exclude_use_id)
        if occupied(live_use):
            return False
        use = select(RoomUse.id).where(
            RoomUse.room_id == room_id, RoomUse.actual_start_at < end,
            RoomUse.actual_end_at > start, RoomUse.status != "COMPLETED")
        if exclude_use_id:
            use = use.where(RoomUse.id != exclude_use_id)
        return not occupied(use)

    @staticmethod
    def _rooms(session: Session, *, lock: bool) -> list[Room]:
        statement = select(Room).where(Room.in_inventory.is_(True), Room.active.is_(True)).order_by(
            func.length(Room.number), Room.number)
        if lock:
            statement = statement.with_for_update()
        return session.scalars(statement).all()

    @staticmethod
    def _candidates(session: Session, start: datetime, end: datetime, *, locked_rooms: list[Room] | None = None,
                    exclude_booking_id: str | None = None) -> list[Room]:
        rooms = locked_rooms if locked_rooms is not None else RoomService._rooms(session, lock=False)
        now = utcnow()
        return [room for room in rooms if RoomService._available(
            session, room.id, start, end, now=now, lock=locked_rooms is not None, exclude_booking_id=exclude_booking_id)]

    @staticmethod
    def availability(session: Session, visit_date: date, slot_indices: list[int]) -> int:
        start, end = RoomService.interval(visit_date, slot_indices)
        return len(RoomService._candidates(session, start, end))

    @staticmethod
    def create_booking(session: Session, *, member_id: str, visit_date: date,
                       slot_indices: list[int], expected_arrival_at: datetime,
                       contact_phone: str | None = None) -> tuple[PrivateBooking, Order]:
        start, end = RoomService.interval(visit_date, slot_indices)
        candidates = RoomService._candidates(session, start, end, locked_rooms=RoomService._rooms(session, lock=True))
        if not candidates:
            raise ApiError(409, "NO_ROOM_AVAILABLE", "No room can cover the complete usage interval")
        config = session.get(BusinessConfig, "private_slot_price_cents")
        if config is None:
            raise ApiError(409, "PRICE_NOT_CONFIGURED", "Private-room price is not configured")
        now = utcnow()
        order = Order(id=new_id("ord"), order_no=new_business_no("PR"), member_id=member_id,
                      order_type="PRIVATE", amount_cents=config.value * len(slot_indices))
        booking = PrivateBooking(
            id=new_id("bkg"), order_id=order.id, member_id=member_id,
            internal_room_id=candidates[0].id, visit_date=visit_date,
            slot_indices=slot_indices, slot_count=len(slot_indices), unit_price_cents=config.value,
            start_at=start, end_at=end,
            expected_arrival_at=expected_arrival_at, contact_phone=contact_phone,
            created_at=now, expires_at=now + timedelta(minutes=15))
        order.business_id = booking.id
        session.add_all([order, booking])
        session.flush()
        return booking, order

    @staticmethod
    def confirm_paid(session: Session, order: Order) -> str:
        booking = session.get(PrivateBooking, order.business_id, with_for_update=True)
        if booking is None:
            raise ApiError(409, "ORDER_INVALID", "Private booking is missing")
        if booking.status in (*ACTIVE_BOOKING_STATES, "COMPLETED"):
            return "PAID"
        if booking.status != "HELD" or booking.expires_at <= utcnow():
            booking.status = "EXPIRED"
            session.flush()
            return "EXCEPTION"
        booking.status = "CONFIRMED"
        booking.confirmed_at = utcnow()
        session.flush()
        return "PAID"

    @staticmethod
    def assignment_options(session: Session, booking_id: str, *, actual_start: datetime,
                           actual_end: datetime | None = None, operator: str = "frontdesk") -> dict:
        booking = session.get(PrivateBooking, booking_id)
        order = session.get(Order, booking.order_id) if booking else None
        if booking is None or booking.status != "CONFIRMED" or order is None or order.status != "PAID":
            raise ApiError(409, "BOOKING_NOT_ASSIGNABLE", "仅已支付且待使用的私汤订单可以选择房间")
        from app.modules.payments.refund_applications import block_pending_refund
        block_pending_refund(session, booking.order_id)
        actual_start, actual_end = RoomService.verification_interval(booking, actual_start, actual_end, operator)
        actual_end = actual_end or actual_start + timedelta(minutes=120 * booking.slot_count)
        candidates = RoomService._candidates(session, actual_start, actual_end,
                                             exclude_booking_id=booking.id)
        return {"rooms": [{"id": room.id, "number": room.number} for room in candidates],
                "actual_start": actual_start, "actual_end_at": actual_end}

    @staticmethod
    def assign_booking(session: Session, booking_id: str, *, actual_start: datetime,
                       operator: str, reason: str, request_id: str, room_id: str | None = None,
                       actual_end: datetime | None = None) -> RoomUse | None:
        preliminary = session.get(PrivateBooking, booking_id)
        if preliminary:
            session.get(Order, preliminary.order_id, with_for_update=True)
            from app.modules.payments.refund_applications import block_pending_refund
            block_pending_refund(session, preliminary.order_id, lock=True)
        # Match booking creation and inventory resizing: lock rooms before booking rows.
        rooms = RoomService._rooms(session, lock=True)
        booking = session.get(PrivateBooking, booking_id, with_for_update=True)
        if booking is None or booking.status != "CONFIRMED":
            raise ApiError(409, "BOOKING_NOT_ASSIGNABLE", "Only a confirmed booking can be assigned")
        actual_start, actual_end = RoomService.verification_interval(booking, actual_start, actual_end, operator)
        actual_end = actual_end or actual_start + timedelta(minutes=120 * booking.slot_count)
        candidates = RoomService._candidates(
            session, actual_start, actual_end, locked_rooms=rooms, exclude_booking_id=booking.id)
        if room_id:
            candidates = [room for room in candidates if room.id == room_id]
            if not candidates:
                raise ApiError(409, "SELECTED_ROOM_UNAVAILABLE", "所选房间已不可用或无法覆盖完整使用区间，请刷新后重新选房")
        if not candidates:
            booking.status = "CONFLICT"
            audit(session, actor=operator, action="ASSIGNMENT_CONFLICT", entity_type="private_booking",
                  entity_id=booking.id, before="CONFIRMED", after="CONFLICT", reason=reason, request_id=request_id)
            session.flush()
            return None
        room = candidates[0]
        before = booking.status
        booking.internal_room_id = room.id
        booking.status = "IN_USE"
        room_use = RoomUse(id=new_id("use"), booking_id=booking.id, room_id=room.id, member_id=booking.member_id,
                           actual_start_at=actual_start, actual_end_at=actual_end)
        session.add(room_use)
        audit(session, actor=operator, action="ROOM_ASSIGNED", entity_type="private_booking",
              entity_id=booking.id, before=before, after="IN_USE",
              reason=f"{reason}；分配房间 {room.number}；使用时间 {actual_start.isoformat()} 至 {actual_end.isoformat()}", request_id=request_id)
        session.flush()
        return room_use

    @staticmethod
    def finish_use(session: Session, room_use_id: str, *, operator: str,
                   reason: str, request_id: str) -> RoomUse:
        use = session.get(RoomUse, room_use_id, with_for_update=True)
        if use is not None and use.status == "COMPLETED":
            return use
        if use is None or use.status != "ACTIVE":
            raise ApiError(409, "ROOM_USE_NOT_FINISHABLE", "Room use cannot be finished")
        before = use.status
        use.status = "COMPLETED"
        booking = session.get(PrivateBooking, use.booking_id)
        booking.status = "COMPLETED"
        audit(session, actor=operator, action="ROOM_USE_FINISHED", entity_type="room_use",
              entity_id=use.id, before=before, after=use.status, reason=reason, request_id=request_id)
        session.flush()
        return use
