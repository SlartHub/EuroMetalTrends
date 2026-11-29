"""Lightweight stdlib HTTP server serving the dashboard, JSON API, and SSE stream."""

from __future__ import annotations

import json
import logging
import queue
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .config import Settings
from .poller import TrendPoller
from .storage import AggregatedStore

logger = logging.getLogger(__name__)
WEB_DIR = Path(__file__).parent / "web"


class TrendHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(
        self,
        server_address: tuple[str, int],
        settings: Settings,
        store: AggregatedStore,
        poller: TrendPoller,
    ) -> None:
        super().__init__(server_address, TrendRequestHandler)
        self.settings = settings
        self.store = store
        self.poller = poller


class TrendRequestHandler(BaseHTTPRequestHandler):
    server: TrendHTTPServer  # type: ignore[assignment]

    def log_message(self, fmt: str, *args) -> None:
        logger.debug("%s - %s", self.address_string(), fmt % args)

    def _send_json(self, payload: dict, status: int = HTTPStatus.OK) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path in ("/", "/index.html"):
            index_file = WEB_DIR / "index.html"
            data = index_file.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return

        if path == "/api/health":
            self._send_json({"ok": True, "status": self.server.poller.get_status()})
            return

        if path == "/api/stats":
            qs = parse_qs(parsed.query)
            subreddit = qs.get("subreddit", ["all"])[0]
            try:
                hours = max(1, min(168, int(qs.get("hours", ["24"])[0])))
            except ValueError:
                hours = 24
            summary = self.server.store.get_dashboard_summary(
                subreddit=subreddit, hours=hours
            )
            summary["status"] = self.server.poller.get_status()
            self._send_json(summary)
            return

        if path == "/api/stream":
            self._handle_sse()
            return

        self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)

    def _handle_sse(self) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()

        q = self.server.poller.subscribe()
        try:
            init_msg = json.dumps(
                {"type": "connected", "status": self.server.poller.get_status()}
            )
            self.wfile.write(f"data: {init_msg}\n\n".encode("utf-8"))
            self.wfile.flush()

            while True:
                try:
                    event = q.get(timeout=20)
                    msg = json.dumps(event)
                    self.wfile.write(f"data: {msg}\n\n".encode("utf-8"))
                    self.wfile.flush()
                except queue.Empty:
                    # Keep-alive heartbeat comment
                    self.wfile.write(b": keepalive\n\n")
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            self.server.poller.unsubscribe(q)
