from datetime import UTC, date, datetime, time, timedelta, timezone
from hashlib import sha256
import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import Select, false, func, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from app.core.auth import AuthContext, Role, require_roles
from app.core.database import get_db
from app.core.errors import ApiError
from app.modules.access.models import Locker, ManualLockerUse
from app.modules.audit import audit
from app.modules.catalog.business_hours import BEIJING
from app.modules.common import utcnow
from app.modules.identity.models import Member
from app.modules.identity.sessions import profile
from app.modules.payments.models import AuditEvent, Order
from app.modules.rooms.models import PrivateBooking, Room, RoomUse
from app.modules.rooms.service import RoomService
from app.modules.tickets.models import Admission, AdmissionBatch, Ticket, TicketBatch
from app.modules.tickets.service import TicketService

router = APIRouter(prefix="/api/v1/operations", tags=["operations-verification"])
DeskAuth = Annotated[AuthContext, Depends(require_roles(Role.FRONTDESK, Role.ADMIN))]
DeskFinanceAuth = Annotated[AuthContext, Depends(require_roles(Role.FRONTDESK, Role.FINANCE, Role.ADMIN))]


class VerificationRequest(BaseModel):
    code: str = Field(min_length=1, max_length=80)
    request_id: str = Field(min_length=4, max_length=64)
    reason: str = Field(default="前台人工核验", max_length=500)
    actual_start: datetime | None = None


class PrivateVerificationRequest(VerificationRequest):
    room_id: str | None = Field(default=None, min_length=1, max_length=64)
    actual_end: datetime | None = None


class BatchVerificationRequest(BaseModel):
    locker_assignments: dict[str, str] = Field(default_factory=dict)
    locker_zones: dict[str, Literal["MALE", "FEMALE"]] = Field(default_factory=dict)
    order_no: str = Field(min_length=1, max_length=80)
    ticket_nos: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(min_length=1, max_length=40)
    request_id: str = Field(min_length=4, max_length=64)
    reason: str = Field(default="前台勾选票券统一核销", min_length=1, max_length=500)


def _ticket_order(session: Session, code: str) -> tuple[Ticket | None, Order | None]:
    ticket = session.scalar(select(Ticket).where(Ticket.ticket_no == code))
    if ticket:
        batch = session.get(TicketBatch, ticket.batch_id)
        return ticket, session.get(Order, batch.order_id) if batch else None
    order = session.scalar(select(Order).where(Order.order_no == code, Order.order_type == "TICKET"))
    if order is None:
        return None, None
    batch = session.get(TicketBatch, order.business_id)
    if batch is None:
        return None, order
    ticket = session.scalar(
        select(Ticket).where(Ticket.batch_id == batch.id, Ticket.status == "UNUSED")
        .order_by(Ticket.visitor_index).limit(1)
    )
    return ticket, order


@router.get("/verification-summary")
def verification_summary(auth: DeskFinanceAuth, report_date: date | None = None,
                         session: Session = Depends(get_db)):
    day = report_date or utcnow().date()
    start = datetime.combine(day, time.min)
    end = start + timedelta(days=1)
    ticket_count = session.scalar(select(func.count(Admission.id)).where(
        Admission.admitted_at >= start, Admission.admitted_at < end)) or 0
    private_count = session.scalar(select(func.count(RoomUse.id)).where(
        RoomUse.actual_start_at >= start, RoomUse.actual_start_at < end)) or 0
    return {"report_date": day, "ticket_verifications": ticket_count,
            "private_verifications": private_count}


