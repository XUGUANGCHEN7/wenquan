from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from app.core.auth import AuthContext, Role, require_roles
from app.core.config import get_settings
from app.core.database import get_db, read_committed_transaction
from app.core.errors import ApiError
from app.modules.audit import audit
from app.modules.common import utcnow
from app.modules.identity.models import Member
from app.modules.identity.phone_search import phone_matches
from app.modules.payments.models import Order, Payment, Refund, RefundApplication
from app.modules.payments.refunds import RefundService
from app.modules.rooms.models import PrivateBooking
from app.modules.tickets.models import Ticket, TicketBatch

router = APIRouter(prefix="/api/v1", tags=["refund-applications"])
MemberAuth = Annotated[AuthContext, Depends(require_roles(Role.MEMBER))]
FinanceAuth = Annotated[AuthContext, Depends(require_roles(Role.FINANCE, Role.ADMIN))]


class ApplyRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class ReviewRequest(BaseModel):
    approve: bool
    reason: str | None = Field(default=None, max_length=500)


def application_info(session, order):
    application = session.get(RefundApplication, order.id)
    if application is None:
        return None
    refund = session.scalar(select(Refund).where(Refund.refund_no == application.refund_no)) if application.refund_no else None
    return application_summary(order, application, refund.status if refund else None)


def application_summary(order: Order, application: RefundApplication, refund_status: str | None) -> dict:
    return {"order_no": order.order_no, "order_type": order.order_type, "amount_cents": order.amount_cents,
            "status": application.status, "reason": application.reason, "review_reason": application.review_reason,
            "reviewed_by": application.reviewed_by,
            "refund_no": application.refund_no, "refund_status": refund_status,
            "created_at": application.created_at, "reviewed_at": application.reviewed_at}


def block_pending_refund(session, order_id, *, lock=False):
    application = session.get(RefundApplication, order_id, with_for_update=lock)
    if application and application.status == "PENDING":
        raise ApiError(409, "REFUND_REVIEW_PENDING", "退款审核中，暂不能核销，请先处理申请")


def assert_unused(session, order):
    if order.order_type not in ("TICKET", "PRIVATE") or order.status != "PAID":
        raise ApiError(409, "ORDER_NOT_REFUNDABLE", "仅已支付且未使用的公共票、私汤票可申请退款")
    if order.order_type == "TICKET":
        tickets = session.scalars(select(Ticket).where(Ticket.batch_id == order.business_id).with_for_update()).all()
        if not tickets or any(ticket.status != "UNUSED" or ticket.used_at is not None for ticket in tickets):
            raise ApiError(409, "TICKET_NOT_REFUNDABLE", "票券已使用或失效，不能申请整单退款")
    else:
        booking = session.get(PrivateBooking, order.business_id, with_for_update=True)
        if booking is None or booking.status != "CONFIRMED":
            raise ApiError(409, "PRIVATE_NOT_REFUNDABLE", "私汤已核销、取消或无法使用，不能申请退款")


def owned_order(session, order_no, member_id):
    order = session.scalar(select(Order).where(Order.order_no == order_no).with_for_update())
    if order is None or order.member_id != member_id:
        raise ApiError(404, "ORDER_NOT_FOUND", "订单不存在")
    return order


def request_full_refund(session: Session, order: Order, reason: str) -> Refund:
    try:
        refund = RefundService.request_for_order(session, order.order_no, reason=reason)
    except ApiError as error:
        if error.code != "WECHAT_PAY_UNAVAILABLE":
            raise
        # A timeout can hide channel acceptance. Keep the refund number and the revoked vouchers.
        refund = session.scalar(select(Refund).where(Refund.refund_no == f"RO-{order.order_no}"))
        if refund is None:
            raise
        refund.status = "UNKNOWN"
    if refund.amount_cents != order.amount_cents:
        raise ApiError(409, "PARTIAL_REFUND_EXISTS", "订单已有部分退款，请联系财务处理剩余票款")
    settings = get_settings()
    payment = session.get(Payment, refund.payment_id)
    if (settings.payment_provider == "mock" and not settings.is_production
            and payment.method == "WECHAT" and payment.channel_transaction_id == f"mock-{payment.payment_no}"
            and refund.status == "ACCEPTED"):
        return RefundService.set_mock_result(session, refund.refund_no, status="SUCCESS")
    return refund


@router.get("/orders/{order_no}/refund-application")
def get_application(order_no: str, auth: MemberAuth, session: Session = Depends(get_db)):
    return application_info(session, owned_order(session, order_no, auth.member_id))


