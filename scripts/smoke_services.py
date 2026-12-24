"""Temporary application and database for the cross-service smoke check."""
from contextlib import contextmanager
from pathlib import Path
import os
import secrets
import socket
import subprocess
import sys
import threading
import time

import httpx
import uvicorn
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "device_service"))


@contextmanager
def database(directory, mysql):
    if not mysql:
        yield f"sqlite+pysqlite:///{(directory / 'smoke.sqlite3').as_posix()}"
        return

    # Only a disposable container started here can receive writes. No caller-supplied DSN.
    password = secrets.token_hex(18)
    name = "wenquan-smoke-" + secrets.token_hex(6)
    cid = subprocess.check_output([
        "docker", "run", "--rm", "-d", "--name", name, "--tmpfs", "/var/lib/mysql",
        "-p", "127.0.0.1::3306", "-e", "MYSQL_RANDOM_ROOT_PASSWORD=yes",
        "-e", "MYSQL_DATABASE=wenquan_smoke_test", "-e", "MYSQL_USER=smoke",
        "-e", "MYSQL_PASSWORD", "mysql:8.4",
    ], env={**os.environ, "MYSQL_PASSWORD": password}, text=True).strip()
    try:
        address = subprocess.check_output(["docker", "port", cid, "3306/tcp"], text=True).strip()
        if not address.startswith("127.0.0.1:") or not address.split(":")[1].isdigit():
            raise RuntimeError("临时 MySQL 端口异常")
        url = f"mysql+pymysql://smoke:{password}@{address}/wenquan_smoke_test?charset=utf8mb4"
        engine = create_engine(url, connect_args={"connect_timeout": 2, "read_timeout": 3})
        try:
            deadline = time.monotonic() + 90
            while True:
                try:
                    with engine.connect() as conn:
                        host, db = conn.execute(text("SELECT @@hostname, DATABASE()")).one()
                    if host != cid[:12] or db != "wenquan_smoke_test":
                        raise RuntimeError("未连接到本次创建的测试库")
                    break
                except OperationalError:
                    if time.monotonic() >= deadline:
                        raise RuntimeError("临时 MySQL 启动超时") from None
                    time.sleep(1)
        finally:
            engine.dispose()
        yield url
    finally:
        subprocess.run(["docker", "stop", "-t", "8", cid], check=True, stdout=subprocess.DEVNULL)


@contextmanager
def api_server(url, web_origin):
    os.environ.update(DATABASE_URL=url, WEB_ORIGIN=web_origin)
    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"],
                   cwd=ROOT / "backend", check=True, timeout=90)
    from app.main import app
    from app.core.database import engine
    from app.core.config import get_settings

    if get_settings().payment_provider != "mock" or get_settings().database_url != url:
        raise RuntimeError("冒烟环境配置未生效")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        base = f"http://127.0.0.1:{sock.getsockname()[1]}/api/v1"
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 30
            while not server.started:
                if not thread.is_alive() or time.monotonic() >= deadline:
                    raise RuntimeError("临时后端未能启动")
                time.sleep(0.1)
            with httpx.Client(base_url=base, trust_env=False, timeout=10) as api:
                yield api
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            engine.dispose()


def login(api, role):
    data = api.post("/auth/dev", json={"role": role}).raise_for_status().json()
    headers = {"Authorization": "Bearer " + data["access_token"]}
    assert api.get("/auth/me", headers=headers).raise_for_status().json()["role"] == role
    return headers


