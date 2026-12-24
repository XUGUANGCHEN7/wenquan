"""One command for Windows, Linux and GitHub Actions. Run from the repository root."""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from datetime import datetime
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import xml.etree.ElementTree as ET

import httpx

from smoke_services import ROOT, merchant_flow

# Keep one fast, representative subset of the existing integration suite.
CASES = {
    "会员注册与重复登录共用钱包": "registration::test_phone_registration_and_repeat_login_reuse_one_wallet",
    "重复充值只入账一次": "wallet_identity::test_duplicate_recharge_confirmation_credits_once",
    "储值、购票、私汤分房、两类点餐及账本": "stage1_business_flow::test_recharge_ticket_room_dining_refund_and_ledger",
    "选柜区、顺序分柜与重复核验": "auto_locker_zones::test_choose_zones_rotates_past_occupied_numbers_and_replays_without_reallocation",
    "已核验票券不可再次使用": "ticket_verification_flow::test_public_ticket_number_frontdesk_first_use_and_repeat",
    "公共门票核验后逐张入账": "batch_ticket_verification::test_ticket_revenue_follows_each_successful_admission",
    "私汤核验后入账": "web_operations::test_private_revenue_enters_reports_on_successful_verification",
    "未核验门票自动退款": "ticket_verification_flow::test_unused_public_ticket_refunds_automatically_and_blocks_admission",
    "私汤审核后退款": "ticket_verification_flow::test_private_order_refunds_only_after_web_approval",
    "退款记录搜索与权限": "refund_review_list::test_refund_review_lists_and_completed_search",
    "两类点餐备注与小票补打": "dining_pickup::test_dining_details_are_saved_and_shared_with_merchant",
}

MANUAL = [
    "两端真机扫码和微信手机号授权，核对会员与余额。",
    "在获授权的商户联调环境确认真实支付、回调与原路退款。",
    "核对实体小票出纸、补打、备注和金额，并现场验证柜锁、手牌与闸机。",
]
REPORT = ROOT / "tmp" / "smoke" / "latest.md"
results = []


def record(name, ok, detail=""):
    results.append((name, ok, detail))
    print(f"[{'通过' if ok else '失败'}] {name} {detail}", flush=True)


@contextmanager
def step(name, *, independent=False):
    print(f"\n[检查] {name}", flush=True)
    start = time.monotonic()
    try:
        yield
    except Exception as exc:
        detail = "连接失败，请确认服务已启动" if isinstance(exc, httpx.ConnectError) else type(exc).__name__
        record(name, False, detail)
        if not independent:
            raise
    else:
        record(name, True, f"{time.monotonic() - start:.1f}s")


def backend_checks(directory):
    report = directory / "pytest.xml"
    nodes = ["tests/test_" + case.replace("::", ".py::") for case in CASES.values()]
    completed = subprocess.run(
        [sys.executable, "-m", "pytest", "--tb=short", "-ra", "--junitxml", str(report), *nodes],
        cwd=ROOT / "backend", timeout=240,
    )
    cases = ET.parse(report).findall(".//testcase") if report.is_file() else []
    for label, selector in CASES.items():
        function = selector.split("::")[1]
        matches = [case for case in cases if case.get("name", "").split("[")[0] == function]
        ok = bool(matches) and not any(c.find(tag) is not None for c in matches
                                       for tag in ("error", "failure", "skipped"))
        record(label, ok, f"{len(matches)} 项" if ok else function)
    completed.check_returncode()


def frontend_checks(project, directory, build):
    npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
    if not npm:
        raise RuntimeError("请先安装 Node.js 和 npm")
    cwd = ROOT / project
    modules = cwd / "node_modules"
    if not modules.is_dir():
        subprocess.run([npm, "ci", "--no-audit", "--no-fund"], cwd=cwd, check=True, timeout=360)
    elif project == "frontend_web" and not (modules / "playwright-core").is_dir():
        subprocess.run([npm, "install", "--no-save", "--no-audit", "--no-fund"], cwd=cwd,
                       check=True, timeout=360)
    subprocess.run([npm, "test"], cwd=cwd, check=True, timeout=150)
    if build and project == "frontend_web":
        subprocess.run([npm, "run", "typecheck"], cwd=cwd, check=True, timeout=120)
    elif build:
        output = directory / project / "mp-weixin"
        subprocess.run([npm, "run", "build:mp-weixin", "--", "--outDir", str(output)], cwd=cwd,
                       check=True, timeout=240)
        if not (output / "app.json").is_file():
            raise RuntimeError(f"{project} 未生成微信包")