@router.post("/orders/{order_no}/refund-application", dependencies=[Depends(read_committed_transaction)])
def apply(order_no: str, payload: ApplyRequest, request: Request, auth: MemberAuth, session: Session = Depends(get_db)):
    if session.get_bind().dialect.name == "sqlite":
        # SQLite ignores FOR UPDATE. Acquire its write lock before checking ticket state.
        session.execute(update(Order).where(Order.order_no == order_no, Order.member_id == auth.member_id)
                        .values(status=Order.status))
    order = owned_order(session, order_no, auth.member_id)
    reason = payload.reason.strip()
    if not reason:
        raise ApiError(422, "REASON_REQUIRED", "请填写退款原因")
    existing = session.get(RefundApplication, order.id)
    if existing and existing.status in ("PENDING", "APPROVED"):
        return application_info(session, order)
    assert_unused(session, order)
    if existing is None:
        existing = RefundApplication(order_id=order.id, reason=reason)
        session.add(existing)
    else:
        existing.status = "PENDING"
        existing.reason = reason
        existing.review_reason = ""
        existing.reviewed_by = None
        existing.reviewed_at = None
        existing.created_at = utcnow()
    before = order.status
    if order.order_type == "TICKET":
        refund = request_full_refund(session, order, reason)
        existing.status = "APPROVED"
        existing.review_reason = "公共门票整单未核销，自动发起退款"
        existing.reviewed_by = "system"
        existing.reviewed_at = utcnow()
        existing.refund_no = refund.refund_no
        audit(session, actor=auth.role, action="TICKET_REFUND_REQUESTED", entity_type="order", entity_id=order.id,
              before=before, after=refund.status, reason=reason, request_id=request.state.request_id)
    else:
        audit(session, actor=auth.role, action="REFUND_APPLIED", entity_type="order", entity_id=order.id,
              before=before, after="REFUND_REVIEW_PENDING", reason=reason, request_id=request.state.request_id)
    session.commit()
    return application_info(session, order)


@router.get("/operations/refund-applications")
def applications(auth: FinanceAuth, session: Session = Depends(get_db)):
    orders = session.scalars(select(Order).join(RefundApplication, Order.id == RefundApplication.order_id)
                             .order_by(RefundApplication.created_at.desc()).limit(200)).all()
    return [application_info(session, order) for order in orders]


@router.get("/operations/refund-applications/{section}")
def refund_review_list(section: Literal["pending", "completed"], auth: FinanceAuth,
                       code: str = Query(default="", max_length=80),
                       page: int = Query(default=1, ge=1), page_size: int = Query(default=20, ge=1, le=100),
                       session: Session = Depends(get_db)):
    reserved_phone = func.coalesce(func.nullif(TicketBatch.contact_phone, ""),
                                   func.nullif(PrivateBooking.contact_phone, ""))
    contact_phone = func.coalesce(reserved_phone, Member.phone)
    query = (
        select(Order, RefundApplication, Refund.status, contact_phone)
        .select_from(Order)
        .join(RefundApplication, RefundApplication.order_id == Order.id)
        .outerjoin(Refund, Refund.refund_no == RefundApplication.refund_no)
        .outerjoin(TicketBatch, TicketBatch.order_id == Order.id)
        .outerjoin(PrivateBooking, PrivateBooking.order_id == Order.id)
        .outerjoin(Member, Member.id == Order.member_id)
    )
    sort_time = RefundApplication.created_at
    if section == "pending":
        query = query.where(RefundApplication.status == "PENDING")
    else:
        query = query.where(RefundApplication.status.in_(("APPROVED", "REJECTED")))
        sort_time = func.coalesce(RefundApplication.reviewed_at, RefundApplication.created_at)
        if code := code.strip():
            query = query.where(or_(Order.order_no.in_((code, code.upper())),
                                    phone_matches(reserved_phone, code), phone_matches(Member.phone, code)))
    total = session.scalar(query.with_only_columns(func.count(), maintain_column_froms=True))
    rows = session.execute(query.order_by(sort_time.desc(), Order.id.desc())
                           .offset((page - 1) * page_size).limit(page_size))
    return {"items": [{**application_summary(order, app, refund_status), "contact_phone": phone}
                      for order, app, refund_status, phone in rows],
            "total": total, "page": page, "page_size": page_size}


@router.post("/operations/refund-applications/{order_no}/review")
def review(order_no: str, payload: ReviewRequest, request: Request, auth: FinanceAuth, session: Session = Depends(get_db)):
    if session.get_bind().dialect.name == "sqlite":
        session.execute(update(Order).where(Order.order_no == order_no).values(status=Order.status))
    order = session.scalar(select(Order).where(Order.order_no == order_no).with_for_update())
    application = session.get(RefundApplication, order.id, with_for_update=True) if order else None
    if application is None:
        raise ApiError(404, "REFUND_APPLICATION_NOT_FOUND", "退款申请不存在")
    if application.status != "PENDING":
        if application.status == ("APPROVED" if payload.approve else "REJECTED"):
            return application_info(session, order)
        raise ApiError(409, "REFUND_ALREADY_REVIEWED", "该申请已处理，不能更改审核结果")
    reason = (payload.reason or "").strip()
    if payload.approve:
        assert_unused(session, order)
    application.status = "APPROVED" if payload.approve else "REJECTED"
    application.review_reason = reason
    application.reviewed_by = auth.role
    application.reviewed_at = utcnow()
    if payload.approve:
        refund = request_full_refund(session, order, reason or application.reason)
        application.refund_no = refund.refund_no
    audit(session, actor=auth.role, action="REFUND_REVIEWED", entity_type="order", entity_id=order.id,
          before="PENDING", after=application.status, reason=reason, request_id=request.state.request_id)
    session.commit()
    return application_info(session, order)
