from datetime import date, datetime
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth import AuthContext, Role, require_roles
from app.core.config import get_settings
from app.core.database import get_db
from app.core.errors import ApiError
from app.modules.audit import audit
from app.modules.catalog.models import BusinessConfig, RechargeActivity, RechargeActivityWindow, TicketPriceRule
from app.modules.common import new_id, utcnow
from app.modules.dining.models import FoodOrder, FoodOrderItem, MenuItem, Merchant, RoomQrCode
from app.modules.dining.catalog import merchant_description

router = APIRouter(prefix="/api/v1/admin", tags=["administration"])
AdminAuth = Annotated[AuthContext, Depends(require_roles(Role.ADMIN))]

MAX_UPLOAD_BYTES = 2 * 1024 * 1024
IMAGE_SIGNATURES = {"jpg": b"\xff\xd8\xff", "png": b"\x89PNG\r\n\x1a\n"}


class PriceRequest(BaseModel):
    adult_cents: int = Field(ge=0)
    child_cents: int = Field(ge=0)
    is_holiday: bool = False
    note: str = Field(default="", max_length=200)


class ContactRequest(BaseModel):
    text: str = Field(max_length=1000)
    version: int = Field(ge=0)


@router.put("/contact")
def save_contact(payload: ContactRequest, request: Request, auth: AdminAuth,
                 session: Session = Depends(get_db)):
    # The description stores the public copy. The numeric value tracks edits from other tabs.
    key = "business_contact"
    text = payload.text.strip()
    version = payload.version + 1
    conflict = ApiError(409, "CONTACT_CHANGED", "客服内容已更新，请刷新后核对再保存")
    if payload.version == 0:
        session.add(BusinessConfig(key=key, value=version, description=text))
        try:
            session.flush()
        except IntegrityError as exc:
            session.rollback()
            if session.get(BusinessConfig, key):
                raise conflict from exc
            raise
    else:
        result = session.execute(update(BusinessConfig).where(
            BusinessConfig.key == key, BusinessConfig.value == payload.version
        ).values(value=version, description=text))
        if result.rowcount != 1:
            raise conflict
    audit(session, actor=auth.role, action="CONFIG_UPDATED", entity_type="business_config",
          entity_id=key, before=str(payload.version), after=str(version),
          reason="更新联系客服内容" if text else "恢复默认客服说明", request_id=request.state.request_id)
    session.commit()
    return {"text": text, "version": version}


class BusinessHoursRequest(BaseModel):
    opens_at: str = Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    closes_at: str = Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    rest_today: bool
    business_date: date | None = None


@router.post("/business-hours")
def save_business_hours(payload: BusinessHoursRequest, request: Request, auth: AdminAuth,
                        session: Session = Depends(get_db)):
    from app.modules.catalog.business_hours import business_hours, now_beijing

    opening = int(payload.opens_at[:2]) * 60 + int(payload.opens_at[3:])
    closing = int(payload.closes_at[:2]) * 60 + int(payload.closes_at[3:])
    if opening >= closing:
        raise ApiError(422, "BUSINESS_HOURS_INVALID", "结束时间必须晚于开始时间，暂不支持跨日营业")
    today = now_beijing().date()
    if payload.business_date is not None and payload.business_date != today:
        raise ApiError(409, "BUSINESS_DATE_CHANGED", "营业日期已变更，请刷新后重试")
    values = {"business_open_minutes": opening, "business_close_minutes": closing,
              "business_rest_date": int(today.strftime("%Y%m%d")) if payload.rest_today else 0}
    for key, value in values.items():
        record = session.get(BusinessConfig, key, with_for_update=True)
        before = str(record.value) if record else None
        if record is None:
            record = BusinessConfig(key=key, value=value, description="温泉营业时间与今日休息配置")
            session.add(record)
        else:
            record.value = value
        audit(session, actor=auth.role, action="CONFIG_UPDATED", entity_type="business_config",
              entity_id=key, before=before, after=str(value), reason="营业时间与今日休息配置",
              request_id=request.state.request_id)
    session.commit()
    return business_hours(session)


