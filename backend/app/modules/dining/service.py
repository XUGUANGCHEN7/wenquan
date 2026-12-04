from datetime import timedelta
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ApiError
from app.modules.common import new_business_no, new_id, utcnow
from app.modules.dining.models import DiningPickupNumber, FoodOrder, FoodOrderItem, MenuItem, Merchant, RoomQrCode
from app.modules.payments.models import Order
from app.modules.rooms.models import Room, RoomBlock, RoomUse

if TYPE_CHECKING:
    from app.modules.devices.models import DeviceTask


class DiningService:
    @staticmethod
    def orderable_room_uses():
        now = utcnow()
        blocked = select(RoomBlock.id).where(
            RoomBlock.room_id == RoomUse.room_id,
            RoomBlock.kind.in_(("MAINTENANCE", "MANUAL")),
            RoomBlock.start_at <= now, RoomBlock.end_at > now,
        ).exists()
        return select(RoomUse).join(Room, Room.id == RoomUse.room_id).where(
            Room.active.is_(True), Room.in_inventory.is_(True), ~blocked,
            RoomUse.status == "ACTIVE", RoomUse.actual_start_at <= now, RoomUse.actual_end_at > now,
        )

    @staticmethod
    def orderable_use_for_room(session: Session, room_id: str) -> RoomUse | None:
        return session.scalar(DiningService.orderable_room_uses().where(RoomUse.room_id == room_id)
                              .order_by(RoomUse.actual_start_at.desc()).limit(1))

    @staticmethod
    def _deliverable_use(session: Session, room_use_id: str) -> RoomUse | None:
        return session.scalar(DiningService.orderable_room_uses().where(RoomUse.id == room_use_id))

    @staticmethod
    def create_order(session: Session, *, member_id: str | None, room_code: str | None,
                     items: list[tuple[str, int]], dining_scene: str = "PRIVATE_ROOM",
                     fulfillment_target: str | None = None, utensils: int | None = None) -> tuple[FoodOrder, Order]:
        if utensils is not None and (type(utensils) is not int or not 0 <= utensils <= 10):
            raise ApiError(422, "UTENSILS_INVALID", "Utensils must be an integer from 0 to 10")
        if dining_scene not in ("PRIVATE_ROOM", "PUBLIC_RESTAURANT"):
            raise ApiError(422, "DINING_SCENE_INVALID", "Unsupported dining scene")
        use = None
        if dining_scene == "PRIVATE_ROOM":
            if not room_code or len(room_code.strip()) < 2:
                raise ApiError(422, "ROOM_CODE_REQUIRED", "Private room orders require a room code")
            qr = session.scalar(select(RoomQrCode).where(RoomQrCode.code == room_code.upper()))
            if qr is None or not qr.active:
                raise ApiError(404, "ROOM_CODE_INVALID", "Room code is invalid or disabled")
            use = DiningService.orderable_use_for_room(session, qr.room_id)
            if use is None:
                raise ApiError(409, "ROOM_NOT_AVAILABLE", "Room is not available for new dining orders")
        elif room_code:
            raise ApiError(422, "SCENE_CONFLICT", "Public restaurant orders must not carry a room code")
        if not items or any(quantity <= 0 or quantity > 50 for _, quantity in items):
            raise ApiError(422, "CART_INVALID", "Cart must contain positive item quantities")
        item_ids = [item_id for item_id, _ in items]
        records = {item.id: item for item in session.scalars(
            select(MenuItem).where(MenuItem.id.in_(item_ids)))}
        if len(records) != len(set(item_ids)):
            raise ApiError(404, "MENU_ITEM_NOT_FOUND", "A menu item was not found")
        if any(not records[item_id].available for item_id, _ in items):
            raise ApiError(409, "MENU_ITEM_UNAVAILABLE", "A menu item is unavailable")
        if len({records[item_id].merchant_id for item_id, _ in items}) != 1:
            raise ApiError(422, "SINGLE_MERCHANT_REQUIRED", "Each order must belong to one merchant")
        merchant_ids = {records[item_id].merchant_id for item_id, _ in items}
        active_merchants = set(session.scalars(select(Merchant.id).where(
            Merchant.id.in_(merchant_ids), Merchant.active.is_(True))).all())
        if active_merchants != merchant_ids:
            raise ApiError(409, "MERCHANT_UNAVAILABLE", "Merchant is not accepting orders")
        amount = sum(records[item_id].price_cents * quantity for item_id, quantity in items)
        pickup = DiningPickupNumber()
        session.add(pickup)
        session.flush()
        order = Order(id=new_id("ord"), order_no=new_business_no("FD"), member_id=member_id,
                      order_type="FOOD", amount_cents=amount)
        food = FoodOrder(id=new_id("foo"), order_id=order.id,
                         pickup_number=pickup.id,
                         utensils=(2 if utensils is None else utensils) if dining_scene == "PRIVATE_ROOM" else None,
                         room_use_id=use.id if use else None,
                         room_id=use.room_id if use else None,
                         merchant_id=records[items[0][0]].merchant_id,
                         dining_scene=dining_scene,
                         fulfillment_target=(fulfillment_target or "").strip() or None)
        order.business_id = food.id
        # No ORM order relationship is mapped, so flush the FK parent first.
        session.add(order)
        session.flush()
        session.add(food)
        session.flush()
        for item_id, quantity in items:
            item = records[item_id]
            if item.stock is not None and item.stock < quantity:
                raise ApiError(409, "MENU_ITEM_UNAVAILABLE", f"Insufficient stock for {item.name}")
            session.add(FoodOrderItem(id=new_id("foi"), food_order_id=food.id, menu_item_id=item.id,
                                      name_snapshot=item.name, unit_price_cents=item.price_cents, quantity=quantity))
        session.flush()
        return food, order

    @staticmethod
    def ticket_payload(session: Session, order: Order, food: FoodOrder) -> dict:
        merchant = session.get(Merchant, food.merchant_id)
        if food.dining_scene == "PUBLIC_RESTAURANT":
            location = f"公共餐厅 · {food.fulfillment_target or '到店取餐'}"
        elif food.room is not None:
            location = f"{food.room.number} 号私汤房"
        else:
            location = "私汤房"
        paid_at = order.paid_at or utcnow()
        local_time = (paid_at + timedelta(hours=8)).strftime("%Y-%m-%d %H:%M")
        return {
            "pickup_no": f"Q{food.pickup_number:04d}",
            "order_no": order.order_no,
            "merchant_name": merchant.name if merchant else "",
            "dining_scene": food.dining_scene,
            "location": location,
            "utensils": food.utensils,
            "created_at": local_time,
            "amount_cents": order.amount_cents,
            "items": [{"name": line.name_snapshot, "quantity": line.quantity,
                       "unit_price_cents": line.unit_price_cents} for line in food.items],
        }

    @staticmethod
    def queue_print_task(session: Session, order: Order, food: FoodOrder, *,
                         idempotency_key: str | None = None) -> "DeviceTask":
        from app.modules.devices.service import DeviceService

        return DeviceService.create_task(session, task_type="PRINT_FOOD_TICKET",
                                         idempotency_key=idempotency_key or f"print-food-{order.order_no}",
                                         operator="system:dining", room_id=food.room_id,
                                         payload=DiningService.ticket_payload(session, order, food))

    @staticmethod
    def mark_paid(session: Session, order: Order) -> str:
        food = session.get(FoodOrder, order.business_id, with_for_update=True)
        if food is None:
            raise ApiError(409, "ORDER_INVALID", "Food order is missing")
        if food.fulfillment_status in ("QUEUED", "ACCEPTED", "PREPARING", "DELIVERED"):
            return "PAID"
        if food.fulfillment_status == "EXCEPTION":
            return "EXCEPTION"
        if food.dining_scene == "PRIVATE_ROOM":
            use = DiningService._deliverable_use(session, food.room_use_id)
            if use is None:
                food.fulfillment_status = "EXCEPTION"
                food.exception_reason = "Original room use is no longer deliverable"
                session.flush()
                return "EXCEPTION"
        # 公共餐厅订单不依赖房间使用状态；只要商家仍可接单、菜品仍可售即视为可履约。
        for line in food.items:
            item = session.get(MenuItem, line.menu_item_id, with_for_update=True)
            if item is None or not item.available or (item.stock is not None and item.stock < line.quantity):
                food.fulfillment_status = "EXCEPTION"
                food.exception_reason = f"Menu item unavailable: {line.name_snapshot}"
                session.flush()
                return "EXCEPTION"
        for line in food.items:
            item = session.get(MenuItem, line.menu_item_id)
            if item.stock is not None:
                item.stock -= line.quantity
        food.fulfillment_status = "QUEUED"
        food.queued_at = utcnow()
        session.flush()
        DiningService.queue_print_task(session, order, food)
        return "PAID"

    @staticmethod
    def advance(session: Session, food_order_id: str, target: str, *, actor: str,
                reason: str, request_id: str) -> FoodOrder:
        from app.modules.audit import audit

        food = session.get(FoodOrder, food_order_id, with_for_update=True)
        allowed = {"QUEUED": "ACCEPTED", "ACCEPTED": "PREPARING", "PREPARING": "DELIVERED"}
        if food is None or allowed.get(food.fulfillment_status) != target:
            raise ApiError(409, "FULFILLMENT_TRANSITION_INVALID", "Unsupported fulfillment transition")
        before = food.fulfillment_status
        food.fulfillment_status = target
        if target == "DELIVERED":
            food.delivered_at = utcnow()
        audit(session, actor=actor, action="FOOD_FULFILLMENT", entity_type="food_order",
              entity_id=food.id, before=before, after=target, reason=reason, request_id=request_id)
        session.flush()
        return food
