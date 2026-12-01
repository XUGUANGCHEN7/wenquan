import re
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import AuthContext, Role, require_roles
from app.core.database import get_db
from app.core.errors import ApiError
from app.modules.access.models import Card, CardBinding, Deposit, Locker, ManualLockerUse
from app.modules.access.service import AccessService
from app.modules.tickets.models import Ticket, TicketBatch
from app.modules.payments.models import Order
from app.modules.common import new_id
from sqlalchemy.exc import IntegrityError
from app.modules.audit import audit
from app.modules.devices.models import DeviceTask
from app.modules.devices.router import task_dict

router = APIRouter(prefix="/api/v1/operations", tags=["operations-access"])
DeskAuth = Annotated[AuthContext, Depends(require_roles(Role.FRONTDESK, Role.ADMIN))]


class IssueRequest(BaseModel):
    deposit_id: str
    card_id: str


class ReturnRequest(BaseModel):
    reason: str = Field(min_length=1, max_length=500)


class DepositOrderRequest(BaseModel):
    payer_member_id: str
    ticket_nos: list[str] = Field(min_length=1)


@router.get("/access/overview")
def overview(auth: DeskAuth, session: Session = Depends(get_db)):
    cards = session.scalars(select(Card).order_by(Card.id)).all()
    lockers = session.scalars(select(Locker).where(Locker.active.is_(True)).order_by(Locker.number)).all()
    deposits = session.scalars(select(Deposit).order_by(Deposit.created_at.desc()).limit(100)).all()
    bindings = session.scalars(select(CardBinding).order_by(CardBinding.created_at.desc()).limit(100)).all()
    tasks = session.scalars(select(DeviceTask).order_by(DeviceTask.created_at.desc()).limit(100)).all()
    manual = {use.locker_id: (use, ticket.ticket_no) for use, ticket in session.execute(select(ManualLockerUse, Ticket).join(Ticket, Ticket.id == ManualLockerUse.ticket_id).where(ManualLockerUse.status == "ACTIVE")).all()}
    return {"cards": [{"id": item.id, "physical_uid": item.physical_uid, "status": item.status} for item in cards],
            "lockers": [{"id": item.id, "number": item.number, "zone": item.zone, "status": item.status, "manual_use_id": manual[item.id][0].id if item.id in manual else None, "ticket_no": manual[item.id][1] if item.id in manual else None} for item in lockers],
            "deposits": [{"id": item.id, "ticket_id": item.ticket_id, "amount_cents": item.amount_cents,
                          "status": item.status, "refund_id": item.refund_id} for item in deposits],
            "bindings": [{"id": item.id, "card_id": item.card_id, "locker_id": item.locker_id,
                          "deposit_id": item.deposit_id, "room_use_id": item.room_use_id,
                          "status": item.status} for item in bindings],
            "device_tasks": [task_dict(item) for item in tasks]}


@router.post("/deposits/orders", status_code=201)
def deposit_order(payload: DepositOrderRequest, auth: DeskAuth, session: Session = Depends(get_db)):
    group, order = AccessService.create_deposit_order(session, **payload.model_dump())
    session.commit()
    return {"group_id": group.id, "order_no": order.order_no, "amount_cents": order.amount_cents,
            "deposit_ids": [item.id for item in group.deposits]}


@router.post("/deposits/{deposit_id}/refund")
def refund_deposit(deposit_id: str, payload: ReturnRequest, request: Request,
                   auth: DeskAuth, session: Session = Depends(get_db)):
    refund = AccessService.refund_unissued_deposit(session, deposit_id, reason=payload.reason)
    audit(session, actor=auth.role, action="UNISSUED_DEPOSIT_REFUNDED", entity_type="deposit",
          entity_id=deposit_id, before="PAID", after=refund.status, reason=payload.reason,
          request_id=request.state.request_id)
    session.commit()
    return {"deposit_id": deposit_id, "refund_no": refund.refund_no, "status": refund.status}