@router.get("/verification-records")
def verification_records(auth: DeskFinanceAuth, report_date: date | None = None,
                         session: Session = Depends(get_db)):
    day = report_date or datetime.now(BEIJING).date()
    start = datetime.combine(day, time.min, tzinfo=BEIJING).astimezone(timezone.utc).replace(tzinfo=None)
    end = start + timedelta(days=1)
    rows = session.execute(
        select(Admission, Ticket, Order, Locker)
        .join(Ticket, Ticket.id == Admission.ticket_id)
        .join(TicketBatch, TicketBatch.id == Ticket.batch_id)
        .join(Order, Order.id == TicketBatch.order_id)
        .outerjoin(ManualLockerUse, ManualLockerUse.ticket_id == Ticket.id)
        .outerjoin(Locker, Locker.id == ManualLockerUse.locker_id)
        .where(Admission.admitted_at >= start, Admission.admitted_at < end)
        .order_by(Admission.admitted_at.desc())
    ).all()

    def iso_utc(value: datetime | None):
        if value is None:
            return None
        return value.isoformat() + "Z" if value.tzinfo is None else value.isoformat()

    records = [{
        "admission_id": admission.id, "ticket_no": ticket.ticket_no, "order_no": order.order_no,
        "category": ticket.category, "price_cents": ticket.price_cents,
        "operator": admission.operator, "admitted_at": iso_utc(admission.admitted_at),
        "locker": {"number": locker.number, "zone": locker.zone} if locker else None,
    } for admission, ticket, order, locker in rows]
    return {"report_date": day, "ticket_verifications": len(records), "records": records}


def _history_page(session: Session, query: Select, page: int, page_size: int):
    total = session.scalar(query.order_by(None).with_only_columns(func.count(), maintain_column_froms=True))
    rows = session.execute(query.offset((page - 1) * page_size).limit(page_size)).mappings()
    items = []
    for row in rows:
        item = dict(row)
        if item["verified_at"] is not None:
            item["verified_at"] = item["verified_at"].replace(tzinfo=UTC)
        items.append(item)
    return {"items": items, "total": total, "page": page, "page_size": page_size}


def _history_phone_matches(phone_column, code: str):
    if not re.fullmatch(r"\+?[0-9][0-9 ()-]*", code):
        return false()
    digits = re.sub(r"[^0-9]", "", code)
    mobile = re.fullmatch(r"(?:86)?(1[3-9][0-9]{9})", digits)
    candidates = (mobile[1], f"86{mobile[1]}") if mobile else (digits,)
    normalized = phone_column
    for separator in " +-()":
        normalized = func.replace(normalized, separator, "")
    return normalized.in_(candidates)


@router.get("/tickets/verification-history")
def ticket_verification_history(auth: DeskAuth, code: str = Query(default="", max_length=80),
                                page: int = Query(default=1, ge=1),
                                page_size: int = Query(default=20, ge=1, le=100),
                                session: Session = Depends(get_db)):
    query = (
        select(Admission.id, Admission.admitted_at.label("verified_at"), Order.order_no,
               Ticket.ticket_no, TicketBatch.contact_phone, Ticket.category, Locker.number.label("locker_number"))
        .select_from(Admission)
        .join(Ticket, Ticket.id == Admission.ticket_id)
        .join(TicketBatch, TicketBatch.id == Ticket.batch_id)
        .join(Order, Order.id == TicketBatch.order_id)
        .outerjoin(ManualLockerUse, ManualLockerUse.ticket_id == Ticket.id)
        .outerjoin(Locker, Locker.id == ManualLockerUse.locker_id)
        .order_by(Admission.admitted_at.desc(), Admission.id.desc())
    )
    if code := code.strip():
        query = query.where(or_(Order.order_no == code, Ticket.ticket_no == code,
                                _history_phone_matches(TicketBatch.contact_phone, code)))
    return _history_page(session, query, page, page_size)


@router.get("/rooms/verification-history")
def private_verification_history(auth: DeskAuth, code: str = Query(default="", max_length=80),
                                 page: int = Query(default=1, ge=1),
                                 page_size: int = Query(default=20, ge=1, le=100),
                                 session: Session = Depends(get_db)):
    # The assignment event records the operation time even when the use interval was adjusted.
    verified_at = (
        select(func.min(AuditEvent.created_at))
        .where(AuditEvent.action == "ROOM_ASSIGNED", AuditEvent.entity_type == "private_booking",
               AuditEvent.entity_id == PrivateBooking.id)
        .scalar_subquery()
        .label("verified_at")
    )
    query = (
        select(RoomUse.id, verified_at, Order.order_no,
               ("PV-" + PrivateBooking.id).label("ticket_no"), PrivateBooking.contact_phone,
               Room.number.label("room_number"),
               RoomUse.actual_start_at, RoomUse.actual_end_at, RoomUse.status)
        .select_from(RoomUse)
        .join(PrivateBooking, PrivateBooking.id == RoomUse.booking_id)
        .join(Order, Order.id == PrivateBooking.order_id)
        .join(Room, Room.id == RoomUse.room_id)
        .order_by(verified_at.desc(), RoomUse.actual_start_at.desc(), RoomUse.id.desc())
    )
    if code := code.strip():
        query = query.where(or_(Order.order_no == code, PrivateBooking.id == code.removeprefix("PV-"),
                                _history_phone_matches(PrivateBooking.contact_phone, code)))
    return _history_page(session, query, page, page_size)


