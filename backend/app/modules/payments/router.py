from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.auth import AuthContext, OptionalAuth, Role, require_roles
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.errors import ApiError
from app.modules.payments.models import Order, Payment, Refund
from app.modules.payments.service import PaymentService
from app.modules.payments.wechat_pay import (
    REFUND_STATUS,
    WechatPayClient,
    get_wechat_pay_client,
    payment_description,
)

router = APIRouter(prefix="/api/v1/payments", tags=["payments"])
MemberAuth = Annotated[AuthContext, Depends(require_roles(Role.MEMBER))]


def get_optional_wechat_pay_client(
    settings: Settings = Depends(get_settings),
) -> WechatPayClient | None:
    if settings.payment_provider != "wechat":
        return None
    return get_wechat_pay_client()


@router.post("/{payment_no}/mock-confirm")
def mock_confirm(
    payment_no: str,
    auth: OptionalAuth,
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
):
    enabled = settings.dev_auth_enabled and not settings.is_production and settings.payment_provider == "mock"
    payment = PaymentService.confirm_mock(
        session, payment_no, member_id=auth.member_id if auth else None, mock_enabled=enabled
    )
    session.commit()
    return {"payment_no": payment.payment_no, "status": payment.status.lower(), "mode": "mock"}


@router.post("/{payment_no}/wechat/prepay")
def wechat_prepay(
    payment_no: str,
    auth: MemberAuth,
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    client: WechatPayClient | None = Depends(get_optional_wechat_pay_client),
):
    payment = session.scalar(select(Payment).where(Payment.payment_no == payment_no))
    if payment is None:
        raise ApiError(404, "PAYMENT_NOT_FOUND", "Payment not found")
    order = session.get(Order, payment.order_id)
    if order is None:
        raise ApiError(404, "ORDER_NOT_FOUND", "Order not found")
    if order.member_id is not None and order.member_id != auth.member_id:
        raise ApiError(403, "RESOURCE_FORBIDDEN", "You can only pay your own order")
    if payment.method != "WECHAT":
        raise ApiError(409, "PAYMENT_METHOD_CONFLICT", "Only WeChat payments can use JSAPI prepay")
    if payment.status == "SUCCESS":
        return {"mode": "paid"}
    if order.status != "PENDING":
        raise ApiError(409, "ORDER_NOT_PAYABLE", "Order is not pending payment")
    if settings.payment_provider != "wechat":
        return {"mode": "mock"}
    if client is None:
        raise ApiError(503, "WECHAT_PAY_NOT_CONFIGURED", "微信支付参数未配置完整")
    if not auth.appid or not auth.openid:
        raise ApiError(403, "MEMBER_IDENTITY_REQUIRED", "请先在小程序内登录后再支付")
    if auth.appid not in {settings.wechat_ticket_appid, settings.wechat_dining_appid}:
        raise ApiError(403, "WECHAT_APP_MISMATCH", "当前小程序未绑定微信支付")
    prepay_id = client.create_jsapi_order(
        appid=auth.appid,
        openid=auth.openid,
        out_trade_no=payment.payment_no,
        description=payment_description(order.order_type),
        amount_cents=payment.amount_cents,
    )
    return {"mode": "wechat", **client.jsapi_params(appid=auth.appid, prepay_id=prepay_id)}


@router.post("/wechat/notify")
async def wechat_notify(
    request: Request,
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    client: WechatPayClient | None = Depends(get_optional_wechat_pay_client),
):
    if client is None:
        return JSONResponse(status_code=503, content={"code": "FAIL", "message": "微信支付未启用"})
    body = await request.body()
    try:
        parsed = client.parse_notify(request.headers, body)
        resource = parsed["resource"]
        if not parsed["event_type"].startswith("TRANSACTION."):
            return {"code": "SUCCESS", "message": "成功"}
        if resource.get("trade_state") != "SUCCESS":
            return {"code": "SUCCESS", "message": "成功"}
        if str(resource.get("mchid") or "") != settings.wechat_pay_mchid:
            raise ApiError(400, "WECHAT_NOTIFY_INVALID", "微信支付商户号不匹配")
        appid = str(resource.get("appid") or "")
        if appid not in {settings.wechat_ticket_appid, settings.wechat_dining_appid}:
            raise ApiError(400, "WECHAT_NOTIFY_INVALID", "微信支付小程序 AppID 不匹配")
        amount = resource.get("amount") if isinstance(resource.get("amount"), dict) else {}
        PaymentService.confirm_wechat(
            session,
            payment_no=str(resource.get("out_trade_no") or ""),
            transaction_id=str(resource.get("transaction_id") or ""),
            amount_cents=int(amount.get("total") or 0),
        )
        session.commit()
        return {"code": "SUCCESS", "message": "成功"}
    except ApiError as exc:
        session.rollback()
        return JSONResponse(status_code=400, content={"code": "FAIL", "message": exc.message})
    except Exception:
        session.rollback()
        return JSONResponse(status_code=500, content={"code": "FAIL", "message": "处理支付回调失败"})


@router.post("/wechat/refund-notify")
async def wechat_refund_notify(
    request: Request,
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    client: WechatPayClient | None = Depends(get_optional_wechat_pay_client),
):
    if client is None:
        return JSONResponse(status_code=503, content={"code": "FAIL", "message": "微信支付未启用"})
    body = await request.body()
    try:
        parsed = client.parse_notify(request.headers, body)
        resource = parsed["resource"]
        if not parsed["event_type"].startswith("REFUND."):
            return {"code": "SUCCESS", "message": "成功"}
        if str(resource.get("mchid") or "") != settings.wechat_pay_mchid:
            raise ApiError(400, "WECHAT_NOTIFY_INVALID", "微信支付商户号不匹配")
        refund = session.scalar(
            select(Refund).where(Refund.refund_no == str(resource.get("out_refund_no") or "")).with_for_update()
        )
        if refund is None:
            raise ApiError(404, "REFUND_NOT_FOUND", "退款单不存在")
        amount = resource.get("amount") if isinstance(resource.get("amount"), dict) else {}
        if int(amount.get("refund") or 0) != refund.amount_cents:
            raise ApiError(400, "WECHAT_NOTIFY_INVALID", "微信退款金额与退款单不一致")
        from app.modules.payments.refunds import RefundService

        RefundService.apply_channel_result(
            session,
            refund,
            status=REFUND_STATUS.get(str(resource.get("refund_status") or ""), "UNKNOWN"),
            channel_reference=str(resource.get("refund_id") or ""),
        )
        session.commit()
        return {"code": "SUCCESS", "message": "成功"}
    except ApiError as exc:
        session.rollback()
        return JSONResponse(status_code=400, content={"code": "FAIL", "message": exc.message})
    except Exception:
        session.rollback()
        return JSONResponse(status_code=500, content={"code": "FAIL", "message": "处理退款回调失败"})
