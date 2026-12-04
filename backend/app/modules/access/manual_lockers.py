import re

from sqlalchemy import select
from app.core.errors import ApiError
from app.modules.access.models import Locker, LockerAllocationCursor, ManualLockerUse
from app.modules.audit import audit
from app.modules.common import new_id, utcnow


def _number_key(number):
    suffix = re.search(r"\d+$", number)
    return (int(suffix[0]) if suffix else float("inf"), number)


def assign_lockers_by_zone(session, zones, tickets, operator, request_id):
    if set(zones) != {ticket.ticket_no for ticket in tickets}:
        raise ApiError(422, "LOCKER_ZONE_SELECTION_INVALID", "请为每张已选票券选择男柜区或女柜区")
    # Lock in the same ID order used by manual assignment and locker maintenance.
    rows = session.scalars(select(Locker).where(Locker.active.is_(True), Locker.zone.in_(set(zones.values())))
        .order_by(Locker.id).with_for_update()).all()
    # Use a current locking read after waiting for locker locks, including on MySQL REPEATABLE READ.
    occupied_ids = set(session.scalars(select(ManualLockerUse.locker_id).where(
        ManualLockerUse.locker_id.in_([row.id for row in rows]), ManualLockerUse.status == "ACTIVE")
        .order_by(ManualLockerUse.id).with_for_update()).all())
    available = {zone: sorted([row for row in rows if row.zone == zone and row.status == "FREE" and row.id not in occupied_ids], key=lambda row: _number_key(row.number))
                 for zone in sorted(set(zones.values()))}
    for zone, candidates in available.items():
        needed = sum(value == zone for value in zones.values())
        if len(candidates) < needed:
            label = "男柜区" if zone == "MALE" else "女柜区"
            raise ApiError(409, "LOCKER_ZONE_FULL", f"{label}空闲柜位不足，需要 {needed} 个，当前仅 {len(candidates)} 个；整批未核销")
    cursors = {}
    for zone, candidates in available.items():
        # Locker locks serialize first use too, before a cursor row exists.
        cursor = session.get(LockerAllocationCursor, zone, with_for_update=True)
        cursors[zone] = cursor
        occupied = [row.number for row in rows if row.zone == zone and (row.status == "IN_USE" or row.id in occupied_ids)]
        last_number = cursor.last_number if cursor else max(occupied, key=_number_key, default=None)
        if last_number is not None:
            last_key = _number_key(last_number)
            available[zone] = ([row for row in candidates if _number_key(row.number) > last_key]
                               + [row for row in candidates if _number_key(row.number) <= last_key])
    assignments = {}
    last_allocated = {}
    for ticket_no in sorted(zones):
        locker = available[zones[ticket_no]].pop(0)
        assignments[ticket_no] = locker.id
        last_allocated[locker.zone] = locker.number
    allocations = assign_lockers(session, assignments, tickets, operator, request_id)
    for zone, last_number in last_allocated.items():
        if cursors[zone] is None:
            session.add(LockerAllocationCursor(zone=zone, last_number=last_number))
        else:
            cursors[zone].last_number = last_number
    return assignments, allocations


def assign_lockers(session, assignments, tickets, operator, request_id):
    by_number = {ticket.ticket_no: ticket for ticket in tickets}
    if not set(assignments).issubset(by_number) or len(set(assignments.values())) != len(assignments):
        raise ApiError(422, "LOCKER_SELECTION_INVALID", "每张已选票券需选择不同柜号")
    rows = session.scalars(select(Locker).where(Locker.id.in_(assignments.values())).order_by(Locker.id).with_for_update()).all()
    lockers = {row.id: row for row in rows}
    if len(rows) != len(assignments) or any(not row.active or row.status != "FREE" or row.zone not in ("MALE", "FEMALE") for row in rows):
        raise ApiError(409, "LOCKER_UNAVAILABLE", "柜位不可用或未分区，请重新选择")
    for ticket_no, locker_id in assignments.items():
        ticket = by_number[ticket_no]
        if session.scalar(select(ManualLockerUse.id).where(ManualLockerUse.ticket_id == ticket.id)):
            raise ApiError(409, "TICKET_LOCKER_ALREADY_ASSIGNED", "该票券已分配过柜位")
        lockers[locker_id].status = "IN_USE"
        session.add(ManualLockerUse(id=new_id("mlu"), locker_id=locker_id, ticket_id=ticket.id))
        audit(session, actor=operator, action="MANUAL_LOCKER_ASSIGNED", entity_type="locker", entity_id=locker_id,
              before="FREE", after="IN_USE", reason=f"票券 {ticket_no}", request_id=request_id)
    return {ticket_no: {"id": locker_id, "number": lockers[locker_id].number, "zone": lockers[locker_id].zone}
            for ticket_no, locker_id in assignments.items()}


def finish_locker(session, locker_id, reason, operator, request_id, expected_use_id):
    locker = session.get(Locker, locker_id, with_for_update=True)
    if locker is None:
        raise ApiError(404, "LOCKER_NOT_FOUND", "柜位不存在")
    use = session.scalar(select(ManualLockerUse).where(ManualLockerUse.locker_id == locker_id, ManualLockerUse.status == "ACTIVE").with_for_update())
    if use is None:
        if locker.status == "FREE": return locker
        raise ApiError(409, "LOCKER_NOT_MANUAL", "该柜位不是人工分配，请核实原占用记录")
    if use.id != expected_use_id:
        raise ApiError(409, "LOCKER_USE_CHANGED", "柜位已经分配给其他票券，请刷新后核对")
    use.status = "ENDED"
    use.ended_at = utcnow()
    locker.status = "FREE"
    audit(session, actor=operator, action="MANUAL_LOCKER_ENDED", entity_type="locker", entity_id=locker_id,
          before="IN_USE", after="FREE", reason=reason, request_id=request_id)
    return locker
