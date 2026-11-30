from __future__ import annotations

import importlib
import os
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


def pytest_addoption(parser):
    parser.addoption("--mysql-api-url", default=None,
                     help="Dedicated MySQL database ending in _test; business rows are cleared per test")


@pytest.fixture(scope="session")
def mysql_api_url(request):
    url = request.config.getoption("--mysql-api-url")
    if not url:
        return None
    from sqlalchemy.engine import make_url

    target = make_url(url)
    if target.get_backend_name() != "mysql" or not (target.database or "").endswith("_test") or target.username == "root":
        raise pytest.UsageError("MySQL API tests require a non-root account and a dedicated database ending in _test")
    result = subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                            cwd=Path(__file__).resolve().parents[1],
                            env={**os.environ, "DATABASE_URL": url}, capture_output=True, text=True)
    if result.returncode:
        pytest.fail(result.stderr)
    return url


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, mysql_api_url):
    monkeypatch.setenv("DATABASE_URL", mysql_api_url or f"sqlite+pysqlite:///{tmp_path / 'test.sqlite3'}")
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path / "media"))
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("DEV_AUTH_ENABLED", "true")
    monkeypatch.setenv("WEB_ORIGIN", "http://localhost:5173")

    for module_name in list(sys.modules):
        if module_name == "app" or module_name.startswith("app."):
            del sys.modules[module_name]

    main = importlib.import_module("app.main")
    if mysql_api_url:
        from app.models import Base
        from app.core.database import engine

        # Keep the migrated schema; clear only the explicitly selected test DB.
        with engine.begin() as connection:
            for table in reversed(Base.metadata.sorted_tables):
                for foreign_key in table.foreign_keys:
                    if foreign_key.column.table is table and foreign_key.parent.nullable:
                        connection.execute(table.update().values({foreign_key.parent.name: None}))
                connection.execute(table.delete())
    app = main.create_app()
    with TestClient(app) as test_client:
        yield test_client
    if mysql_api_url:
        engine.dispose()


@pytest.fixture()
def db(client: TestClient):
    from app.core.database import SessionLocal

    with SessionLocal() as session:
        yield session


@pytest.fixture()
def member_headers() -> dict[str, str]:
    return {"Authorization": "Bearer dev-member"}


@pytest.fixture()
def admin_headers() -> dict[str, str]:
    return {"Authorization": "Bearer dev-admin"}


@pytest.fixture()
def frontdesk_headers() -> dict[str, str]:
    return {"Authorization": "Bearer dev-frontdesk"}


@pytest.fixture()
def merchant_headers() -> dict[str, str]:
    return {"Authorization": "Bearer dev-merchant"}


@pytest.fixture()
def finance_headers() -> dict[str, str]:
    return {"Authorization": "Bearer dev-finance"}


@pytest.fixture()
def device_headers() -> dict[str, str]:
    return {"Authorization": "Bearer dev-device-service-change-me"}