class ActivityRequest(BaseModel):
    id: str | None = Field(default=None, max_length=64)
    name: str = Field(min_length=1, max_length=80)
    principal_cents: int = Field(gt=0)
    gift_cents: int = Field(ge=0)
    active: bool = True
    starts_on: date | None = None
    ends_on: date | None = None


class MenuItemRequest(BaseModel):
    price_cents: int = Field(ge=0)
    stock: int | None = Field(default=None, ge=0)
    available: bool = True
    description: str = Field(default="", max_length=300)


class MerchantPayload(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=100)
    active: bool = True
    image_url: str = Field(default="", max_length=500)


class MenuItemPayload(BaseModel):
    merchant_id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=300)
    category: str = Field(default="热销推荐", min_length=1, max_length=50)
    image_url: str = Field(default="", max_length=500)
    price_cents: int = Field(ge=0)
    stock: int | None = Field(default=None, ge=0)
    available: bool = True


class MenuOrderPayload(BaseModel):
    item_ids: list[str]


class MerchantOrderPayload(BaseModel):
    merchant_ids: list[str]


class RoomCodeRequest(BaseModel):
    active: bool
    reprint: bool = False


@router.get("/config")
def configs(auth: AdminAuth, session: Session = Depends(get_db)):
    records = session.scalars(select(BusinessConfig).order_by(BusinessConfig.key)).all()
    ticket_price_keys = {"ticket_child_cents", "ticket_weekday_child_cents", "ticket_holiday_child_cents"}
    legacy_ticket_descriptions = {
        "公共浴池儿童票价，单位：分": "公共浴池儿童、老人票价，单位：分",
        "公共浴池分票种儿童价格，单位：分": "公共浴池分票种的儿童、老人票价，单位：分",
    }
    return [
        {"key": item.key, "value": item.value, "description": (
            legacy_ticket_descriptions.get(item.description, item.description)
            if item.key in ticket_price_keys else item.description
        )}
        for item in records
    ]


@router.post("/media", status_code=201)
def upload_media(file: UploadFile, request: Request, auth: AdminAuth,
                 session: Session = Depends(get_db)):
    # 只信任文件头魔数，忽略客户端文件名；服务端随机命名，防路径穿越与覆盖。
    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    extension = next((name for name, magic in IMAGE_SIGNATURES.items() if data.startswith(magic)), None)
    if extension is None:
        raise ApiError(415, "MEDIA_INVALID", "仅支持 JPG 或 PNG 图片")
    if len(data) > MAX_UPLOAD_BYTES:
        raise ApiError(413, "MEDIA_TOO_LARGE", "图片不能超过 2MB")
    uploads = Path(get_settings().media_dir) / "uploads"
    uploads.mkdir(parents=True, exist_ok=True)
    filename = f"{new_id('img')}.{extension}"
    (uploads / filename).write_bytes(data)
    audit(session, actor=auth.role, action="MEDIA_UPLOADED", entity_type="media_file",
          entity_id=filename, before=None, after=f"{len(data)}:{extension}",
          reason="管理员上传图片", request_id=request.state.request_id)
    session.commit()
    return {"url": f"/media/uploads/{filename}"}


@router.get("/merchants")
def merchants(auth: AdminAuth, session: Session = Depends(get_db)):
    records = session.scalars(select(Merchant).order_by(Merchant.sort_order, Merchant.name, Merchant.id)).all()
    return [{"id": item.id, "name": item.name, "image_url": item.image_url, "active": item.active,
             "description": merchant_description(item), "sort_order": item.sort_order,
             "item_count": len(session.scalars(select(MenuItem.id).where(MenuItem.merchant_id == item.id)).all())}
            for item in records]


