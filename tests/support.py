"""Shared HTTP test harness: one live server on an ephemeral port per class."""

from __future__ import annotations

import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from alcovia.http import make_handler
from alcovia.service import ToolService
from alcovia.store import ACTION_LOG_PATH


class HttpTestCase(unittest.TestCase):
    service: ToolService
    server: ThreadingHTTPServer
    thread: threading.Thread
    base_url: str

    @classmethod
    def setUpClass(cls) -> None:
        cls.service = ToolService()
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(cls.service))
        cls.base_url = f"http://127.0.0.1:{cls.server.server_address[1]}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.thread.join(timeout=5)
        if ACTION_LOG_PATH.exists():
            ACTION_LOG_PATH.write_text("", encoding="utf-8")

    def setUp(self) -> None:
        status, body = self.request("POST", "/reset", {})
        self.assertEqual(status, 200)
        self.assertEqual(body, {"ok": True, "data": {"reset": True}})

    def request(self, method: str, path: str, payload: object = None) -> tuple[int, dict]:
        url = self.base_url + path
        data = None
        headers = {}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, json.loads(raw) if raw else {}
        except urllib.error.HTTPError as error:
            raw = error.read().decode("utf-8")
            return error.code, json.loads(raw) if raw else {}

    def call(self, tool: str, caller_id: str, role: str, **args) -> dict:
        status, body = self.request(
            "POST",
            f"/tools/{tool}",
            {"caller_id": caller_id, "role": role, "args": args},
        )
        self.assertEqual(status, 200)
        return body

    def post_raw(self, path: str, raw: bytes) -> tuple[int, dict]:
        req = urllib.request.Request(
            self.base_url + path,
            data=raw,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read().decode("utf-8"))

    def assert_ok(self, response: dict) -> dict:
        self.assertTrue(response.get("ok"), response)
        self.assertIn("data", response)
        return response["data"]

    def assert_error(self, response: dict, code: str) -> dict:
        self.assertFalse(response.get("ok"), response)
        self.assertEqual(response.get("error", {}).get("code"), code, response)
        self.assertTrue(response["error"].get("message"))
        return response["error"]

    def read_action_log(self) -> list[dict]:
        if not ACTION_LOG_PATH.exists():
            return []
        return [
            json.loads(line)
            for line in ACTION_LOG_PATH.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
