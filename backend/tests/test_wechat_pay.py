import base64
import json
from types import SimpleNamespace

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.errors import ApiError
from app.modules.payments.wechat_pay import WechatPayClient


def _keys(tmp_path):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    private_path = tmp_path / "apiclient_key.pem"
    public_path = tmp_path / "wechatpay_public_key.pem"
    private_path.write_bytes(private_key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ))
    public_path.write_bytes(private_key.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    ))
    return private_key, private_path, public_path


def _client(private_path, public_path, api_key="0123456789abcdef0123456789abcdef"):
    return WechatPayClient(
        mchid="1900000001",
        api_v3_key=api_key,
        cert_serial_no="MERCHANT-SERIAL",
        private_key_path=str(private_path),
        public_key_id="PUB_KEY_ID_TEST",
        public_key_path=str(public_path),
        notify_url="https://example.com/api/v1/payments/wechat/notify",
        refund_notify_url="https://example.com/api/v1/payments/wechat/refund-notify",
    )


def test_wechat_jsapi_params_are_signed(tmp_path):
    _, private_path, public_path = _keys(tmp_path)
    client = _client(private_path, public_path)
    params = client.jsapi_params(appid="wx-test-app", prepay_id="wx-prepay-id")
    message = (
        f'{params["appId"]}\n{params["timeStamp"]}\n{params["nonceStr"]}\n'
        f'{params["package"]}\n'
    ).encode()
    public_key = serialization.load_pem_public_key(public_path.read_bytes())
    public_key.verify(
        base64.b64decode(params["paySign"]),
        message,
        padding.PKCS1v15(),
        hashes.SHA256(),
    )
    assert params["signType"] == "RSA"
    assert params["package"] == "prepay_id=wx-prepay-id"


def test_wechat_notify_verification_and_decryption(tmp_path):
    api_key = "0123456789abcdef0123456789abcdef"
    private_key, private_path, public_path = _keys(tmp_path)
    client = _client(private_path, public_path, api_key=api_key)
    resource = {
        "mchid": "1900000001",
        "appid": "wx-test-app",
        "out_trade_no": "PY202612040001",
        "transaction_id": "420000000001",
        "trade_state": "SUCCESS",
        "amount": {"total": 100},
    }
    nonce = "abcdefghijkl"
    associated_data = "transaction"
    ciphertext = AESGCM(api_key.encode()).encrypt(
        nonce.encode(), json.dumps(resource).encode(), associated_data.encode()
    )
    body = json.dumps({
        "id": "evt_test",
        "event_type": "TRANSACTION.SUCCESS",
        "resource_type": "encrypt-resource",
        "resource": {
            "algorithm": "AEAD_AES_256_GCM",
            "ciphertext": base64.b64encode(ciphertext).decode(),
            "associated_data": associated_data,
            "nonce": nonce,
            "original_type": "transaction",
        },
    }).encode()
    timestamp, header_nonce = "1700000000", "header-nonce"
    message = f"{timestamp}\n{header_nonce}\n{body.decode()}\n".encode()
    signature = base64.b64encode(
        private_key.sign(message, padding.PKCS1v15(), hashes.SHA256())
    ).decode()
    headers = {
        "wechatpay-timestamp": timestamp,
        "wechatpay-nonce": header_nonce,
        "wechatpay-signature": signature,
        "wechatpay-serial": "PUB_KEY_ID_TEST",
    }
    parsed = client.parse_notify(headers, body)
    assert parsed["event_type"] == "TRANSACTION.SUCCESS"
    assert parsed["resource"]["out_trade_no"] == "PY202612040001"
    assert parsed["resource"]["amount"]["total"] == 100

    headers["wechatpay-signature"] = base64.b64encode(b"invalid").decode()
    try:
        client.parse_notify(headers, body)
    except ApiError as error:
        assert error.code == "WECHAT_NOTIFY_INVALID"
    else:
        raise AssertionError("invalid signature must be rejected")


def test_prepay_returns_mock_mode_without_wechat_config(client, db, member_headers):
    from app.modules.payments.models import Order, Payment

    order = Order(id="ord_prepay_mock", order_no="TK-PREPAY-MOCK", member_id="member-demo",
                  order_type="TICKET", amount_cents=100, status="PENDING")
    payment = Payment(id="pay_prepay_mock", payment_no="PY-PREPAY-MOCK", order_id=order.id,
                      method="WECHAT", amount_cents=100)
    db.add_all([order, payment])
    db.commit()

    response = client.post("/api/v1/payments/PY-PREPAY-MOCK/wechat/prepay", headers=member_headers)
    assert response.status_code == 200
    assert response.json() == {"mode": "mock"}


def test_payment_notify_confirms_once(client, db, monkeypatch):
    from app.core.config import get_settings
    from app.modules.payments import router as payments_router
    from app.modules.payments.models import Order, Payment

    order = Order(id="ord_notify", order_no="RC-NOTIFY", member_id="member-demo",
                  order_type="RECHARGE", business_id="100:10", amount_cents=100, status="PENDING")
    payment = Payment(id="pay_notify", payment_no="PY-NOTIFY", order_id=order.id,
                      method="WECHAT", amount_cents=100)
    db.add_all([order, payment])
    db.commit()

    class FakeClient:
        def parse_notify(self, headers, body):
            return {
                "event_type": "TRANSACTION.SUCCESS",
                "resource": {
                    "mchid": "1900000001",
                    "appid": "wx-test-app",
                    "out_trade_no": "PY-NOTIFY",
                    "transaction_id": "420000000009",
                    "trade_state": "SUCCESS",
                    "amount": {"total": 100},
                },
            }

    settings = SimpleNamespace(
        payment_provider="wechat",
        wechat_pay_mchid="1900000001",
        wechat_ticket_appid="wx-test-app",
        wechat_dining_appid="wx-dining-app",
    )
    client.app.dependency_overrides[payments_router.get_optional_wechat_pay_client] = lambda: FakeClient()
    client.app.dependency_overrides[get_settings] = lambda: settings
    try:
        first = client.post("/api/v1/payments/wechat/notify", content=b"{}")
        second = client.post("/api/v1/payments/wechat/notify", content=b"{}")
        assert first.status_code == 200 and first.json()["code"] == "SUCCESS"
        assert second.status_code == 200 and second.json()["code"] == "SUCCESS"
        db.expire_all()
        stored = db.get(Payment, "pay_notify")
        assert stored.status == "SUCCESS"
        assert stored.channel_transaction_id == "420000000009"
        assert db.get(Order, "ord_notify").status == "PAID"
    finally:
        client.app.dependency_overrides.pop(payments_router.get_optional_wechat_pay_client, None)
        client.app.dependency_overrides.pop(get_settings, None)
