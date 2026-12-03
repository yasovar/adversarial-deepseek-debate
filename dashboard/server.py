from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
from pathlib import Path
from typing import Any

import uvicorn
from fastapi import FastAPI, Header, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from .state import DashboardState

STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(state: DashboardState) -> FastAPI:
    app = FastAPI(
        title="Adversarial Debate Dashboard",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "index.html",
            headers={"Cache-Control": "no-cache"},
        )

    @app.get("/api/state")
    async def snapshot() -> JSONResponse:
        return JSONResponse(
            state.snapshot(),
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/health")
    async def health() -> dict[str, Any]:
        return {"ok": True, "status": state.status, "last_seq": state.last_seq}

    @app.get("/api/events")
    async def events(
        request: Request,
        after: int = 0,
        last_event_id: str | None = Header(default=None, alias="Last-Event-ID"),
    ) -> StreamingResponse:
        if last_event_id and last_event_id.isdigit():
            after = max(after, int(last_event_id))

        async def generate():
            last = max(0, after)
            yield ": connected\n\n"
            idle_since = time.monotonic()
            while True:
                if await request.is_disconnected():
                    break
                pending = state.events_after(last)
                if pending:
                    for event in pending:
                        last = event["seq"]
                        yield (
                            f"id: {last}\n"
                            f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                        )
                    idle_since = time.monotonic()
                elif time.monotonic() - idle_since >= 10:
                    yield ": keep-alive\n\n"
                    idle_since = time.monotonic()

                if state.status in {"finished", "error"} and last >= state.last_seq:
                    break
                await asyncio.sleep(0.2)

        return StreamingResponse(
            generate(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    return app


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


class DashboardServer:
    def __init__(
        self,
        state: DashboardState,
        host: str = "127.0.0.1",
        port: int | None = None,
    ) -> None:
        self.state = state
        self.host = host
        self._requested_port = port
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None
        self.url = ""

    def start(self) -> str:
        port = (
            self._requested_port
            if self._requested_port not in (None, 0)
            else _free_port()
        )
        self.url = f"http://{self.host}:{port}"
        config = uvicorn.Config(
            create_app(self.state),
            host=self.host,
            port=port,
            log_level="warning",
            access_log=False,
        )
        server = uvicorn.Server(config)
        # The server runs in a worker thread. Signal handlers are only valid in
        # the main thread, and Ctrl+C is handled by main.py.
        server.install_signal_handlers = lambda: None
        self._server = server
        self._thread = threading.Thread(
            target=server.run,
            name="debate-dashboard",
            daemon=True,
        )
        self._thread.start()
        deadline = time.monotonic() + 12
        while not server.started:
            if time.monotonic() > deadline:
                raise RuntimeError(f"Dashboard did not start at {self.url}")
            if not self._thread.is_alive():
                raise RuntimeError(f"Dashboard stopped while starting at {self.url}")
            time.sleep(0.05)
        return self.url

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=5)