@router.put("/merchants/order")
def reorder_merchants(payload: MerchantOrderPayload, request: Request, auth: AdminAuth,
                      session: Session = Depends(get_db)):
    records = session.scalars(select(Merchant).order_by(Merchant.sort_order, Merchant.name, Merchant.id)
                              .with_for_update()).all()
    ids = payload.merchant_ids
    if len(ids) != len(set(ids)) or set(ids) != {item.id for item in records}:
        raise ApiError(409, "MERCHANT_ORDER_STALE", "商家列表已变化，请刷新后重新排序")
    previous = [item.id for item in records]
    positions = {merchant_id: index for index, merchant_id in enumerate(ids)}
    for item in records:
        item.sort_order = positions[item.id]
    audit(session, actor=auth.role, action="MERCHANT_ORDER_UPDATED", entity_type="merchant_list",
          entity_id="all", before=None, after=None,
          reason=f"管理员调整商家顺序：{previous!r} -> {ids!r}", request_id=request.state.request_id)
    session.commit()
    return {"merchant_ids": ids}


@router.post("/merchants", status_code=201)
def create_merchant(payload: MerchantPayload, request: Request, auth: AdminAuth,
                    session: Session = Depends(get_db)):
    name = payload.name.strip()
    if not name:
        raise ApiError(422, "MERCHANT_NAME_REQUIRED", "商家名称不能为空")
    image_url = payload.image_url.strip() or None
    last_position = session.scalar(select(func.max(Merchant.sort_order)))
    merchant = Merchant(id=new_id("merchant"), name=name, active=payload.active, image_url=image_url,
                        description=payload.description.strip() or None,
                        sort_order=(last_position + 1) if last_position is not None else 0)
    session.add(merchant)
    audit(session, actor=auth.role, action="MERCHANT_CREATED", entity_type="merchant",
          entity_id=merchant.id, before=None, after=f"{merchant.name}:{merchant.active}:{image_url or '-'}",
          reason=f"管理员新增商家；副标题：{merchant.description or ''}", request_id=request.state.request_id)
    session.commit()
    return {"id": merchant.id, "name": merchant.name, "active": merchant.active,
            "image_url": merchant.image_url, "description": merchant_description(merchant), "item_count": 0}


@router.patch("/merchants/{merchant_id}")
def update_merchant(merchant_id: str, payload: MerchantPayload, request: Request, auth: AdminAuth,
                    session: Session = Depends(get_db)):
    merchant = session.get(Merchant, merchant_id, with_for_update=True)
    if merchant is None:
        raise ApiError(404, "MERCHANT_NOT_FOUND", "商家不存在")
    name = payload.name.strip()
    if not name:
        raise ApiError(422, "MERCHANT_NAME_REQUIRED", "商家名称不能为空")
    before = f"{merchant.name}:{merchant.active}:{merchant.image_url or '-'}"
    previous_description = merchant.description or ""
    merchant.name = name
    merchant.active = payload.active
    merchant.image_url = payload.image_url.strip() or None
    if "description" in payload.model_fields_set:
        merchant.description = payload.description.strip() or None
    audit(session, actor=auth.role, action="MERCHANT_UPDATED", entity_type="merchant",
          entity_id=merchant.id, before=before,
          after=f"{merchant.name}:{merchant.active}:{merchant.image_url or '-'}",
          reason=f"管理员修改商家；副标题：{previous_description!r} -> {merchant.description or ''!r}", request_id=request.state.request_id)
    session.commit()
    return {"id": merchant.id, "name": merchant.name, "active": merchant.active,
            "image_url": merchant.image_url, "description": merchant_description(merchant)}


