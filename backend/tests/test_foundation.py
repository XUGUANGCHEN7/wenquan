from fastapi.testclient import TestClient
import pytest


def test_database_queue_timeout_and_release(client, member_headers, monkeypatch):
    import anyio
    from app.core import database

    limiter = client.portal.call(anyio.CapacityLimiter, 1)
    monkeypatch.setattr(client.app.state, "mysql_slots", limiter, raising=False)
    monkeypatch.setattr(database, "move_on_after", lambda _: anyio.move_on_after(0.05))
    client.portal.call(limiter.acquire_on_behalf_of_nowait, "busy")
    try:
        response = client.get("/api/v1/wallet/balance", headers=member_headers)
        assert response.status_code == 503
        assert response.json()["code"] == "DATABASE_BUSY"
        assert client.get("/api/v1/health").status_code == 200
    finally:
        client.portal.call(limiter.release_on_behalf_of, "busy")

    assert client.get("/api/v1/wallet/balance").status_code == 401
    assert limiter.borrowed_tokens == 0
    assert client.get("/api/v1/wallet/balance", headers=member_headers).status_code == 200
    assert limiter.borrowed_tokens == 0


def test_health_and_versioned_openapi(client: TestClient):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert "X-Request-ID" in response.headers

    schema = client.get("/openapi.json").json()
    business_paths = [path for path in schema["paths"] if path != "/openapi.json"]
    assert business_paths
    assert all(path.startswith("/api/v1/") for path in business_paths)


def test_errors_have_stable_envelope_and_request_id(client: TestClient):
    response = client.get("/api/v1/auth/me", headers={"X-Request-ID": "req-test-1"})
    assert response.status_code == 401
    assert response.json() == {
        "code": "AUTH_REQUIRED",
        "message": "Authentication is required",
        "request_id": "req-test-1",
    }
    assert response.headers["X-Request-ID"] == "req-test-1"


def test_roles_and_member_ownership_are_enforced(client: TestClient, member_headers, admin_headers):
    assert client.get("/api/v1/operations/status", headers=member_headers).status_code == 403
    assert client.get("/api/v1/operations/status", headers=admin_headers).status_code == 200

    own = client.get("/api/v1/members/member-demo/profile", headers=member_headers)
    assert own.status_code == 200
    assert own.json()["member_id"] == "member-demo"

    other = client.get("/api/v1/members/member-other/profile", headers=member_headers)
    assert other.status_code == 403
    assert other.json()["code"] == "RESOURCE_FORBIDDEN"


def test_development_login_is_explicitly_unavailable_in_production(client: TestClient):
    from app.core.config import get_settings

    get_settings.cache_clear()
    settings = get_settings()
    settings.app_env = "production"
    settings.dev_auth_enabled = False

    response = client.post("/api/v1/auth/dev", json={"role": "member"})
    assert response.status_code == 403
    assert response.json()["code"] == "DEV_AUTH_DISABLED"
    static_token = client.get("/api/v1/auth/me", headers={"Authorization": "Bearer dev-admin"})
    assert static_token.status_code == 401


@pytest.mark.parametrize(
    ("environment", "configured_origin", "request_origin", "status"),
    [
        ("development", "http://localhost:5173", "http://127.0.0.1:5173", 200),
        ("development", "http://127.0.0.1:5174", "http://localhost:5174", 200),
        ("development", "http://localhost:5173", "http://localhost:5174", 400),
        ("development", "https://ops.example", "http://127.0.0.1:5173", 400),
        ("development", "http://localhost:5173", "https://unrelated.example", 400),
        ("production", "http://localhost:5173", "http://127.0.0.1:5173", 400),
        ("production", "https://ops.example", "https://ops.example", 200),
    ],
)
def test_dev_login_cors_preflight(client, monkeypatch, environment, configured_origin, request_origin, status):
    from app.core.config import get_settings
    from app.main import create_app

    settings = get_settings()
    monkeypatch.setattr(settings, "app_env", environment)
    monkeypatch.setattr(settings, "web_origin", configured_origin)
    response = TestClient(create_app()).options("/api/v1/auth/dev", headers={
        "Origin": request_origin,
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "content-type",
    })
    assert response.status_code == status, response.text
    assert response.headers.get("access-control-allow-origin") == (request_origin if status == 200 else None)