@router.post("/cards/issue", status_code=201)
def issue(payload: IssueRequest, request: Request, auth: DeskAuth, session: Session = Depends(get_db)):
    binding, task = AccessService.issue_card(session, payload.deposit_id, card_id=payload.card_id,
                                             operator=auth.role, request_id=request.state.request_id)
    audit(session, actor=auth.role, action="CARD_ISSUE_REQUESTED", entity_type="card_binding",
          entity_id=binding.id, before=None, after=binding.status, reason="Front desk issue",
          request_id=request.state.request_id)
    session.commit()
    return {"binding_id": binding.id, "locker_id": binding.locker_id,
            "status": binding.status, "task": task_dict(task)}


@router.post("/cards/{binding_id}/return")
def return_card(binding_id: str, payload: ReturnRequest, request: Request,
                auth: DeskAuth, session: Session = Depends(get_db)):
    binding, refund, task = AccessService.return_card(
        session, binding_id, operator=auth.role, reason=payload.reason, request_id=request.state.request_id)
    audit(session, actor=auth.role, action="CARD_RETURNED", entity_type="card_binding",
          entity_id=binding.id, before="BOUND", after=binding.status, reason=payload.reason,
          request_id=request.state.request_id)
    session.commit()
    return {"binding_id": binding.id, "status": binding.status, "refund_no": refund.refund_no,
            "refund_status": refund.status, "clear_task": task_dict(task)}


class LockerExpansion(BaseModel):
    zone: Literal["MALE", "FEMALE"]
    count: int = Field(ge=1, le=500)


class LockerZone(BaseModel):
    zone: Literal["MALE", "FEMALE"]


class LockerEnabled(BaseModel):
    enabled: bool


class LockerTotal(BaseModel):
    zone: Literal["MALE", "FEMALE"]
    total: int = Field(ge=0, le=5000)


def _locker_number_key(locker: Locker):
    return tuple((1, int(part)) if part.isdigit() else (0, part.upper()) for part in re.split(r"(\d+)", locker.number))


def _locker_ordinal(locker: Locker) -> int | None:
    match = re.fullmatch(r"[MF]?(\d+)", locker.number)
    return int(match[1]) if match else None


@router.put("/lockers/total")
def set_locker_total(payload: LockerTotal, request: Request, auth: DeskAuth, session: Session = Depends(get_db)):
    rows = session.scalars(select(Locker).order_by(Locker.id).with_for_update()).all()
    current = sorted([row for row in rows if row.active and row.zone == payload.zone], key=_locker_number_key)
    before = len(current)
    selected: dict[int, Locker] = {}
    for row in current:
        ordinal = _locker_ordinal(row)
        if ordinal is not None and 1 <= ordinal <= payload.total:
            selected.setdefault(ordinal, row)
    keeping = {row.id for row in selected.values()}
    removing = [row for row in current if row.id not in keeping]
    archived: dict[int, Locker] = {}
    for row in sorted(rows, key=_locker_number_key):
        ordinal = _locker_ordinal(row)
        if not row.active and row.zone == payload.zone and ordinal is not None:
            archived.setdefault(ordinal, row)
    prefix = "M" if payload.zone == "MALE" else "F"
    by_number = {row.number: row for row in rows}
    restoring, creating = [], []
    for ordinal in range(1, payload.total + 1):
        if ordinal in selected:
            continue
        if ordinal in archived:
            restoring.append(archived[ordinal])
        else:
            number = f"{prefix}{ordinal:03d}"
            if number in by_number:
                raise ApiError(409, "LOCKER_TOTAL_CONFLICT", f"柜号 {number} 属于其他柜区，请先调整所属区域")
            creating.append(Locker(id=new_id("locker"), number=number, zone=payload.zone))
    affected = removing + restoring
    active_use_ids = set(session.scalars(select(ManualLockerUse.locker_id).where(
        ManualLockerUse.locker_id.in_([row.id for row in affected]), ManualLockerUse.status == "ACTIVE")).all())
    occupied = [row.number for row in affected if row.status not in ("FREE", "DISABLED") or row.id in active_use_ids]
    if occupied:
        raise ApiError(409, "LOCKER_TOTAL_CONFLICT", f"无法调整柜号范围，请先结束这些柜位的占用：{'、'.join(occupied)}")
    for row in removing:
        row.active = False
        audit(session, actor=auth.role, action="LOCKER_DELETED", entity_type="locker", entity_id=row.id,
              before="ACTIVE", after="DELETED", reason=f"调整柜号范围，移除柜位 {row.number}", request_id=request.state.request_id)
    for row in restoring:
        row.active = True
        audit(session, actor=auth.role, action="LOCKER_RESTORED", entity_type="locker", entity_id=row.id,
              before="DELETED", after="ACTIVE", reason=f"调整柜号范围，恢复柜位 {row.number}", request_id=request.state.request_id)
    session.add_all(creating)
    added, removed = len(restoring) + len(creating), len(removing)
    if added or removed:
        audit(session, actor=auth.role, action="LOCKER_TOTAL_CHANGED", entity_type="locker_zone", entity_id=payload.zone,
              before=str(before), after=str(payload.total), reason="人工设置柜区总数量", request_id=request.state.request_id)
        try:
            session.commit()
        except IntegrityError:
            session.rollback()
            raise ApiError(409, "LOCKER_EXPANSION_CONFLICT", "柜号刚被其他操作调整，请刷新重试")
    return {"zone": payload.zone, "total": payload.total, "added": added, "removed": removed}


