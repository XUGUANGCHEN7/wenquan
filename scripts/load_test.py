"""Stepped HTTP load on a disposable MySQL container and a loopback Uvicorn server."""
import argparse
import asyncio
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import AsyncExitStack
from datetime import timedelta
import json
import math
from multiprocessing import get_context
import os
from pathlib import Path
import tempfile
from time import perf_counter

import httpx
from sqlalchemy import text

from smoke_services import ROOT, database
from load_workers import load_server

LEVELS = (50, 100, 200)
INITIAL = 100_000
REPORT = ROOT / "tmp" / "load"


def seed():
    from app.core.database import SessionLocal
    from app.modules.common import utcnow
    from app.modules.identity.models import Member
    from app.modules.identity.sessions import issue_session
    from app.modules.wallet.models import MemberAccount

    users = []
    with SessionLocal.begin() as session:
        for i in range(max(LEVELS)):
            mid = f"load-{i}"
            phone = f"1380000{i:04d}"
            session.add(Member(id=mid, phone=phone, phone_verified_at=utcnow()))
            session.flush()
            session.add(MemberAccount(member_id=mid, principal_cents=INITIAL))
            token, _ = issue_session(session, appid="load-test", openid=mid, member_id=mid,
                                     purpose="MEMBER", seconds=3600)
            users.append((token, phone))
        # Constrain only the private room contention scenario.
        session.execute(text("UPDATE rooms SET active=(number='02')"))
        assert session.scalar(text("SELECT COUNT(*) FROM rooms WHERE active AND in_inventory")) == 1
    return users


def metrics(samples):
    times = sorted(elapsed for _, _, elapsed in samples)
    result = {"count": len(times), "responses": dict(Counter(code for _, code, _ in samples))}
    for p in (50, 95, 99, 100):
        result[f"p{p}_ms"] = round(times[math.ceil(len(times) * p / 100) - 1] * 1000)
    return result


async def exercise(bases, users, seconds, day, phase, client_mode):
    samples = []
    failures = Counter()
    n = len(users)
    room = phase == "抢房"
    completed = 0
    # Keep the original shared pool for historical comparisons. Independent pools
    # avoid one client's connection scheduling work delaying every other user.
    independent = client_mode == "independent"
    size = 1 if independent else n
    limits = httpx.Limits(max_connections=size, max_keepalive_connections=size, keepalive_expiry=2)
    async with AsyncExitStack() as stack:
        context = httpx.create_ssl_context(trust_env=False)
        clients = [
            await stack.enter_async_context(httpx.AsyncClient(
                trust_env=False, limits=limits, timeout=45, verify=context))
            for _ in range(n if independent else 1)
        ]

        async def visit(token, phone, client, base):
            nonlocal completed
            auth = {"Authorization": "Bearer " + token}

            async def call(name, path, data=None, expected=200):
                t0 = perf_counter()
                try:
                    response = await client.request("POST" if data else "GET", base + path, headers=auth, json=data)
                except httpx.HTTPError as exc:
                    code = type(exc).__name__
                    samples.append((name, code, perf_counter() - t0))
                    failures[name + "/" + code] += 1
                    return None
                elapsed = perf_counter() - t0
                code = str(response.status_code)
                try:
                    body = response.json()
                except ValueError:
                    body = None
                if response.status_code == 409 and isinstance(body, dict):
                    code += "/" + body.get("code", "")
                samples.append((name, code, elapsed))
                if room and code == "409/NO_ROOM_AVAILABLE":
                    return body
                if response.status_code != expected or body is None:
                    failures[name + "/" + code] += 1
                    return None
                return body

            if phase == "查余额":
                balance = await call("余额", "/wallet/balance")
                if balance is not None and balance["available_cents"] != INITIAL:
                    failures["余额不符"] += 1
                return
            if room:
                await call("抢房", "/rooms/bookings", {
                    "visit_date": day, "slot_indices": [0], "contact_phone": phone,
                    "expected_arrival_at": day + "T10:00:00",
                }, 201)
                return

            while True:
                products = await call("票价", "/catalog/ticket-products")
                if products is None:
                    return
                if not any(p["day_type"] == "WEEKDAY" for p in products):
                    failures["票价不完整"] += 1
                    return
                balance = await call("余额", "/wallet/balance")
                if balance is None:
                    return
                order = await call("下单", "/tickets/orders", {
                    "day_type": "WEEKDAY", "adult_count": 1, "child_count": 0, "contact_phone": phone,
                }, 201)
                if order is None:
                    return
                number = order["order_no"]
                path = f"/orders/{number}"
                payment = await call("支付", path + "/payments", {"method": "balance"}, 201)
                if payment is None:
                    return
                detail = await call("验出票", "/tickets" + path)
                if detail is None:
                    return
                orders = await call("订单列表", "/orders")
                if orders is None:
                    return
                refund = await call("退款", path + "/refund-application", {"reason": "阶梯压测"})
                if refund is None:
                    return
                after = await call("余额", "/wallet/balance")
                if after is None:
                    return
                if not (balance["available_cents"] == after["available_cents"] == INITIAL
                        and payment["status"] == "success" and detail["status"] == "PAID"
                        and len(detail["tickets"]) == 1 and detail["tickets"][0]["status"] == "UNUSED"
                        and any(o["order_no"] == number for o in orders)
                        and refund["refund_status"] == "SUCCESS"):
                    failures["业务响应不一致"] += 1
                    return
                completed += 1
                if perf_counter() >= start + seconds:
                    return

        start = perf_counter()
        await asyncio.gather(*(visit(*user, clients[i if independent else 0], bases[i % len(bases)])
                               for i, user in enumerate(users)))
        elapsed = perf_counter() - start
    return {"users": n, "phase": phase, "seconds": round(elapsed, 2),
            "rps": round(len(samples) / elapsed, 2), "cycles": completed, "errors": dict(failures),
            **metrics(samples), "endpoints": {
                name: metrics([s for s in samples if s[0] == name]) for name in sorted({s[0] for s in samples})}}


