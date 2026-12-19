from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base
from app.modules.common import utcnow
from app.modules.rooms.models import Room


class Merchant(Base):
    __tablename__ = "merchants"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str | None] = mapped_column(String(100), nullable=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)
    # 店铺门面图（/media/uploads/... 或外链）；为空时点餐端退回首道菜图。
    image_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class MenuItem(Base):
    __tablename__ = "menu_items"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id"), index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    description: Mapped[str] = mapped_column(String(300), default="", nullable=False)
    category: Mapped[str] = mapped_column(String(50), default="热销推荐", nullable=False)
    image_url: Mapped[str] = mapped_column(String(500), default="", nullable=False)
    price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    stock: Mapped[int | None] = mapped_column(Integer, nullable=True)
    available: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sort_order: Mapped[int] = mapped_column(Integer, default=0, server_default="0", nullable=False)


class RoomQrCode(Base):
    __tablename__ = "room_qr_codes"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    code: Mapped[str] = mapped_column(String(80), unique=True, index=True, nullable=False)
    room_id: Mapped[str] = mapped_column(ForeignKey("rooms.id"), index=True, nullable=False)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    printed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class DiningPickupNumber(Base):
    """Database allocated numbers avoid count/max races across workers."""
    __tablename__ = "dining_pickup_numbers"
    __table_args__ = {"sqlite_autoincrement": True}

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)


class FoodOrder(Base):
    __tablename__ = "food_orders"
    __table_args__ = (UniqueConstraint("pickup_number", name="uq_food_orders_pickup_number"),)

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("orders.id"), unique=True, nullable=False)
    pickup_number: Mapped[int] = mapped_column(ForeignKey("dining_pickup_numbers.id", name="fk_food_orders_pickup_number"), nullable=False)
    utensils: Mapped[int | None] = mapped_column(Integer, nullable=True)
    remark: Mapped[str | None] = mapped_column(String(60), nullable=True)
    # 保留旧订单的使用记录关联，新私汤送餐订单以 room_id 定位。
    room_use_id: Mapped[str | None] = mapped_column(ForeignKey("room_uses.id"), index=True, nullable=True)
    room_id: Mapped[str | None] = mapped_column(ForeignKey("rooms.id"), index=True, nullable=True)
    merchant_id: Mapped[str] = mapped_column(ForeignKey("merchants.id"), index=True, nullable=False)
    dining_scene: Mapped[str] = mapped_column(String(24), index=True, default="PRIVATE_ROOM", nullable=False)
    # 公共餐厅的取餐定位（桌号/取餐点；一期先固定“到店取餐”，字段规则待业务确认）。
    fulfillment_target: Mapped[str | None] = mapped_column(String(120), nullable=True)
    fulfillment_status: Mapped[str] = mapped_column(String(24), index=True, default="NOT_READY", nullable=False)
    exception_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)
    queued_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    items: Mapped[list["FoodOrderItem"]] = relationship(lazy="selectin")
    room: Mapped[Room | None] = relationship(lazy="joined")


class FoodOrderItem(Base):
    __tablename__ = "food_order_items"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    food_order_id: Mapped[str] = mapped_column(ForeignKey("food_orders.id"), index=True, nullable=False)
    menu_item_id: Mapped[str] = mapped_column(ForeignKey("menu_items.id"), nullable=False)
    name_snapshot: Mapped[str] = mapped_column(String(100), nullable=False)
    unit_price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
