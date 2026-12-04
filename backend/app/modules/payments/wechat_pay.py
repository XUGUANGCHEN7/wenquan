"""WeChat Pay API v3 transport for JSAPI payments and refunds.

Only the public-key mode recommended for new merchants is supported:
configure the merchant API certificate serial number, the merchant private
key, and the WeChat Pay public key ID/file issued on the merchant platform.
"""
from __future__ import annotations

import base64
import json
import secrets
import time
from functools import lru_cache
from pathlib import Path
from typing import Mapping
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import Settings, get_settings
from app.core.errors import ApiError

ORDER_DESCRIPTIONS = {
    "TICKET": "温泉门票",
    "FOOD": "温泉餐饮",
    "RECHARGE": "会员储值",
    "PRIVATE": "私汤预订",
    "DEPOSIT": "手牌押金",
    "EXTENSION": "私汤加时",
}
REFUND_STATUS = {
    "SUCCESS": "SUCCESS",
    "PROCESSING": "ACCEPTED",
    "CLOSED": "FAILED",
    "ABNORMAL": "UNKNOWN",
}


def payment_description(order_type: str) -> str:
    return ORDER_DESCRIPTIONS.get(order_type, "温泉消费")


def _header(headers: Mapping[str, str], name: str) -> str:
    for key, value in headers.items():
        if key.lower() == name:
            return value
    return ""


class WechatPayClient:
    def __init__(
        self,
        *,
        mchid: str,
        api_v3_key: str,
        cert_serial_no: str,
        private_key_path: str,
        public_key_id: str,
        public_key_path: str,
        notify_url: str,
        refund_notify_url: str = "",
        api_base: str = "https://api.mch.weixin.qq.com",
    ):
        self.mchid = mchid
        self._api_v3_key = api_v3_key
        self.cert_serial_no = cert_serial_no
        self.public_key_id = public_key_id
        self.notify_url = notify_url
        self.refund_notify_url = refund_notify_url
        self.api_base = api_base.rstrip("/")
        self._private_key = self._read_private_key(private_key_path)
        self._public_key = self._read_public_key(public_key_path)

    @staticmethod
    def _read_private_key(path: str):
        try:
            return serialization.load_pem_private_key(Path(path).read_bytes(), password=None)
        except (OSError, ValueError, TypeError):
            raise ApiError(503, "WECHAT_PAY_NOT_CONFIGURED", "微信支付商户私钥不可用") from None

    @staticmethod
    def _read_public_key(path: str):
        try:
            payload = Path(path).read_bytes()
            try:
                return serialization.load_pem_public_key(payload)
            except ValueError:
                certificate = x509.load_pem_x509_certificate(payload)
                return certificate.public_key()
        except (OSError, ValueError, TypeError):
            raise ApiError(503, "WECHAT_PAY_NOT_CONFIGURED", "微信支付公钥不可用") from None

    def _sign(self, message: str) -> str:
        signature = self._private_key.sign(
            message.encode("utf-8"), padding.PKCS1v15(), hashes.SHA256()
        )
        return base64.b64encode(signature).decode("ascii")

    def _authorization(self, method: str, path: str, body: str) -> str:
        timestamp = str(int(time.time()))
        nonce = secrets.token_hex(16)
        message = f"{method}\n{path}\n{timestamp}\n{nonce}\n{body}\n"
        signature = self._sign(message)
        return (
            'WECHATPAY2-SHA256-RSA2048 '
            f'mchid="{self.mchid}",nonce_str="{nonce}",signature="{signature}",'
            f'timestamp="{timestamp}",serial_no="{self.cert_serial_no}"'
        )

    def _request(self, method: str, path: str, payload: dict | None = None) -> dict:
        body = "" if payload is None else json.dumps(
            payload, ensure_ascii=False, separators=(",", ":")
        )
        request = Request(
            self.api_base + path,
            data=body.encode("utf-8") if body else None,
            headers={
                "Accept": "application/json",
                "Content-Type": "application/json",
                "Authorization": self._authorization(method, path, body),
            },
            method=method,
        )
        try:
            with urlopen(request, timeout=15) as response:
                raw = response.read()
        except HTTPError as error:
            try:
                details = json.loads(error.read() or b"{}")
            except ValueError:
                details = {}
            code = str(details.get("code") or "WECHAT_PAY_FAILED")[:64]
            message = str(details.get("message") or "微信支付请求失败")[:160]
            raise ApiError(502, "WECHAT_PAY_FAILED", f"{message}（{code}）") from None
        except (URLError, TimeoutError, OSError):
            raise ApiError(502, "WECHAT_PAY_UNAVAILABLE", "微信支付暂不可用，请稍后重试") from None
        if not raw:
            return {}
        try:
            result = json.loads(raw)
        except ValueError:
            raise ApiError(502, "WECHAT_PAY_UNAVAILABLE", "微信支付返回异常，请稍后重试") from None
        if not isinstance(result, dict):
            raise ApiError(502, "WECHAT_PAY_UNAVAILABLE", "微信支付返回异常，请稍后重试")
        return result

    def create_jsapi_order(
        self,
        *,
        appid: str,
        openid: str,
        out_trade_no: str,
        description: str,
        amount_cents: int,
        notify_url: str | None = None,
    ) -> str:
        if amount_cents <= 0:
            raise ApiError(422, "PAYMENT_AMOUNT_INVALID", "支付金额必须大于 0")
        result = self._request(
            "POST",
            "/v3/pay/transactions/jsapi",
            {
                "appid": appid,
                "mchid": self.mchid,
                "description": description[:127],
                "out_trade_no": out_trade_no,
                "notify_url": notify_url or self.notify_url,
                "amount": {"total": amount_cents, "currency": "CNY"},
                "payer": {"openid": openid},
            },
        )
        prepay_id = result.get("prepay_id")
        if not isinstance(prepay_id, str) or not prepay_id:
            raise ApiError(502, "WECHAT_PAY_FAILED", "微信支付未返回预支付标识")
        return prepay_id

    def jsapi_params(self, *, appid: str, prepay_id: str) -> dict:
        timestamp = str(int(time.time()))
        nonce = secrets.token_hex(16)
        package = f"prepay_id={prepay_id}"
        message = f"{appid}\n{timestamp}\n{nonce}\n{package}\n"
        return {
            "appId": appid,
            "timeStamp": timestamp,
            "nonceStr": nonce,
            "package": package,
            "signType": "RSA",
            "paySign": self._sign(message),
        }

    def parse_notify(self, headers: Mapping[str, str], body: bytes) -> dict:
        timestamp = _header(headers, "wechatpay-timestamp")
        nonce = _header(headers, "wechatpay-nonce")
        signature = _header(headers, "wechatpay-signature")
        serial = _header(headers, "wechatpay-serial")
        if not timestamp or not nonce or not signature or not serial:
            raise ApiError(400, "WECHAT_NOTIFY_INVALID", "微信支付回调缺少签名信息")
        if self.public_key_id and serial != self.public_key_id:
            raise ApiError(400, "WECHAT_NOTIFY_INVALID", "微信支付回调公钥标识不匹配")
        message = f"{timestamp}\n{nonce}\n{body.decode('utf-8')}\n".encode("utf-8")
        try:
            self._public_key.verify(
                base64.b64decode(signature),
                message,
                padding.PKCS1v15(),
                hashes.SHA256(),
            )
        except Exception:
            raise ApiError(400, "WECHAT_NOTIFY_INVALID", "微信支付回调验签失败") from None
        try:
            payload = json.loads(body)
        except (ValueError, UnicodeDecodeError):
            raise ApiError(400, "WECHAT_NOTIFY_INVALID", "微信支付回调内容异常") from None
        resource = payload.get("resource") if isinstance(payload, dict) else None
        if not isinstance(resource, dict) or resource.get("algorithm") != "AEAD_AES_256_GCM":
            raise ApiError(400, "WECHAT_NOTIFY_INVALID", "微信支付回调加密数据异常")
        try:
            plaintext = AESGCM(self._api_v3_key.encode("utf-8")).decrypt(
                str(resource.get("nonce") or "").encode("utf-8"),
                base64.b64decode(resource.get("ciphertext") or ""),
                str(resource.get("associated_data") or "").encode("utf-8"),
            )
            decrypted = json.loads(plaintext)
        except Exception:
            raise ApiError(400, "WECHAT_NOTIFY_INVALID", "微信支付回调解密失败") from None
        if not isinstance(decrypted, dict):
            raise ApiError(400, "WECHAT_NOTIFY_INVALID", "微信支付回调内容异常")
        return {"event_type": str(payload.get("event_type") or ""), "resource": decrypted}

    def create_refund(
        self,
        *,
        out_trade_no: str,
        out_refund_no: str,
        reason: str,
        total_cents: int,
        refund_cents: int,
        notify_url: str | None = None,
    ) -> dict:
        payload = {
            "out_trade_no": out_trade_no,
            "out_refund_no": out_refund_no,
            "reason": reason[:80],
            "amount": {
                "refund": refund_cents,
                "total": total_cents,
                "currency": "CNY",
            },
        }
        resolved_notify = notify_url or self.refund_notify_url
        if resolved_notify:
            payload["notify_url"] = resolved_notify
        return self._request("POST", "/v3/refund/domestic/refunds", payload)