def run_clients(*args):
    return asyncio.run(exercise(*args))


def reconcile(day, cycles):
    from app.core.database import SessionLocal

    with SessionLocal() as session:
        def value(query):
            return session.scalar(text(query), {"day": day, "initial": INITIAL})

        if day:
            return value("""SELECT COUNT(*) FROM private_bookings
                            WHERE visit_date=:day AND status='HELD'""") == 1
        # Check individual orders and both ledger legs, not just a net balance.
        orders = value("SELECT COUNT(*) FROM orders WHERE member_id LIKE 'load-%' AND order_type='TICKET'")
        matched = value("""
            SELECT COUNT(*) FROM orders o
            JOIN payments p ON p.order_id=o.id AND p.status='SUCCESS' AND p.amount_cents=o.amount_cents
            JOIN refunds r ON r.payment_id=p.id AND r.status='SUCCESS' AND r.amount_cents=o.amount_cents
            JOIN tickets t ON t.batch_id=o.business_id AND t.status='VOID'
            JOIN wallet_ledger_entries d ON d.member_id=o.member_id AND d.reference=o.order_no
                AND d.entry_type='CONSUME' AND d.principal_delta=-o.amount_cents
            JOIN wallet_ledger_entries c ON c.original_entry_id=d.id AND c.member_id=o.member_id
                AND c.entry_type='REVERSAL' AND c.principal_delta=o.amount_cents
            WHERE o.member_id LIKE 'load-%' AND o.order_type='TICKET' AND o.status='REFUNDED'
        """)
        balances = value("""SELECT COUNT(*) FROM member_accounts WHERE member_id LIKE 'load-%'
                            AND principal_cents=:initial AND gift_cents=0""")
        entries = value("SELECT COUNT(*) FROM wallet_ledger_entries WHERE member_id LIKE 'load-%'")
        return orders == matched == cycles and entries == 2 * cycles and balances == max(LEVELS)


