from __future__ import annotations

import unicodedata
from datetime import datetime
from pathlib import Path

from .worker import DeviceFailure, DeviceUncertain

PRINT_TASK_TYPE = "PRINT_FOOD_TICKET"
LINE_WIDTH = 32

ESC_INIT = b"\x1b@"
ALIGN_LEFT = b"\x1ba\x00"
ALIGN_CENTER = b"\x1ba\x01"
BOLD_ON = b"\x1bE\x01"
BOLD_OFF = b"\x1bE\x00"
SIZE_NORMAL = b"\x1d!\x00"
SIZE_DOUBLE = b"\x1d!\x11"
FEED_LINES = b"\x1bd\x04"


def _char_width(char: str) -> int:
    return 2 if unicodedata.east_asian_width(char) in ("W", "F") else 1


def _width(text: str) -> int:
    return sum(_char_width(char) for char in text)


def _center(text: str, width: int = LINE_WIDTH) -> str:
    return " " * max(0, (width - _width(text)) // 2) + text


def _wrap(text: str, limit: int) -> list[str]:
    lines: list[str] = []
    current, current_width = "", 0
    for char in text:
        char_width = _char_width(char)
        if current and current_width + char_width > limit:
            lines.append(current)
            current, current_width = "", 0
        current += char
        current_width += char_width
    if current:
        lines.append(current)
    return lines or [""]


def _labeled(label: str, value: str) -> list[str]:
    prefix = f"{label}："
    indent = " " * _width(prefix)
    chunks = _wrap(value, max(1, LINE_WIDTH - _width(prefix)))
    return [prefix + chunks[0]] + [indent + chunk for chunk in chunks[1:]]


def _two_columns(left: str, right: str) -> list[str]:
    if _width(left) + _width(right) + 1 <= LINE_WIDTH:
        return [left + " " * (LINE_WIDTH - _width(left) - _width(right)) + right]
    chunks = _wrap(left, max(1, LINE_WIDTH - _width(right) - 1))
    return chunks[:-1] + [chunks[-1] + " " * (LINE_WIDTH - _width(chunks[-1]) - _width(right)) + right]


def ticket_blocks(payload: dict) -> list[dict]:
    pickup_no = str(payload.get("pickup_no") or "").strip() or "----"
    merchant_name = str(payload.get("merchant_name") or "").strip() or "温泉餐厅"
    location = str(payload.get("location") or "").strip()
    created_at = str(payload.get("created_at") or "").strip()
    order_no = str(payload.get("order_no") or "").strip()
    amount_cents = int(payload.get("amount_cents") or 0)
    utensils = payload.get("utensils")
    items = payload.get("items") or []

    blocks: list[dict] = [
        {"text": "温泉度假区", "align": "center", "bold": True, "double": True},
        {"text": "点餐取餐凭证", "align": "center"},
        {"text": "-" * LINE_WIDTH},
        {"text": pickup_no, "align": "center", "bold": True, "double": True},
        {"text": "取 餐 号", "align": "center"},
        {"text": "-" * LINE_WIDTH},
    ]
    for label, value in (("商家", merchant_name), ("位置", location),
                         ("时间", created_at), ("单号", order_no)):
        if value:
            for chunk in _labeled(label, value):
                blocks.append({"text": chunk})
    blocks.append({"text": "-" * LINE_WIDTH})
    for item in items:
        name = str(item.get("name") or "")
        quantity = int(item.get("quantity") or 0)
        unit_cents = int(item.get("unit_price_cents") or 0)
        for chunk in _two_columns(f"{name} x{quantity}", f"￥{unit_cents * quantity / 100:.2f}"):
            blocks.append({"text": chunk})
    blocks.append({"text": "-" * LINE_WIDTH})
    blocks.append({"text": f"合计：￥{amount_cents / 100:.2f}", "bold": True})
    if isinstance(utensils, int):
        blocks.append({"text": f"餐具：{utensils} 份"})
    # Customer text goes to an ESC/POS printer. Keep control bytes out of the raw stream.
    remark = str(payload.get("remark") or "")
    remark = "".join(char if char.isprintable() else " " for char in remark).strip()
    if remark:
        for chunk in _labeled("顾客备注", remark):
            blocks.append({"text": chunk, "bold": True})
    blocks.append({"text": "-" * LINE_WIDTH})
    blocks.append({"text": "请凭取餐号取餐", "align": "center"})
    blocks.append({"text": "祝您用餐愉快", "align": "center"})
    return blocks


def render_text(payload: dict) -> str:
    lines = []
    for block in ticket_blocks(payload):
        text = block["text"]
        if block.get("align") == "center":
            text = _center(text)
        lines.append(text)
    return "\n".join(lines) + "\n"


def build_food_ticket(payload: dict, encoding: str = "gbk") -> bytes:
    parts = [ESC_INIT, ALIGN_LEFT, SIZE_NORMAL, BOLD_OFF]
    for block in ticket_blocks(payload):
        text = block["text"]
        if block.get("double"):
            text = _center(text, LINE_WIDTH // 2)
        elif block.get("align") == "center":
            text = _center(text)
        parts.extend([
            ALIGN_CENTER if block.get("align") == "center" else ALIGN_LEFT,
            SIZE_DOUBLE if block.get("double") else SIZE_NORMAL,
            BOLD_ON if block.get("bold") else BOLD_OFF,
            text.encode(encoding, errors="replace"),
            b"\r\n",
        ])
    parts.extend([ALIGN_LEFT, SIZE_NORMAL, BOLD_OFF, FEED_LINES])
    return b"".join(parts)


def _print_raw(printer_name: str, data: bytes) -> None:
    try:
        import win32print
    except ImportError as exc:  # pragma: no cover - only relevant on Windows
        raise DeviceFailure("pywin32 is required for Windows raw printing") from exc

    try:
        handle = win32print.OpenPrinter(printer_name)
    except Exception as exc:
        raise DeviceFailure(f"cannot open printer {printer_name}: {exc}") from exc
    try:
        try:
            win32print.StartDocPrinter(handle, 1, ("Wenquan Food Ticket", None, "RAW"))
        except Exception as exc:
            raise DeviceFailure(f"cannot start print job on {printer_name}: {exc}") from exc
        try:
            win32print.StartPagePrinter(handle)
            written = win32print.WritePrinter(handle, data)
            if written != len(data):
                raise DeviceUncertain(f"printer accepted {written} of {len(data)} bytes")
            win32print.EndPagePrinter(handle)
        except DeviceUncertain:
            raise
        except Exception as exc:
            raise DeviceUncertain(f"print job may be incomplete: {exc}") from exc
        finally:
            win32print.EndDocPrinter(handle)
    finally:
        win32print.ClosePrinter(handle)


class PrinterAdapter:
    """ESC/POS 小票适配器：打印机队列名存在时走 Windows RAW 打印，否则只写预览文件。"""

    def __init__(self, *, printer_name: str | None = None, encoding: str = "gbk",
                 preview_dir: str | Path | None = None):
        self.printer_name = (printer_name or "").strip()
        self.encoding = encoding or "gbk"
        self.preview_dir = Path(preview_dir) if preview_dir else None
        if not self.printer_name and self.preview_dir is None:
            raise ValueError("PrinterAdapter needs WENQUAN_PRINTER_NAME or WENQUAN_PRINT_PREVIEW_DIR")

    def _write_preview(self, task: dict, payload: dict, data: bytes) -> None:
        assert self.preview_dir is not None
        self.preview_dir.mkdir(parents=True, exist_ok=True)
        stem = f"{datetime.now():%Y%m%d-%H%M%S}-{task.get('task_no') or task.get('id', 'task')}"
        (self.preview_dir / f"{stem}.bin").write_bytes(data)
        (self.preview_dir / f"{stem}.txt").write_text(render_text(payload), encoding="utf-8")

    def execute(self, task: dict) -> None:
        if task.get("task_type") != PRINT_TASK_TYPE:
            raise DeviceFailure(f"printer adapter does not handle task type {task.get('task_type')}")
        payload = task.get("payload") or {}
        data = build_food_ticket(payload, self.encoding)
        if self.preview_dir is not None:
            self._write_preview(task, payload, data)
        if self.printer_name:
            _print_raw(self.printer_name, data)
