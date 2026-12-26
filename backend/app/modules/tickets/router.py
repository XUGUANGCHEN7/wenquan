import re
from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import AuthContext, Role, require_roles
from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import ApiError
from app.modules.payments.models import Order
from app.modules.tickets.models import Ticket, TicketBatch
from app.modules.tickets.service import TicketService

router = APIRouter(prefix="/api/v1", tags=["tickets"])
MemberAuth = Annotated[AuthContext, Depends(require_roles(Role.MEMBER))]
DeskAuth = Annotated[AuthContext, Depends(require_roles(Role.FRONTDESK, Role.ADMIN))]


class TicketOrderRequest(BaseModel):
    contact_phone: str

    @field_validator("contact_phone")
    @classmethod
    def validate_phone(cls, value: str) -> str:
        value = value.strip()
        # 开发环境允许任意 11 位数字便于测试，生产仍要求真实手机号格式。
        pattern = r"^1[3-9][0-9]{9}$" if get_settings().is_production else r"^[0-9]{11}$"
        if not re.fullmatch(pattern, value):
            raise ValueError("contact_phone must be 11 digits")
        return value

    visit_date: date | None = None
    day_type: Literal["WEEKDAY", "HOLIDAY"] | None = None
    adult_count: int = Field(ge=0, le=20)
    child_count: int = Field(ge=0, le=20, description="儿童、老人票张数")


class AdmitRequest(BaseModel):
    ticket_no: str
    request_id: str = Field(min_length=4, max_length=64)
    reason: str = Field(default="Manual verification", max_length=500)


@router.post("/tickets/orders", status_code=201)
def create_order(payload: TicketOrderRequest, auth: MemberAuth, session: Session = Depends(get_db)):
    batch, order = TicketService.create_order(session, member_id=auth.member_id, **payload.model_dump())
    session.commit()
    return {"order_no": order.order_no, "batch_id": batch.id, "amount_cents": order.amount_cents,
            "status": order.status, "adult_unit_cents": batch.adult_unit_cents,
            "child_unit_cents": batch.child_unit_cents}


@router.get("/tickets/orders/{order_no}")
def order_detail(order_no: str, auth: MemberAuth, session: Session = Depends(get_db)):
    row = session.execute(select(Order, TicketBatch)
                          .join(TicketBatch, TicketBatch.id == Order.business_id)
                          .where(Order.order_no == order_no, Order.member_id == auth.member_id,
                                 Order.order_type == "TICKET")).one_or_none()
    if row is None:
        raise ApiError(404, "ORDER_NOT_FOUND", "Ticket order not found")
    order, batch = row
    tickets = session.scalars(select(Ticket).where(Ticket.batch_id == batch.id)
                              .order_by(Ticket.visitor_index)).all()
    return {**TicketService.metadata(session, batch), "order_no": order.order_no, "status": order.status, "amount_cents": order.amount_cents,
            "visit_date": batch.visit_date, "adult_count": batch.adult_count, "child_count": batch.child_count,
            "quantity": batch.adult_count + batch.child_count, "tickets": [
                {"ticket_no": item.ticket_no, "category": item.category, "price_cents": item.price_cents,
                 "status": item.status} for item in tickets]}


@router.post("/operations/tickets/admit")
def admit(payload: AdmitRequest, auth: DeskAuth, session: Session = Depends(get_db)):
    from app.modules.audit import audit

    admission = TicketService.admit(session, payload.ticket_no, operator=auth.role,
                                    request_id=payload.request_id)
    audit(session, actor=auth.role, action="TICKET_ADMITTED", entity_type="ticket",
          entity_id=admission.ticket_id, before="UNUSED", after="USED", reason=payload.reason,
          request_id=payload.request_id)
    session.commit()
    return {"admission_id": admission.id, "ticket_id": admission.ticket_id,
            "admitted_at": admission.admitted_at, "operator": admission.operator}