def save(results, seconds, version, workers, client_mode):
    from app.core.config import get_settings

    settings = get_settings()
    pool_size = settings.mysql_pool_size
    overflow = settings.mysql_max_overflow
    REPORT.mkdir(parents=True, exist_ok=True)
    data = {"mysql": version, "window_seconds": seconds, "workers": workers,
            "client_mode": client_mode, "pool_size": pool_size, "max_overflow": overflow, "results": results}
    (REPORT / "latest.json").write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    purchases = [r for r in results if r["phase"] == "购票"]
    lines = [
        "# 温泉系统阶梯压力测试", "",
        f"已完成 {len(results)}/{len(LEVELS) * 3} 项，"
        f"通过 {sum(r['passed'] for r in results)} 项。共发出 {sum(r['count'] for r in results)} 个请求，"
        f"完成 {sum(r['cycles'] for r in purchases)} 次购票退款流程。", "",
        "通过表示响应符合预期且数据核对无误。耗时单独统计，未设定性能达标线。", "",
        f"Uvicorn 后端 {workers} 个进程，每进程连接池 {pool_size}，额外连接上限 {overflow}。"
        f"独立压测进程、本机 HTTP、Docker MySQL {version}。每位虚拟用户使用独立会员会话。",
        "每位会员有独立的 HTTP 连接池。" if client_mode == "independent" else "所有会员共享一个 HTTP 连接池。",
        f"每档持续发起购票流程 {seconds} 秒，并等待在途流程完成。每人至少完成一次尝试，连续操作，无思考时间。"
        "每档随后单独测试一次同一时段抢最后一间私汤。使用测试余额，无真实支付。", "",
        "| 并发人数 | 场景 | 请求 | 总秒数 | 请求/秒 | P50 毫秒 | P95 毫秒 | P99 毫秒 | 最慢毫秒 | 预期拒绝 | 异常 | 数据核对 |",
        "|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for r in results:
        lines.append(f"| {r['users']} | {r['phase']} | {r['count']} | {r['seconds']} | {r['rps']} | "
                     f"{r['p50_ms']} | {r['p95_ms']} | {r['p99_ms']} | {r['p100_ms']} | "
                     f"{r['responses'].get('409/NO_ROOM_AVAILABLE', 0)} | {sum(r['errors'].values())} | "
                     f"{'通过' if r['verified'] else '未通过'} |")
    lines.extend(["", "每次购票流程包括查票价、查余额、下单、余额支付、查票、查订单、退款、再查余额。"
                  "核对订单、支付、作废票券、退款、扣款与冲回流水、账户余额和实际占房数。",
                  "P95 表示 95% 的请求在该时间内完成。包含建连及排队时间。抢房返回无房可用属于预期业务拒绝。",
                  "各阶段吞吐量按本阶段全部请求除以实际耗时计算，包括收尾。结果仅适用于本机短时负载。",
                  "", "## 购票接口 P95（毫秒）", ""])
    if purchases:
        names = sorted(set().union(*(r["endpoints"] for r in purchases)))
        lines.extend(["| 用户 | 完整流程数 | " + " | ".join(names) + " |", "|---:|---:|" + "---:|" * len(names)])
        for r in purchases:
            times = [str(r["endpoints"].get(k, {}).get("p95_ms", "—")) for k in names]
            lines.append(f"| {r['users']} | {r['cycles']} | " + " | ".join(times) + " |")
    (REPORT / "latest.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def run(urls, seconds, workers, client_mode):
    from app.core.database import SessionLocal
    from app.modules.catalog.business_hours import now_beijing

    users = seed()
    with SessionLocal() as session:
        version = session.scalar(text("SELECT VERSION()"))
    results, cycles = [], 0
    bases = [url.rstrip("/") for url in urls]
    with httpx.Client(trust_env=False, timeout=15) as api:
        for base in bases:
            api.get(base + "/wallet/balance", headers={"Authorization": "Bearer " + users[0][0]}).raise_for_status()
    today = now_beijing().date()
    with ProcessPoolExecutor(1, mp_context=get_context("spawn")) as pool:
        for index, n in enumerate(LEVELS, 1):
            for phase in ("查余额", "购票", "抢房"):
                day = (today + timedelta(days=index)).isoformat() if phase == "抢房" else None
                print(f"开始 {n} 人", phase, flush=True)
                result = pool.submit(run_clients, bases, users[:n], seconds, day, phase, client_mode).result()
                cycles += result["cycles"]
                result["verified"] = reconcile(day, cycles)
                expected = ({"201": 1, "409/NO_ROOM_AVAILABLE": n - 1} if day else
                            {"200": result["cycles"] * 6, "201": result["cycles"] * 2})
                if phase == "查余额":
                    expected = {"200": n}
                result["passed"] = (not result["errors"] and result["responses"] == expected
                                    and result["verified"] and (phase != "购票" or result["cycles"] >= n))
                results.append(result)
                print({key: val for key, val in result.items() if key != "endpoints"}, flush=True)
                save(results, seconds, version, workers, client_mode)
    return int(not all(row["passed"] for row in results))


def main():
    global REPORT
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", default=30, type=int, help="每档持续发起新流程的秒数，范围 1 至 120")
    parser.add_argument("--workers", default=1, type=int, choices=(1, 2, 4, 6, 8))
    parser.add_argument("--client-mode", choices=("shared", "independent"), default="shared")
    parser.add_argument("--report-name", help="报告子目录，只允许字母、数字、短横线与下划线")
    args = parser.parse_args()
    if args.report_name:
        if not all(c.isalnum() or c in "-_" for c in args.report_name):
            parser.error("invalid report name")
        REPORT = REPORT / args.report_name
    if not 1 <= args.seconds <= 120:
        parser.error("seconds must be 1..120")
    with tempfile.TemporaryDirectory(prefix="wenquan-load-") as directory:
        os.environ.update(APP_ENV="test", PAYMENT_PROVIDER="mock", DEV_AUTH_ENABLED="true",
                          MEDIA_DIR=str(Path(directory) / "media"), WENQUAN_TEST_MYSQL_URL="",
                          NO_PROXY="127.0.0.1,localhost", PYTHONUTF8="1")
        with database(Path(directory), True) as url, load_server(url, args.workers) as urls:
            return run(urls, args.seconds, args.workers, args.client_mode)


if __name__ == "__main__":
    raise SystemExit(main())