@router.delete("/merchants/{merchant_id}")
def delete_merchant(merchant_id: str, request: Request, auth: AdminAuth,
                    session: Session = Depends(get_db)):
    merchant = session.get(Merchant, merchant_id, with_for_update=True)
    if merchant is None:
        raise ApiError(404, "MERCHANT_NOT_FOUND", "商家不存在")
    has_items = session.scalar(select(MenuItem.id).where(MenuItem.merchant_id == merchant.id).limit(1))
    has_orders = session.scalar(select(FoodOrder.id).where(FoodOrder.merchant_id == merchant.id).limit(1))
    if has_items or has_orders:
        raise ApiError(409, "MERCHANT_IN_USE", "商家仍有商品或历史订单，请先下架并停用商家")
    before = f"{merchant.name}:{merchant.active}"
    audit(session, actor=auth.role, action="MERCHANT_DELETED", entity_type="merchant",
          entity_id=merchant.id, before=before, after="DELETED",
          reason="管理员删除商家", request_id=request.state.request_id)
    session.delete(merchant)
    session.commit()
    return {"deleted": True, "id": merchant_id}


@router.get("/menu-items")
def menu_items(auth: AdminAuth, session: Session = Depends(get_db)):
    records = session.execute(select(MenuItem, Merchant).join(
        Merchant, MenuItem.merchant_id == Merchant.id).order_by(Merchant.name, Merchant.id, MenuItem.sort_order, MenuItem.category, MenuItem.name, MenuItem.id)).all()
    return [{"id": item.id, "merchant_id": item.merchant_id, "merchant_name": merchant.name,
             "merchant_active": merchant.active, "name": item.name, "description": item.description,
             "category": item.category, "image_url": item.image_url, "price_cents": item.price_cents,
             "stock": item.stock, "available": item.available, "sort_order": item.sort_order} for item, merchant in records]


@router.put("/merchants/{merchant_id}/menu-order")
def reorder_menu(merchant_id: str, payload: MenuOrderPayload, request: Request, auth: AdminAuth,
                 session: Session = Depends(get_db)):
    merchant = session.get(Merchant, merchant_id, with_for_update=True)
    if merchant is None:
        raise ApiError(404, "MERCHANT_NOT_FOUND", "商家不存在")
    items = session.scalars(select(MenuItem).where(MenuItem.merchant_id == merchant_id)
                            .order_by(MenuItem.sort_order, MenuItem.category, MenuItem.name, MenuItem.id)
                            .with_for_update()).all()
    ids = payload.item_ids
    if len(ids) != len(set(ids)) or set(ids) != {item.id for item in items}:
        raise ApiError(409, "MENU_ORDER_STALE", "商品列表已变化，请刷新后重新排序")
    previous = [item.id for item in items]
    positions = {item_id: index for index, item_id in enumerate(ids)}
    for item in items:
        item.sort_order = positions[item.id]
    audit(session, actor=auth.role, action="MENU_ORDER_UPDATED", entity_type="merchant",
          entity_id=merchant_id, before=None, after=None,
          reason=f"管理员调整商品顺序：{previous!r} -> {ids!r}", request_id=request.state.request_id)
    session.commit()
    return {"merchant_id": merchant_id, "item_ids": ids}


@router.post("/menu-items", status_code=201)
def create_menu_item(payload: MenuItemPayload, request: Request, auth: AdminAuth,
                     session: Session = Depends(get_db)):
    merchant = session.get(Merchant, payload.merchant_id, with_for_update=True)
    if merchant is None:
        raise ApiError(404, "MERCHANT_NOT_FOUND", "商家不存在")
    name, category = payload.name.strip(), payload.category.strip()
    if not name or not category:
        raise ApiError(422, "MENU_ITEM_FIELDS_REQUIRED", "商品名称和分类不能为空")
    last_position = session.scalar(select(func.max(MenuItem.sort_order)).where(MenuItem.merchant_id == merchant.id))
    item = MenuItem(id=new_id("menu"), merchant_id=merchant.id, name=name,
                    description=payload.description, category=category,
                    image_url=payload.image_url, price_cents=payload.price_cents,
                    stock=payload.stock, available=payload.available,
                    sort_order=(last_position + 1) if last_position is not None else 0)
    session.add(item)
    audit(session, actor=auth.role, action="MENU_ITEM_CREATED", entity_type="menu_item",
          entity_id=item.id, before=None, after=f"{item.name}:{item.price_cents}",
          reason="管理员新增商品", request_id=request.state.request_id)
    session.commit()
    return {"id": item.id, "merchant_id": item.merchant_id, "name": item.name,
            "price_cents": item.price_cents, "stock": item.stock, "available": item.available,
            "category": item.category, "image_url": item.image_url, "description": item.description}