def verify_print(api, directory, order):
    from wenquan_device_service.client import HttpBackend
    from wenquan_device_service.printer import PrinterAdapter, PRINT_TASK_TYPE
    from wenquan_device_service.worker import TaskWorker
    from app.core.database import SessionLocal
    from app.modules.devices.models import DeviceTask
    from sqlalchemy import select

    identity = {"worker_id": "smoke", "reader_id": "preview"}
    backend = HttpBackend(str(api.base_url), os.environ["DEVICE_SERVICE_TOKEN"],
                          task_types=[PRINT_TASK_TYPE], **identity)
    try:
        worker = TaskWorker(backend, PrinterAdapter(preview_dir=directory), **identity)
        assert worker.process_once(), "没有生成小票任务"
        assert backend.poll() is None, "重复支付回调生成了多张小票"
    finally:
        backend.client.close()
    with SessionLocal() as db:
        task = db.scalars(select(DeviceTask).where(DeviceTask.task_type == PRINT_TASK_TYPE)).one()
        assert task.status == "SUCCEEDED" and task.payload["order_no"] == order["order_no"]
    ticket = next(directory.glob("*.txt")).read_text(encoding="utf-8")
    for value in (order["pickup_no"], order["remark"], "02 号私汤房",
                  order["items"][0]["name_snapshot"], f"￥{order['amount_cents'] / 100:.2f}"):
        assert value in ticket, f"小票内容缺失 {value}"
    assert next(directory.glob("*.bin")).stat().st_size > 0


def merchant_flow(directory, mysql, step):
    from contextlib import ExitStack

    with ExitStack() as stack:
        with step(("MySQL 8.4" if mysql else "SQLite") + " 建库、迁移及后端 HTTP 启动"):
            url = stack.enter_context(database(directory, mysql))
            with socket.socket() as web:
                web.bind(("127.0.0.1", 0))
                origin = f"http://127.0.0.1:{web.getsockname()[1]}"
                api = stack.enter_context(api_server(url, origin))
            health = api.get("/health").raise_for_status().json()
            assert health["status"] == "ok" and health["environment"] == "test"

        with step("五种角色登录、权限隔离与票价同步"):
            roles = {role: login(api, role) for role in ("admin", "member", "merchant", "frontdesk", "finance")}
            assert api.get("/members/me").status_code == 401
            assert api.get("/admin/config", headers=roles["member"]).status_code == 403
            api.post("/admin/config/ticket_weekday_cents", headers=roles["admin"],
                     json={"value": 3101, "description": "冒烟测试调价"}).raise_for_status()
            tickets = api.get("/catalog/ticket-products").raise_for_status().json()
            assert next(t for t in tickets if t["day_type"] == "WEEKDAY")["adult_cents"] == 3101

        with step("私汤点餐、模拟支付及重复回调"):
            member = roles["member"]
            note = "少辣，不放香菜"
            order = api.post("/dining/orders", headers=member, json={
                "dining_scene": "PRIVATE_ROOM", "room_code": "ROOM-02", "utensils": 2, "remark": note,
                "items": [{"menu_item_id": "menu-noodles", "quantity": 1}],
            }).raise_for_status().json()
            number = order["order_no"]
            assert order["remark"] == note
            assert not api.get("/operations/dining/orders", headers=roles["merchant"]).raise_for_status().json()
            payment = api.post(f"/orders/{number}/payments", headers=member,
                               json={"method": "wechat"}).raise_for_status().json()
            for _ in range(2):
                api.post(f"/payments/{payment['payment_no']}/mock-confirm", headers=member).raise_for_status()

        with step("打印服务领单、生成小票预览并回报成功"):
            verify_print(api, directory / "receipts", order)

        with step("浏览器登录商家 Web、核对备注、接单、制作和送达"):
            subprocess.run(["node", "scripts/smoke.mjs", str(directory / "web"), origin,
                            number, order["pickup_no"], note], cwd=ROOT / "frontend_web",
                           env={**os.environ, "VITE_API_BASE_URL": str(api.base_url)}, check=True, timeout=120)

        with step("顾客订单状态和点餐收入核对"):
            detail = api.get(f"/dining/orders/{number}", headers=member).raise_for_status().json()
            assert detail["fulfillment_status"] == "DELIVERED" and detail["remark"] == note
            from datetime import datetime, timedelta
            day = (datetime.fromisoformat(detail["paid_at"]) + timedelta(hours=8)).date()
            report = api.get("/operations/reports/summary", params={"anchor": day},
                             headers=roles["finance"]).raise_for_status().json()
            assert report["dining_revenue_cents"] == order["amount_cents"]
