from functools import lru_cache
from pathlib import Path
import re

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_MEDIA_DIR = str(Path(__file__).resolve().parents[2] / "media")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"), env_file_encoding="utf-8", extra="ignore"
    )

    app_env: str = "development"
    database_url: str = "sqlite+pysqlite:///./wenquan.sqlite3"
    mysql_pool_size: int = Field(default=15, ge=1, le=100)
    mysql_max_overflow: int = Field(default=0, ge=0, le=100)
    web_origin: str = "http://localhost:5173"
    media_dir: str = DEFAULT_MEDIA_DIR
    dev_auth_enabled: bool = True
    dev_member_token: str = "dev-member"
    dev_frontdesk_token: str = "dev-frontdesk"
    dev_merchant_token: str = "dev-merchant"
    dev_finance_token: str = "dev-finance"
    dev_admin_token: str = "dev-admin"
    device_service_token: str = "dev-device-service-change-me"
    payment_provider: str = "mock"
    wechat_pay_mchid: str = ""
    wechat_pay_api_v3_key: SecretStr | None = None
    wechat_pay_cert_serial_no: str = ""
    wechat_pay_private_key_path: str = ""
    wechat_pay_public_key_id: str = ""
    wechat_pay_public_key_path: str = ""
    wechat_pay_notify_url: str = ""
    wechat_pay_refund_notify_url: str = ""
    wechat_pay_api_base: str = "https://api.mch.weixin.qq.com"
    wechat_ticket_appid: str = ""
    wechat_ticket_appsecret: SecretStr | None = None
    wechat_dining_appid: str = ""
    wechat_dining_appsecret: SecretStr | None = None
    member_session_seconds: int = Field(default=604800, ge=300, le=2592000)

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"

    @property
    def web_origins(self) -> list[str]:
        origins = [self.web_origin]
        if self.app_env.lower() == "development":
            loopback = re.fullmatch(r"(https?://)(localhost|127\.0\.0\.1)(:\d+)?", self.web_origin)
            if loopback:
                scheme, host, port = loopback.groups()
                alias = "127.0.0.1" if host == "localhost" else "localhost"
                origins.append(f"{scheme}{alias}{port or ''}")
        return origins


@lru_cache
def get_settings() -> Settings:
    return Settings()