def build_wechat_pay_client(settings: Settings) -> WechatPayClient:
    if settings.payment_provider != "wechat":
        raise ApiError(409, "WECHAT_PAY_DISABLED", "当前未启用微信支付")
    api_key = (
        settings.wechat_pay_api_v3_key.get_secret_value()
        if settings.wechat_pay_api_v3_key
        else ""
    )
    required = (
        settings.wechat_pay_mchid,
        api_key,
        settings.wechat_pay_cert_serial_no,
        settings.wechat_pay_private_key_path,
        settings.wechat_pay_public_key_id,
        settings.wechat_pay_public_key_path,
        settings.wechat_pay_notify_url,
        settings.wechat_pay_refund_notify_url,
    )
    if not all(required):
        raise ApiError(503, "WECHAT_PAY_NOT_CONFIGURED", "微信支付参数未配置完整")
    if len(api_key.encode("utf-8")) != 32:
        raise ApiError(503, "WECHAT_PAY_NOT_CONFIGURED", "微信支付 APIv3 密钥必须为 32 位")
    return WechatPayClient(
        mchid=settings.wechat_pay_mchid,
        api_v3_key=api_key,
        cert_serial_no=settings.wechat_pay_cert_serial_no,
        private_key_path=settings.wechat_pay_private_key_path,
        public_key_id=settings.wechat_pay_public_key_id,
        public_key_path=settings.wechat_pay_public_key_path,
        notify_url=settings.wechat_pay_notify_url,
        refund_notify_url=settings.wechat_pay_refund_notify_url,
        api_base=settings.wechat_pay_api_base,
    )


@lru_cache(maxsize=1)
def get_wechat_pay_client() -> WechatPayClient:
    return build_wechat_pay_client(get_settings())