@router.get("/orders/{order_no}")
def order_lookup(order_no: str, auth: DeskFinanceAuth, session: Session = Depends(get_db)):
    order = session.scalar(select(Order).where(Order.order_no == order_no))
    if order is None:
        _, order = _ticket_order(session, order_no)
    if order is None and order_no.startswith("PV-"):
        booking = session.get(PrivateBooking, order_no[3:])
        order = session.get(Order, booking.order_id) if booking else None
    if order is None:
        raise ApiError(404, "ORDER_NOT_FOUND", "订单不存在")
    member = session.get(Member, order.member_id) if order.member_id else None
    result = {
        "order_no": order.order_no, "order_type": order.order_type, "status": order.status,
        "amount_cents": order.amount_cents, "payment_method": order.payment_method,
        "created_at": order.created_at, "paid_at": order.paid_at,
        "member_id": order.member_id, "member": profile(member) if member else None,
    }
    if order.order_type == "TICKET":
        from app.modules.payments.refund_applications import application_info
        result["refund_application"] = application_info(session, order)
        review_pending = result["refund_application"] and result["refund_application"]["status"] == "PENDING"
        batch = session.get(TicketBatch, order.business_id)
        result["visit_date"] = batch.visit_date if batch else None
        if batch:
            result.update(TicketService.metadata(session, batch))
        tickets = session.scalars(select(Ticket).where(Ticket.batch_id == batch.id)
                                  .order_by(Ticket.visitor_index)).all() if batch else []
        result["tickets"] = [{"ticket_no": item.ticket_no, "category": item.category,
                              "price_cents": item.price_cents, "status": item.status,
                              "can_admit": order.status == "PAID" and item.status == "UNUSED" and not bool(review_pending) and not result.get("admission_error")} for item in tickets]
    if order.order_type == "PRIVATE":
        from app.modules.payments.refund_applications import application_info
        from app.modules.rooms.router import booking_dict
        result["refund_application"] = application_info(session, order)
        booking = session.get(PrivateBooking, order.business_id)
        if booking:
            room_use = session.scalar(select(RoomUse).where(RoomUse.booking_id == booking.id))
            result["private_booking"] = {
                **booking_dict(booking, order, room_use),
                "booking_id": booking.id, "status": booking.status, "visit_date": booking.visit_date,
                "slot_indices": booking.slot_indices, "start_at": booking.start_at,
                "end_at": booking.end_at, "room_use_id": room_use.id if room_use else None,
            }
    return result