@router.put("/lockers/{locker_id}/enabled")
def change_locker_enabled(locker_id: str, payload: LockerEnabled, request: Request, auth: DeskAuth, session: Session = Depends(get_db)):
    locker = session.get(Locker, locker_id, with_for_update=True)
    if locker is None or not locker.active:
        raise ApiError(404, "LOCKER_NOT_FOUND", "柜位不存在")
    if locker.status not in ("FREE", "DISABLED"):
        raise ApiError(409, "LOCKER_IN_USE", "请先结束柜位使用后再停用或启用")
    if session.scalar(select(ManualLockerUse.id).where(ManualLockerUse.locker_id == locker.id, ManualLockerUse.status == "ACTIVE")):
        raise ApiError(409, "LOCKER_IN_USE", "该柜位仍有关联的使用记录")
    target = "FREE" if payload.enabled else "DISABLED"
    if locker.status != target:
        before = locker.status
        locker.status = target
        audit(session, actor=auth.role, action="LOCKER_ENABLED" if payload.enabled else "LOCKER_DISABLED",
              entity_type="locker", entity_id=locker.id, before=before, after=target,
              reason=f"人工{'启用' if payload.enabled else '停用'}柜位 {locker.number}", request_id=request.state.request_id)
        session.commit()
    return {"id": locker.id, "status": locker.status}


@router.post("/lockers/expand", status_code=201)
def expand_lockers(payload: LockerExpansion, request: Request, auth: DeskAuth, session: Session = Depends(get_db)):
    prefix = "M" if payload.zone == "MALE" else "F"
    rows = session.scalars(select(Locker).order_by(Locker.id).with_for_update()).all()
    last = max([int(row.number[1:]) for row in rows if row.number.startswith(prefix) and row.number[1:].isdigit()] or [0])
    added = [Locker(id=new_id("locker"), number=f"{prefix}{last+i:03d}", zone=payload.zone) for i in range(1,payload.count+1)]
    session.add_all(added)
    audit(session, actor=auth.role, action="LOCKERS_EXPANDED", entity_type="locker_zone", entity_id=payload.zone,
          before=None, after=str(payload.count), reason="人工扩充柜号", request_id=request.state.request_id)
    try: session.commit()
    except IntegrityError:
        session.rollback()
        raise ApiError(409, "LOCKER_EXPANSION_CONFLICT", "柜号刚被其他操作创建，请刷新重试")
    return {"lockers":[{"id":row.id,"number":row.number,"zone":row.zone} for row in added]}