@router.patch("/menu-items/{item_id}")
def update_menu_item_full(item_id: str, payload: MenuItemPayload, request: Request, auth: AdminAuth,
                          session: Session = Depends(get_db)):
    item = session.get(MenuItem, item_id, with_for_update=True)
    if item is None:
        raise ApiError(404, "MENU_ITEM_NOT_FOUND", "商品不存在")
    merchant = session.get(Merchant, payload.merchant_id)
    if merchant is None:
        raise ApiError(404, "MERCHANT_NOT_FOUND", "商家不存在")
    name, category = payload.name.strip(), payload.category.strip()
    if not name or not category:
        raise ApiError(422, "MENU_ITEM_FIELDS_REQUIRED", "商品名称和分类不能为空")
    before = f"{item.name}:{item.price_cents}:{item.available}"
    if item.merchant_id != merchant.id:
        last_position = session.scalar(select(func.max(MenuItem.sort_order)).where(MenuItem.merchant_id == merchant.id))
        item.sort_order = (last_position + 1) if last_position is not None else 0
    item.merchant_id = merchant.id
    item.name = name
    item.description = payload.description
    item.category = category
    item.image_url = payload.image_url
    item.price_cents = payload.price_cents
    item.stock = payload.stock
    item.available = payload.available
    audit(session, actor=auth.role, action="MENU_ITEM_UPDATED", entity_type="menu_item",
          entity_id=item.id, before=before, after=f"{item.name}:{item.price_cents}:{item.available}",
          reason="管理员修改商品", request_id=request.state.request_id)
    session.commit()
    return {"id": item.id, "merchant_id": item.merchant_id, "name": item.name,
            "price_cents": item.price_cents, "stock": item.stock, "available": item.available,
            "category": item.category, "image_url": item.image_url, "description": item.description}


@router.delete("/menu-items/{item_id}")
def delete_menu_item(item_id: str, request: Request, auth: AdminAuth,
                     session: Session = Depends(get_db)):
    item = session.get(MenuItem, item_id, with_for_update=True)
    if item is None:
        raise ApiError(404, "MENU_ITEM_NOT_FOUND", "商品不存在")
    has_orders = session.scalar(select(FoodOrderItem.id).where(FoodOrderItem.menu_item_id == item.id).limit(1))
    if has_orders:
        raise ApiError(409, "MENU_ITEM_IN_USE", "商品已有历史订单，不能删除，请改为下架")
    before = f"{item.name}:{item.price_cents}:{item.available}"
    audit(session, actor=auth.role, action="MENU_ITEM_DELETED", entity_type="menu_item",
          entity_id=item.id, before=before, after="DELETED",
          reason="管理员删除商品", request_id=request.state.request_id)
    session.delete(item)
    session.commit()
    return {"deleted": True, "id": item_id}


@router.post("/ticket-prices/{visit_date}")
def update_ticket_price(visit_date: date, payload: PriceRequest, request: Request,
                        auth: AdminAuth, session: Session = Depends(get_db)):
    rule = session.get(TicketPriceRule, visit_date, with_for_update=True)
    before = str(rule.adult_cents) if rule else None
    if rule is None:
        rule = TicketPriceRule(visit_date=visit_date, **payload.model_dump())
        session.add(rule)
    else:
        for key, value in payload.model_dump().items():
            setattr(rule, key, value)
    audit(session, actor=auth.role, action="TICKET_PRICE_UPDATED", entity_type="ticket_price_rule",
          entity_id=str(visit_date), before=before, after=str(rule.adult_cents), reason=payload.note,
          request_id=request.state.request_id)
    session.commit()
    return {"visit_date": rule.visit_date, "adult_cents": rule.adult_cents,
            "child_cents": rule.child_cents, "is_holiday": rule.is_holiday}


