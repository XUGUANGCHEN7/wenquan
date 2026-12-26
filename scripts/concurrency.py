"""Concurrent HTTP checks against a fresh, disposable MySQL 8.4 container."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import os
from pathlib import Path
import tempfile
from threading import Barrier
from time import perf_counter
from uuid import uuid4

import httpx
from sqlalchemy import text

from smoke_services import api_server, database, login


def exercise(api, workers, rounds):
    # Import the backend only after api_server has selected the disposable database.
    from app.core.database import SessionLocal
    from app.modules.catalog.business_hours import now_beijing
    from app.modules.common import utcnow
    from app.modules.identity.models import Member
    from app.modules.identity.sessions import issue_session
    from app.modules.tickets.service import TicketService
    from app.modules.wallet.models import MemberAccount
    from app.modules.wallet.service import WalletService

    desk, admin = login(api, "frontdesk"), login(api, "admin")
    phone = "13800138000"
    guests = {}
    with SessionLocal.begin() as session:
        member = session.get(Member, "member-demo")
        member.phone, member.phone_verified_at = phone, utcnow()
        token, _ = issue_session(session, appid="dev-app", openid="dev-ticket-openid",
                                 member_id=member.id, purpose="MEMBER", seconds=1800)
        for i in range(workers):
            guest = Member(id=f"guest-{i}", phone=f"1390000{i:04d}", phone_verified_at=utcnow())
            session.add(guest)
            session.flush()
            session.add(MemberAccount(member_id=guest.id))
            key, _ = issue_session(session, appid="dev-app", openid=guest.id,
                                   member_id=guest.id, purpose="MEMBER", seconds=1800)
            guests[guest.id] = {"Authorization": "Bearer " + key}
        session.execute(text("UPDATE rooms SET active = (number = '02')"))
        print("MySQL", *session.execute(text("SELECT VERSION(), @@transaction_isolation")).one())
    auth = {"Authorization": "Bearer " + token}
    api.get("/auth/me", headers=auth).raise_for_status()
    failures = []
    total = 0

    def scalar(sql, **values):
        with SessionLocal() as session:
            return session.execute(text(sql), values).scalar_one()

    def funds():
        return scalar("SELECT principal_cents + gift_cents FROM member_accounts WHERE member_id='member-demo'")

    def post(path, data=None):
        return api.post(path, headers=auth, json=data).raise_for_status().json()

    def burst(label, jobs, *, expected_body=None):
        nonlocal total
        barrier = Barrier(len(jobs), timeout=15)

        def submit(job):
            path, headers, data = job
            barrier.wait()
            return client.post(path, headers=headers, json=data)

        start = perf_counter()
        # Each burst starts with fresh connections, independent of setup and idle time.
        with (httpx.Client(base_url=api.base_url, trust_env=False, timeout=40) as client,
              ThreadPoolExecutor(len(jobs)) as pool):
            responses = list(pool.map(submit, jobs))
        total += len(jobs)
        outcomes = Counter(str(r.status_code) if r.is_success or r.status_code >= 500
                           else f"{r.status_code}/{r.json().get('code')}" for r in responses)
        print(f"  {label}  {dict(outcomes)}  {perf_counter() - start:.2f}s", flush=True)
        if expected_body:
            for response in responses:
                if response.is_success:
                    body = response.json()
                    assert all(body.get(k) == v for k, v in expected_body.items()), expected_body
        return outcomes

    def confirm(payment):
        return f"/payments/{payment['payment_no']}/mock-confirm"

    def ticket(method=None, *, headers=auth):
        with SessionLocal() as session:
            holiday = TicketService.is_holiday(session, now_beijing().date())
        data = {"day_type": "HOLIDAY" if holiday else "WEEKDAY",
                "contact_phone": phone, "adult_count": 1, "child_count": 0}
        order = api.post("/tickets/orders", headers=headers, json=data).raise_for_status().json()
        if method:
            payment = api.post(f"/orders/{order['order_no']}/payments", headers=headers,
                               json={"method": method}).raise_for_status().json()
            if method == "wechat":
                api.post(confirm(payment), headers=headers).raise_for_status()
        return order

    def admit(order, zone="FEMALE"):
        number = scalar("SELECT ticket_no FROM tickets WHERE batch_id=:b", b=order["batch_id"])
        return "/operations/tickets/admit-batch", desk, {
            "order_no": order["order_no"], "ticket_nos": [number],
            "locker_zones": {number: zone}, "request_id": uuid4().hex,
        }

    def refund(order):
        return f"/orders/{order['order_no']}/refund-application", auth, {"reason": "并发退款测试"}

    def verify_ticket(order, expected):
        with SessionLocal() as session:
            row = session.execute(text("""
                SELECT t.status, count(a.id), count(u.id) FROM tickets t
                LEFT JOIN admissions a ON a.ticket_id=t.id
                LEFT JOIN manual_locker_uses u ON u.ticket_id=t.id AND u.status='ACTIVE'
                WHERE t.batch_id=:b GROUP BY t.id, t.status
            """), {"b": order["batch_id"]}).one()
        assert tuple(row) == (expected, int(expected == "USED"), int(expected == "USED")), row

    def room():
        day = (now_beijing().date() + timedelta(days=index)).isoformat()
        assert scalar("SELECT count(*) FROM rooms WHERE active AND in_inventory") == 1
        data = {"visit_date": day, "slot_indices": [0], "contact_phone": phone,
                "expected_arrival_at": day + "T10:00:00"}
        result = burst("不同会员抢最后一间私汤", [("/rooms/bookings", h, data) for h in guests.values()])
        held = scalar("SELECT count(*) FROM private_bookings WHERE visit_date=:d AND status='HELD'", d=day)
        assert held == 1, f"实际占位 {held} 笔"
        assert result == {"201": 1, "409/NO_ROOM_AVAILABLE": workers - 1}

    def private_refund():
        day = (now_beijing().date() + timedelta(days=index)).isoformat()
        number = scalar("""SELECT o.order_no FROM private_bookings b JOIN orders o ON o.id=b.order_id
                           WHERE b.visit_date=:d AND b.status='HELD'""", d=day)
        owner = guests[scalar("SELECT member_id FROM orders WHERE order_no=:n", n=number)]
        payment = api.post(f"/orders/{number}/payments", headers=owner, json={"method": "wechat"})
        api.post(confirm(payment.raise_for_status().json()), headers=owner).raise_for_status()
        apply = (f"/orders/{number}/refund-application", owner, {"reason": "并发测试"})
        result = burst("私汤重复提交退款", [apply] * workers,
                       expected_body={"status": "PENDING", "refund_no": None})
        assert result == {"200": workers}
        assert scalar("SELECT status FROM orders WHERE order_no=:n", n=number) == "PAID"
        assert scalar("SELECT count(*) FROM refunds WHERE refund_no=:r", r="RO-" + number) == 0
        path = f"/operations/refund-applications/{number}/review"
        result = burst("私汤重复批准退款", [(path, admin, {"approve": True})] * workers,
                       expected_body={"status": "APPROVED", "refund_status": "SUCCESS"})
        assert result == {"200": workers}
        assert scalar("SELECT status FROM orders WHERE order_no=:n", n=number) == "REFUNDED"
        assert scalar("SELECT count(*) FROM refunds WHERE refund_no=:r AND status='SUCCESS'",
                      r="RO-" + number) == 1
        assert scalar("SELECT status FROM private_bookings WHERE visit_date=:d", d=day) == "CANCELLED"

    def private_verify():
        day = (now_beijing().date() + timedelta(days=index)).isoformat()
        start = day + "T12:30:00"
        order = post("/rooms/bookings", {"visit_date": day, "slot_indices": [1],
                     "contact_phone": phone, "expected_arrival_at": start})
        number = order["order_no"]
        post(confirm(post(f"/orders/{number}/payments", {"method": "wechat"})))
        request = {"code": number, "actual_start": start, "request_id": uuid4().hex}
        result = burst("同一私汤核验请求重试", [("/operations/rooms/verify-code", desk, request)] * workers)
        assert scalar("SELECT count(*) FROM room_uses WHERE booking_id=:b AND status='ACTIVE'",
                      b=order["booking_id"]) == 1
        assert scalar("""SELECT count(*) FROM audit_events WHERE action='PRIVATE_BOOKING_VERIFIED'
                         AND request_id=:r""", r=request["request_id"]) == 1
        assert result == {"200": workers}

    def recharge():
        before = funds()
        order = post("/wallet/recharges", {"activity_id": "recharge-500"})
        result = burst("重复充值回调", [(confirm(order), auth, None)] * workers)
        assert funds() == before + 58000
        assert scalar("""SELECT count(*) FROM wallet_ledger_entries WHERE reference=:n
                         AND entry_type='RECHARGE' AND principal_delta=50000 AND gift_delta=8000""",
                      n=order["order_no"]) == 1
        assert result == {"200": workers}

    def pay():
        before = funds()
        order = ticket()
        path = f"/orders/{order['order_no']}/payments"
        result = burst("同单余额支付", [(path, auth, {"method": "balance"})] * workers)
        assert funds() == before - order["amount_cents"]
        assert scalar("SELECT count(*) FROM wallet_ledger_entries WHERE reference=:n AND entry_type='CONSUME'",
                      n=order["order_no"]) == 1
        verify_ticket(order, "UNUSED")
        assert result == {"201": 1, "409/ORDER_NOT_PAYABLE": workers - 1}

    def check_in():
        order = ticket("wechat")
        result = burst("同票不同请求核销", [admit(order) for _ in range(workers)])
        verify_ticket(order, "USED")
        assert result == {"200": 1, "409/TICKET_NOT_ADMITTABLE": workers - 1}

    def limited_balance():
        headers = guests["guest-0"]
        orders = [ticket(headers=headers) for _ in range(workers)]
        price = orders[0]["amount_cents"]
        assert all(o["amount_cents"] == price for o in orders)
        with SessionLocal.begin() as session:
            WalletService.credit(session, "guest-0", 3 * price, 0, f"test-credit-{index}")
        jobs = [(f"/orders/{o['order_no']}/payments", headers, {"method": "balance"}) for o in orders]
        result = burst("多单争用仅够三张票的余额", jobs)
        assert result == {"201": 3, "409/INSUFFICIENT_BALANCE": workers - 3}
        assert scalar("SELECT principal_cents+gift_cents FROM member_accounts WHERE member_id='guest-0'") == 0
        assert scalar("""SELECT count(*) FROM wallet_ledger_entries
                         WHERE member_id='guest-0' AND entry_type='CONSUME'""") == 3 * index
        assert scalar("""SELECT count(*) FROM tickets t JOIN orders o ON t.batch_id=o.business_id
                         WHERE o.member_id='guest-0' AND o.status='PAID'""") == 3 * index

    def lockers():
        api.put("/operations/lockers/total", headers=admin,
                json={"zone": "MALE", "total": 3 * index}).raise_for_status()
        orders = [ticket("wechat") for _ in range(workers)]
        result = burst("不同票抢三个柜位", [admit(order, "MALE") for order in orders])
        assert result == {"200": 3, "409/LOCKER_ZONE_FULL": workers - 3}
        assert scalar("""SELECT count(DISTINCT u.locker_id) FROM manual_locker_uses u
                         JOIN lockers l ON l.id=u.locker_id WHERE l.zone='MALE' AND u.status='ACTIVE'""") == index * 3
        states = [scalar("SELECT status FROM tickets WHERE batch_id=:b", b=o["batch_id"]) for o in orders]
        assert Counter(states) == {"USED": 3, "UNUSED": workers - 3}
        for order, state in zip(orders, states):
            verify_ticket(order, state)
        unused = [o for o, state in zip(orders, states) if state == "UNUSED"]
        result = burst("不同订单同时退款", [refund(o) for o in unused],
                       expected_body={"status": "APPROVED", "refund_status": "SUCCESS"})
        assert result == {"200": len(unused)}
        for order in unused:
            verify_ticket(order, "VOID")

    def refunds(race=False):
        before = funds()
        order = ticket("balance")
        if race:
            result = burst("退款与核销互斥", [refund(order), admit(order)])
        else:
            result = burst("同单重复退款", [refund(order)] * workers,
                           expected_body={"status": "APPROVED", "refund_status": "SUCCESS"})
        refunded = scalar("SELECT status FROM orders WHERE order_no=:n", n=order["order_no"]) == "REFUNDED"
        verify_ticket(order, "VOID" if refunded else "USED")
        assert funds() == before - (0 if refunded else order["amount_cents"])
        assert scalar("SELECT count(*) FROM refunds WHERE refund_no=:r AND status='SUCCESS'",
                      r="RO-" + order["order_no"]) == int(refunded)
        assert scalar("SELECT count(*) FROM wallet_ledger_entries WHERE reference=:r AND entry_type='REVERSAL'",
                      r="RF-W-" + order["order_no"]) == int(refunded)
        if race:
            conflict = "ORDER_NOT_ADMITTABLE" if refunded else "TICKET_NOT_REFUNDABLE"
            assert result == {"200": 1, "409/" + conflict: 1}
        else:
            assert refunded and result == {"200": workers}

    def dining():
        stock = "SELECT stock FROM menu_items WHERE id='menu-noodles'"
        before = scalar(stock)
        order = post("/dining/orders", {"dining_scene": "PRIVATE_ROOM", "room_code": "ROOM-02",
                     "utensils": 2, "remark": "少辣", "items": [{"menu_item_id": "menu-noodles", "quantity": 1}]})
        payment = post(f"/orders/{order['order_no']}/payments", {"method": "wechat"})
        result = burst("点餐重复支付回调", [(confirm(payment), auth, None)] * workers)
        assert scalar(stock) == before - 1
        assert scalar("""SELECT count(*) FROM device_tasks WHERE task_type='PRINT_FOOD_TICKET'
                         AND payload->>'$.order_no'=:n""", n=order["order_no"]) == 1
        assert result == {"200": workers}

    def refund_vs_admit():
        refunds(True)

    cases = (room, private_refund, private_verify, recharge, pay, limited_balance,
             check_in, lockers, refunds, refund_vs_admit, dining)
    for index in range(1, rounds + 1):
        print(f"第 {index}/{rounds} 轮")
        for case in cases:
            try:
                case()
            except Exception as exc:
                import traceback
                traceback.print_exc()
                failures.append((index, case.__name__, type(exc).__name__))
    print(f"并发请求 {total} 次，场景 {len(cases) * rounds} 组，失败 {len(failures)} 组", failures)
    return int(bool(failures))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, choices=range(4, 33), default=10)
    parser.add_argument("--rounds", type=int, choices=range(1, 7), default=3)
    args = parser.parse_args()
    if not __debug__:
        raise RuntimeError("请启用 Python 断言")
    with tempfile.TemporaryDirectory(prefix="wenquan-concurrency-") as directory:
        os.environ.update(APP_ENV="test", PAYMENT_PROVIDER="mock", DEV_AUTH_ENABLED="true",
                          MEDIA_DIR=str(Path(directory) / "media"), WENQUAN_TEST_MYSQL_URL="",
                          NO_PROXY="127.0.0.1,localhost", PYTHONUTF8="1")
        with database(Path(directory), True) as url, api_server(url, "http://127.0.0.1:5173") as api:
            return exercise(api, args.workers, args.rounds)


if __name__ == "__main__":
    raise SystemExit(main())