@router.put("/lockers/{locker_id}/zone")
def change_locker_zone(locker_id: str, payload: LockerZone, request: Request, auth: DeskAuth, session: Session = Depends(get_db)):
    locker = session.get(Locker, locker_id, with_for_update=True)
    if locker is None or not locker.active: raise ApiError(404, "LOCKER_NOT_FOUND", "柜位不存在")
    if locker.status != "FREE": raise ApiError(409, "LOCKER_IN_USE", "仅空闲柜位可以修改区域")
    before = locker.zone
    locker.zone = payload.zone
    audit(session, actor=auth.role, action="LOCKER_ZONE_CHANGED", entity_type="locker", entity_id=locker.id,
          before=before, after=locker.zone, reason="人工调整柜区", request_id=request.state.request_id)
    session.commit()
    return {"id":locker.id,"zone":locker.zone}


class FinishLockerRequest(ReturnRequest):
    manual_use_id: str = Field(min_length=1, max_length=64)


@router.post("/lockers/{locker_id}/finish")
def finish_manual_locker(locker_id: str, payload: FinishLockerRequest, request: Request, auth: DeskAuth, session: Session = Depends(get_db)):
    from app.modules.access.manual_lockers import finish_locker
    locker = finish_locker(session, locker_id, payload.reason, auth.role, request.state.request_id, payload.manual_use_id)
    session.commit()
    return {"id":locker.id,"status":locker.status}


@router.get("/lockers/{locker_id}/uses")
def locker_uses(locker_id: str, auth: DeskAuth, session: Session = Depends(get_db)):
    locker = session.get(Locker, locker_id)
    if locker is None:
        raise ApiError(404, "LOCKER_NOT_FOUND", "柜位不存在")
    rows = session.execute(
        select(ManualLockerUse, Ticket, TicketBatch, Order)
        .join(Ticket, Ticket.id == ManualLockerUse.ticket_id)
        .join(TicketBatch, TicketBatch.id == Ticket.batch_id)
        .join(Order, Order.id == TicketBatch.order_id)
        .where(ManualLockerUse.locker_id == locker_id)
        .order_by(ManualLockerUse.started_at.desc())
        .limit(100)
    ).all()

    def iso_utc(value):
        if value is None:
            return None
        return value.isoformat() + "Z" if value.tzinfo is None else value.isoformat()

    return {"locker_id": locker.id, "number": locker.number, "zone": locker.zone,
            "uses": [{"id": use.id, "ticket_no": ticket.ticket_no, "order_no": order.order_no,
                      "status": use.status, "started_at": iso_utc(use.started_at),
                      "ended_at": iso_utc(use.ended_at)}
                     for use, ticket, _batch, order in rows]}


@router.delete("/lockers/{locker_id}")
def delete_locker(locker_id: str, request: Request, auth: DeskAuth, session: Session = Depends(get_db)):
    locker = session.get(Locker, locker_id, with_for_update=True)
    if locker is None: raise ApiError(404, "LOCKER_NOT_FOUND", "柜位不存在")
    if not locker.active: return {"id":locker.id,"deleted":True}
    if locker.status not in ("FREE", "DISABLED"): raise ApiError(409, "LOCKER_IN_USE", "请先结束柜位使用后再删除")
    if session.scalar(select(ManualLockerUse.id).where(ManualLockerUse.locker_id==locker.id,ManualLockerUse.status=="ACTIVE")):
        raise ApiError(409, "LOCKER_IN_USE", "该柜位仍有关联的使用记录")
    locker.active=False
    audit(session, actor=auth.role, action="LOCKER_DELETED", entity_type="locker", entity_id=locker.id,
          before="ACTIVE",after="DELETED",reason=f"人工删除柜位 {locker.number}",request_id=request.state.request_id)
    session.commit()
    return {"id":locker.id,"deleted":True}
