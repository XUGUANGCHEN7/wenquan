"""Local Uvicorn instances with separate ephemeral ports, sharing the test MySQL."""
import asyncio
from contextlib import contextmanager
from multiprocessing import get_context
import socket
import time

import uvicorn

from smoke_services import api_server


def serve(index, ports, counts, stop):
    from app.main import app

    async def worker(sock):
        config = uvicorn.Config(app, access_log=False, log_level="warning")
        server = uvicorn.Server(config)
        task = asyncio.create_task(server.serve(sockets=[sock]))
        while not task.done() and not server.started:
            await asyncio.sleep(0.05)
        if server.started:
            ports[index] = sock.getsockname()[1]
        while not task.done() and not stop.is_set():
            await asyncio.sleep(0.1)
        server.should_exit = True
        await task
        counts[index] = server.server_state.total_requests

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        asyncio.run(worker(sock))


@contextmanager
def load_server(url, workers):
    # Run migrations and demo initialization once before spawning child processes.
    with api_server(url, "http://127.0.0.1:5173") as api:
        if workers == 1:
            yield [str(api.base_url)]
            return

    # Separate listeners avoid sharing a Windows IO completion port across processes.
    ctx = get_context("spawn")
    stop = ctx.Event()
    ports = ctx.Array("i", workers)
    counts = ctx.Array("i", workers)
    processes = []
    try:
        for index in range(workers):
            process = ctx.Process(target=serve, args=(index, ports, counts, stop))
            process.start()
            processes.append(process)
            deadline = time.monotonic() + 60
            while not ports[index]:
                if not process.is_alive() or time.monotonic() >= deadline:
                    raise RuntimeError(f"压测进程 {index + 1} 启动失败")
                time.sleep(0.1)
        yield [f"http://127.0.0.1:{port}/api/v1/" for port in ports]
    finally:
        stop.set()
        for process in processes:
            process.join(timeout=15)
            if process.is_alive():
                process.terminate()
                process.join()
        print("各后端进程处理请求数（含预热）", list(counts), flush=True)
    if any(p.exitcode != 0 for p in processes) or min(counts) == 0:
        raise RuntimeError("部分后端进程退出异常或未收到请求")