@router.post("/tickets/admit-batch")
def admit_batch(payload: BatchVerificationRequest, auth: DeskAuth, session: Session = Depends(get_db)):
    from app.modules.payments.refund_applications import block_pending_refund

    selected = sorted(payload.ticket_nos)
    if len(set(selected)) != len(selected):
        raise ApiError(422, "DUPLICATE_TICKET", "不能重复勾选同一张票券")
    if payload.locker_zones and (set(payload.locker_zones) != set(selected) or payload.locker_assignments):
        raise ApiError(422, "LOCKER_ZONE_SELECTION_INVALID", "请为每张已选票券选择柜区，不可同时手选柜号")
    order = session.scalar(select(Order).where(Order.order_no == payload.order_no).with_for_update())
    if order is None or order.order_type != "TICKET":
        raise ApiError(404, "TICKET_ORDER_NOT_FOUND", "公共票订单不存在")
    order_id = order.id

    def replay(existing):
        if existing.order_id != order_id or existing.ticket_nos != selected:
            raise ApiError(409, "BATCH_REQUEST_CONFLICT", "请求标识已用于其他订单或票券，请重新查询确认")
        if existing.result.get("locker_zones", {}) != payload.locker_zones or (not payload.locker_zones and existing.result.get("locker_assignments", {}) != payload.locker_assignments):
            raise ApiError(409, "BATCH_REQUEST_CONFLICT", "请求标识对应的柜位选择已改变")
        return existing.result

    existing = session.get(AdmissionBatch, payload.request_id)
    if existing:
        return replay(existing)
    if order.status != "PAID":
        raise ApiError(409, "ORDER_NOT_ADMITTABLE", "仅已支付订单可以核销")
    block_pending_refund(session, order_id)
    tickets = session.scalars(select(Ticket).where(Ticket.batch_id == order.business_id,
        Ticket.ticket_no.in_(selected)).order_by(Ticket.id).with_for_update()).all()
    if len(tickets) != len(selected):
        raise ApiError(409, "TICKET_ORDER_MISMATCH", "勾选票券不存在或不属于当前订单，整批未核销")
    if any(ticket.status != "UNUSED" for ticket in tickets):
        raise ApiError(409, "TICKET_NOT_ADMITTABLE", "部分票券已核销或失效，请刷新重选；整批未核销")
    try:
        from app.modules.access.manual_lockers import assign_lockers, assign_lockers_by_zone
        assignments = payload.locker_assignments
        if payload.locker_zones:
            assignments, allocations = assign_lockers_by_zone(session, payload.locker_zones, tickets, auth.role, payload.request_id)
        else:
            allocations = assign_lockers(session, assignments, tickets, auth.role, payload.request_id)
        admissions = []
        for ticket_no in selected:
            item_id = sha256(f"bulk:{payload.request_id}:{ticket_no}".encode()).hexdigest()
            admission = TicketService.admit(session, ticket_no, operator=auth.role, request_id=item_id)
            admissions.append({"ticket_no": ticket_no, "admission_id": admission.id})
            audit(session, actor=auth.role, action="TICKET_ADMITTED", entity_type="ticket",
                  entity_id=admission.ticket_id, before="UNUSED", after="USED", reason=payload.reason,
                  request_id=payload.request_id)
        remaining = session.scalar(select(func.count(Ticket.id)).where(
            Ticket.batch_id == order.business_id, Ticket.status == "UNUSED")) or 0
        result = {"order_no": order.order_no, "admitted_count": len(admissions), "admissions": admissions,
                  "remaining_tickets": remaining, "admitted_at": utcnow().isoformat()}
        result["locker_assignments"] = assignments
        if payload.locker_zones:
            result["locker_zones"] = payload.locker_zones
        if allocations:
            result["locker_allocations"] = allocations
        session.add(AdmissionBatch(request_id=payload.request_id, order_id=order_id,
                                   ticket_nos=selected, result=result))
        session.commit()
        return result
    except IntegrityError:
        session.rollback()
        existing = session.get(AdmissionBatch, payload.request_id)
        if existing:
            return replay(existing)
        raise ApiError(409, "BATCH_ADMISSION_CONFLICT", "票券状态发生变化，整批未核销，请重新查询")


@router.post("/tickets/admit-code")
def admit_code(payload: VerificationRequest, request: Request, auth: DeskAuth,
               session: Session = Depends(get_db)):
    existing = session.scalar(select(Admission).where(Admission.request_id == payload.request_id))
    if existing:
        ticket = session.get(Ticket, existing.ticket_id)
        batch = session.get(TicketBatch, ticket.batch_id) if ticket else None
        order = session.get(Order, batch.order_id) if batch else None
        remaining = session.scalar(select(func.count(Ticket.id)).where(
            Ticket.batch_id == ticket.batch_id, Ticket.status == "UNUSED")) if ticket and batch else 0
        return {"admission_id": existing.id, "ticket_no": ticket.ticket_no if ticket else None,
                "order_no": order.order_no if order else None, "remaining_tickets": remaining or 0,
                "admitted_at": existing.admitted_at}

    code = payload.code.strip()
    ticket, order = _ticket_order(session, code)
    if ticket is None:
        if order is not None:
            raise ApiError(409, "NO_UNUSED_TICKET", "该订单没有可核验的未使用票券")
        raise ApiError(404, "TICKET_OR_ORDER_NOT_FOUND", "票券编号或订单编号不存在")
    admission = TicketService.admit(session, ticket.ticket_no, operator=auth.role,
                                    request_id=payload.request_id)
    audit(session, actor=auth.role, action="TICKET_ADMITTED", entity_type="ticket",
          entity_id=admission.ticket_id, before="UNUSED", after="USED", reason=payload.reason,
          request_id=payload.request_id)
    batch = session.get(TicketBatch, ticket.batch_id)
    order = session.get(Order, batch.order_id) if batch else None
    remaining = session.scalar(select(func.count(Ticket.id)).where(
        Ticket.batch_id == ticket.batch_id, Ticket.status == "UNUSED")) or 0
    session.commit()
    return {"admission_id": admission.id, "ticket_no": ticket.ticket_no,
            "order_no": order.order_no if order else None, "remaining_tickets": remaining,
            "admitted_at": admission.admitted_at}


