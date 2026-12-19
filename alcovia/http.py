"""Minimal stdlib HTTP layer for the tool service."""

from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

from .service import ToolService
from .tools import catalog_response


def make_handler(service: ToolService):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            return

        def _send_json(self, status: int, payload: dict) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_body(self) -> bytes:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if length <= 0:
                return b""
            return self.rfile.read(length)

        def do_GET(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            if path == "/tools":
                self._send_json(200, catalog_response())
                return
            self._send_json(
                404,
                {
                    "ok": False,
                    "error": {"code": "not_found", "message": "Unknown endpoint."},
                },
            )

        def do_POST(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            if path == "/reset":
                self._read_body()
                data = service.reset()
                self._send_json(200, {"ok": True, "data": data})
                return
            if not path.startswith("/tools/"):
                self._read_body()
                self._send_json(
                    404,
                    {
                        "ok": False,
                        "error": {"code": "not_found", "message": "Unknown endpoint."},
                    },
                )
                return

            tool_name = unquote(path[len("/tools/") :])
            raw_body = self._read_body()
            try:
                payload = json.loads(raw_body.decode("utf-8")) if raw_body else None
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._send_json(
                    400,
                    {
                        "ok": False,
                        "error": {
                            "code": "invalid_request",
                            "message": "Request body must be valid JSON.",
                        },
                    },
                )
                return
            result = service.call(tool_name, payload)
            self._send_json(200, result)

    return Handler


def run_server(host: str = "0.0.0.0", port: int | None = None) -> None:
    if port is None:
        port = int(os.environ.get("PORT", "8080"))
    service = ToolService()
    server = ThreadingHTTPServer((host, port), make_handler(service))
    print(f"Alcovia tool service listening on http://127.0.0.1:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