@router.post("/recharge-activities")
def update_activity(payload: ActivityRequest, request: Request, auth: AdminAuth,
                    session: Session = Depends(get_db)):
    if payload.starts_on and payload.ends_on and payload.ends_on < payload.starts_on:
        raise ApiError(422, "ACTIVITY_DATE_INVALID", "活动结束日期不能早于开始日期")
    activity_id = payload.id or new_id("act")
    activity = session.get(RechargeActivity, activity_id, with_for_update=True)
    before = f"{activity.principal_cents}:{activity.gift_cents}:{activity.active}" if activity else None
    values = payload.model_dump(exclude={"id", "starts_on", "ends_on"})
    if activity is None:
        activity = RechargeActivity(id=activity_id, **values)
        session.add(activity)
    else:
        for key, value in values.items():
            setattr(activity, key, value)
    window = session.get(RechargeActivityWindow, activity_id)
    if payload.starts_on is None and payload.ends_on is None:
        if window:
            session.delete(window)
    else:
        if window is None:
            window = RechargeActivityWindow(activity_id=activity_id)
            session.add(window)
        window.starts_on = payload.starts_on
        window.ends_on = payload.ends_on
    audit(session, actor=auth.role, action="RECHARGE_ACTIVITY_UPDATED", entity_type="recharge_activity",
          entity_id=activity.id, before=before,
          after=f"{activity.principal_cents}:{activity.gift_cents}:{activity.active}",
          reason="Administrator configuration", request_id=request.state.request_id)
    session.commit()
    return {"id": activity.id, "name": activity.name, "principal_cents": activity.principal_cents,
            "gift_cents": activity.gift_cents, "active": activity.active,
            "starts_on": payload.starts_on, "ends_on": payload.ends_on}


@router.post("/menu-items/{item_id}")
def update_menu_item(item_id: str, payload: MenuItemRequest, request: Request,
                     auth: AdminAuth, session: Session = Depends(get_db)):
    item = session.get(MenuItem, item_id, with_for_update=True)
    if item is None:
        raise ApiError(404, "MENU_ITEM_NOT_FOUND", "Menu item not found")
    before = str(item.price_cents)
    item.price_cents = payload.price_cents
    item.stock = payload.stock
    item.available = payload.available
    item.description = payload.description
    audit(session, actor=auth.role, action="MENU_ITEM_UPDATED", entity_type="menu_item", entity_id=item.id,
          before=before, after=str(item.price_cents), reason=payload.description,
          request_id=request.state.request_id)
    session.commit()
    return {"id": item.id, "price_cents": item.price_cents, "stock": item.stock, "available": item.available}


@router.post("/room-codes/{qr_id}")
def update_room_code(qr_id: str, payload: RoomCodeRequest, request: Request,
                     auth: AdminAuth, session: Session = Depends(get_db)):
    qr = session.get(RoomQrCode, qr_id, with_for_update=True)
    if qr is None:
        raise ApiError(404, "ROOM_CODE_NOT_FOUND", "Room code not found")
    before = f"{qr.active}:{qr.version}"
    qr.active = payload.active
    if payload.reprint:
        qr.version += 1
        qr.printed_at = utcnow()
    audit(session, actor=auth.role, action="ROOM_CODE_UPDATED", entity_type="room_qr_code", entity_id=qr.id,
          before=before, after=f"{qr.active}:{qr.version}", reason="Administrator room-code update",
          request_id=request.state.request_id)
    session.commit()
    return {"id": qr.id, "code": qr.code, "active": qr.active, "version": qr.version,
            "printed_at": qr.printed_at}