@router.post("/rooms/verify-code")
def verify_private(payload: PrivateVerificationRequest, request: Request, auth: DeskAuth,
                   session: Session = Depends(get_db)):
    code = payload.code.strip()
    order = session.scalar(select(Order).where(Order.order_no == code, Order.order_type == "PRIVATE"))
    booking_id = code[3:] if code.startswith("PV-") else code
    booking = session.get(PrivateBooking, order.business_id if order else booking_id)
    if booking is None:
        raise ApiError(404, "PRIVATE_ORDER_NOT_FOUND", "私汤订单或预约不存在")
    session.get(Order, booking.order_id, with_for_update=True)
    booking = session.get(PrivateBooking, booking.id, with_for_update=True, populate_existing=True)
    actual_start, actual_end = RoomService.verification_interval(booking, payload.actual_start, payload.actual_end, auth.role)
    existing = session.scalar(select(RoomUse).where(RoomUse.booking_id == booking.id))
    if existing:
        original = session.scalar(select(AuditEvent).where(
            AuditEvent.action == "PRIVATE_BOOKING_VERIFIED", AuditEvent.entity_id == existing.id,
            AuditEvent.request_id == payload.request_id))
        if original is None:
            raise ApiError(409, "PRIVATE_TICKET_ALREADY_USED", "该私汤票券已核销，不能重复核验")
        if payload.room_id is not None and payload.room_id != existing.room_id:
            raise ApiError(409, "PRIVATE_VERIFICATION_REQUEST_CONFLICT", "此请求已核销并绑定其他房间，请刷新所属订单")
        if actual_end is not None and (actual_start != existing.actual_start_at or actual_end != existing.actual_end_at):
            raise ApiError(409, "PRIVATE_VERIFICATION_REQUEST_CONFLICT", "此请求已按其他使用时间核销，请刷新所属订单")
        return {"booking_id": booking.id, "room_use_id": existing.id,
                "room_number": existing.room.number, "status": existing.status,
                "actual_end_at": existing.actual_end_at, "already_verified": True}
    paid_order = order or session.get(Order, booking.order_id)
    if booking.status != "CONFIRMED" or paid_order is None or paid_order.status != "PAID":
        raise ApiError(409, "PRIVATE_ORDER_NOT_CONFIRMED", "订单尚未支付确认，不能核验分房")
    actual_start = actual_start or utcnow()
    use = RoomService.assign_booking(session, booking.id, actual_start=actual_start, operator=auth.role,
                                     reason=payload.reason, request_id=payload.request_id, room_id=payload.room_id,
                                     actual_end=actual_end)
    if use is None:
        session.commit()
        raise ApiError(409, "ASSIGNMENT_CONFLICT", "没有可覆盖完整使用区间的房间，请前台按规则处理")
    audit(session, actor=auth.role, action="PRIVATE_BOOKING_VERIFIED", entity_type="room_use",
          entity_id=use.id, before="CONFIRMED", after=use.status, reason=payload.reason,
          request_id=payload.request_id)
    session.commit()
    return {"booking_id": booking.id, "room_use_id": use.id, "room_number": use.room.number,
            "status": use.status, "actual_end_at": use.actual_end_at,
            "already_verified": False}
