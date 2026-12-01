from __future__ import annotations

import os
import time
from pathlib import Path

from .client import HttpBackend
from .printer import PrinterAdapter
from .worker import CompositeAdapter, MockAdapter, TaskWorker, WorkerBackendError


def main() -> None:
    api_base = os.environ.get("WENQUAN_API_BASE", "http://127.0.0.1:8000/api/v1")
    token = os.environ.get("WENQUAN_DEVICE_TOKEN", "dev-device-service-change-me")
    worker_id = os.environ.get("WENQUAN_WORKER_ID", "windows-frontdesk-01")
    reader_id = os.environ.get("WENQUAN_READER_ID", "mock-reader")
    mock_result = os.environ.get("WENQUAN_MOCK_RESULT", "SUCCEEDED")
    interval = float(os.environ.get("WENQUAN_POLL_SECONDS", "2"))
    journal = Path(os.environ.get("WENQUAN_RESULT_JOURNAL", "./pending-device-result.json"))
    printer_name = os.environ.get("WENQUAN_PRINTER_NAME", "").strip()
    printer_encoding = os.environ.get("WENQUAN_PRINTER_ENCODING", "gbk").strip() or "gbk"
    preview_dir = os.environ.get("WENQUAN_PRINT_PREVIEW_DIR", "").strip()
    task_types = [item.strip().upper() for item in
                  os.environ.get("WENQUAN_TASK_TYPES", "").split(",") if item.strip()] or None

    mock = MockAdapter(mock_result)
    adapter = mock
    if printer_name or preview_dir:
        printer = PrinterAdapter(printer_name=printer_name or None, encoding=printer_encoding,
                                 preview_dir=preview_dir or None)
        adapter = CompositeAdapter({"PRINT_FOOD_TICKET": printer}, default=mock)
    print(f"device worker {worker_id} printer={printer_name or '-'} "
          f"preview={preview_dir or '-'} task_types={task_types or 'ALL'}", flush=True)

    backend = HttpBackend(api_base, token, worker_id=worker_id, reader_id=reader_id,
                          task_types=task_types)
    worker = TaskWorker(backend, adapter, worker_id=worker_id,
                        reader_id=reader_id, journal_path=journal)
    delay = interval
    while True:
        try:
            worked = worker.process_once()
            delay = interval
        except WorkerBackendError as exc:
            # No local hardware retry is implied by a backend outage. Exponential backoff
            # only retries HTTP polling; hardware commands are never replayed automatically.
            print(f"device backend unavailable: {exc}", flush=True)
            delay = min(delay * 2, 60)
            worked = False
        if not worked:
            time.sleep(delay)


if __name__ == "__main__":
    main()