def live_checks():
    origin = "http://127.0.0.1:5173"
    with httpx.Client(base_url="http://127.0.0.1:8000/api/v1", timeout=6, trust_env=False) as api:
        with step("本机后端和数据库读取（8000）", independent=True):
            assert api.get("/health").raise_for_status().json()["status"] == "ok"
            products = api.get("/catalog/ticket-products").raise_for_status().json()
            assert {"WEEKDAY", "HOLIDAY"} <= {row["day_type"] for row in products}
        with step("本机 Web 首页（5173）", independent=True):
            assert 'id="app"' in api.get(origin + "/").raise_for_status().text
        with step("Web 登录跨域预检", independent=True):
            response = api.options("/auth/dev", headers={"Origin": origin, "Access-Control-Request-Method": "POST",
                                                        "Access-Control-Request-Headers": "content-type"})
            assert response.raise_for_status().headers.get("access-control-allow-origin") == origin


def save_report(mode, edition):
    passed = sum(ok for _, ok, _ in results)
    success = bool(results) and passed == len(results)
    title = f"{mode} · {'通过' if success else '失败'}（{passed}/{len(results)}）"
    lines = ["# 蜀南温泉 · " + title, "", datetime.now().astimezone().isoformat(timespec="seconds"),
             "", "| 检查项 | 结果 | 详情 |", "|---|---|---|"]
    for name, ok, detail in results:
        lines.append(f"| {name} | {'通过' if ok else '失败'} | {detail} |")
    if not success:
        lines += ["", "未列出的后续步骤尚未执行。请检查终端或 GitHub Actions 日志中的首个失败步骤。"]
    lines += ["", "## 仍需人工验收", "", *["- [ ] " + item for item in MANUAL], ""]
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    for path in (REPORT, REPORT.with_name(edition + ".md")):
        path.write_text("\n".join(lines), encoding="utf-8")
    print(f"\n{title}\n报告 {REPORT}")
    for item in MANUAL:
        print("[待人工确认]", item)
    return 0 if success else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--mysql", action="store_true", help="用独立 MySQL 8.4 容器运行跨服务检查")
    modes.add_argument("--live", action="store_true", help="只读检查本机已启动的 8000 和 5173 服务")
    parser.add_argument("--build", action="store_true", help="同时编译两个微信包并检查 Web 类型")
    args = parser.parse_args()
    if args.live and args.build:
        parser.error("--live 不能与 --build 同用")
    if not __debug__:
        parser.error("请关闭 Python 优化模式，防止断言被跳过")
    mode = "营业前只读检查" if args.live else "隔离冒烟测试" + ("（含构建）" if args.build else "")
    print(mode, flush=True)
    try:
        if args.live:
            live_checks()
        else:
            with tempfile.TemporaryDirectory(prefix="wenquan-smoke-") as tmp:
                directory = Path(tmp).resolve()
                # Replace application tokens, payment mode and writable paths before app imports.
                os.environ.update(
                    APP_ENV="test", PAYMENT_PROVIDER="mock", DEV_AUTH_ENABLED="true",
                    DATABASE_URL=f"sqlite+pysqlite:///{(directory / 'fixture.sqlite3').as_posix()}",
                    MEDIA_DIR=str(directory / "media"), DEVICE_SERVICE_TOKEN="dev-device-service-change-me",
                    WEB_ORIGIN="http://localhost:5173", WENQUAN_TEST_MYSQL_URL="", PYTEST_ADDOPTS="",
                    NO_PROXY="127.0.0.1,localhost", PYTHONUTF8="1",
                )
                for role in ("member", "frontdesk", "merchant", "finance", "admin"):
                    os.environ[f"DEV_{role.upper()}_TOKEN"] = "dev-" + role
                for project, label in (("frontend_1", "购票小程序"), ("frontend_2", "点餐小程序"),
                                       ("frontend_web", "运营 Web ")):
                    task = "测试"
                    if args.build:
                        task += "及类型检查" if project == "frontend_web" else "及编译"
                    with step(label + task):
                        frontend_checks(project, directory, args.build)
                with step("核心业务接口回归（临时 SQLite）"):
                    backend_checks(directory)
                merchant_flow(directory, args.mysql, step)
    except Exception as exc:
        if not results or results[-1][1]:
            record("测试环境或清理", False, type(exc).__name__)
        traceback.print_exc()
    return save_report(mode, "live" if args.live else "full" if args.build else "quick")


if __name__ == "__main__":
    sys.exit(main())
