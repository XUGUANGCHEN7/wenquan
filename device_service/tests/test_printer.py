import unicodedata

import pytest

from wenquan_device_service.printer import (
    LINE_WIDTH, PrinterAdapter, build_food_ticket, render_text,
)
from wenquan_device_service.worker import CompositeAdapter, DeviceFailure, MockAdapter

PAYLOAD = {
    "pickup_no": "Q0007",
    "order_no": "FD20261130120000ABCDEF123456",
    "merchant_name": "山泉食坊",
    "location": "8 号私汤房",
    "created_at": "2026-11-30 14:05",
    "amount_cents": 8_800,
    "utensils": 2,
    "items": [
        {"name": "暖汤荞麦面", "quantity": 2, "unit_price_cents": 3_800},
        {"name": "桂花乌龙", "quantity": 1, "unit_price_cents": 1_200},
    ],
}


def _display_width(text):
    return sum(2 if unicodedata.east_asian_width(char) in ("W", "F") else 1 for char in text)


def test_ticket_contains_pickup_number_items_and_total():
    text = render_text(PAYLOAD)
    assert "Q0007" in text
    assert "暖汤荞麦面 x2" in text
    assert "￥76.00" in text
    assert "合计：￥88.00" in text
    assert "餐具：2 份" in text


def test_every_line_fits_58mm_paper():
    for line in render_text(PAYLOAD).splitlines():
        assert _display_width(line) <= LINE_WIDTH


def test_customer_remark_wraps_and_is_safe_for_raw_printing():
    remark = "少辣不放葱" * 12
    payload = {**PAYLOAD, "remark": remark}
    text = render_text(payload)
    assert "顾客备注：" + remark in "".join(text.split())
    assert all(_display_width(line) <= LINE_WIDTH for line in text.splitlines())
    assert "顾客备注：少辣".encode("gbk") in build_food_ticket(payload)
    assert b"\x1b@" not in build_food_ticket({**PAYLOAD, "remark": "少辣\x1b@不要葱"})[2:]
    for empty in (None, "", "   "):
        assert render_text({**PAYLOAD, "remark": empty}) == render_text(PAYLOAD)
    assert "顾客备注" not in render_text(PAYLOAD)


def test_ticket_is_escpos_and_gbk_encoded():
    data = build_food_ticket(PAYLOAD)
    assert data.startswith(b"\x1b@")
    assert "Q0007".encode("gbk") in data
    assert "山泉食坊".encode("gbk") in data
    assert data.endswith(b"\x1bd\x04")


def test_preview_mode_writes_bin_and_text(tmp_path):
    adapter = PrinterAdapter(preview_dir=tmp_path)
    adapter.execute({"task_type": "PRINT_FOOD_TICKET", "task_no": "DT-TEST-1", "payload": PAYLOAD})
    assert len(list(tmp_path.glob("*.bin"))) == 1
    preview = next(tmp_path.glob("*.txt")).read_text(encoding="utf-8")
    assert "Q0007" in preview


def test_printer_rejects_other_task_types(tmp_path):
    adapter = PrinterAdapter(preview_dir=tmp_path)
    with pytest.raises(DeviceFailure):
        adapter.execute({"task_type": "ISSUE_CARD", "payload": {}})


def test_composite_adapter_dispatches_by_task_type():
    calls = []

    class Recorder:
        def __init__(self, name):
            self.name = name

        def execute(self, task):
            calls.append(self.name)

    adapter = CompositeAdapter({"PRINT_FOOD_TICKET": Recorder("print")}, default=Recorder("mock"))
    adapter.execute({"task_type": "PRINT_FOOD_TICKET"})
    adapter.execute({"task_type": "ISSUE_CARD"})
    assert calls == ["print", "mock"]


def test_mock_adapter_still_available_for_other_tasks():
    MockAdapter("SUCCEEDED").execute({"task_type": "ISSUE_CARD", "payload": {}})
