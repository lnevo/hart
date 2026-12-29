"""mimic_http.py: the mimic's page and API, served on this machine's loopback over a fake bus (no broker, nothing
published)."""

from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("tools/mqtt-mimic")
import mimic_http as MH  # noqa: E402

LAYOUT = {"blocks": [{"addr": "100"}], "turnouts": [], "heads": []}


class FakeBus:
    """What the handler asks of a Bus, recorded; set_turnout refuses a state as Bus does."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []
        self.client_gone = False

    def snapshot(self) -> dict[str, object]:
        return {"mqtt": {"host": "fake", "connected": False}, "sensors": {}, "turnouts": {}, "heads": {}}

    def set_occupancy(self, addr: str, state: str) -> None:
        self.calls.append(("occupancy", addr, state))

    def set_turnout(self, layout: object, addr: str, state: str) -> None:
        raise ValueError("turnout must be CLOSED or THROWN")

    def clear_occupancy(self, layout: object) -> None:
        if self.client_gone:
            raise FileNotFoundError("mosquitto_pub")
        self.calls.append(("clear",))


class Api(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        web = Path(tmp.name)
        (web / "mimic.css").write_text("body {}\n", encoding="utf-8")
        self.bus = FakeBus()
        handler = MH.make_handler(
            LAYOUT,  # type: ignore[arg-type]
            self.bus,  # type: ignore[arg-type]
            b"<html></html>",
            web,
            {"/mimic.css": "text/css; charset=utf-8"},
        )
        handler.log_message = lambda *a: None  # type: ignore[method-assign]
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        # why: shutdown() waits for serve_forever to look, every 0.5 s unless told
        threading.Thread(target=self.httpd.serve_forever, args=(0.01,), daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def get(self, path: str) -> tuple[int, str, bytes]:
        try:
            with urllib.request.urlopen(self.base + path, timeout=5) as r:
                return r.status, r.headers["Content-Type"], r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers["Content-Type"], e.read()

    def post(self, path: str, body: object = None, raw: bytes | None = None) -> tuple[int, object]:
        """POST body as JSON (or raw bytes as they are); the status and the reply's JSON, None when it is not JSON."""
        data = raw if raw is not None else json.dumps(body).encode()
        req = urllib.request.Request(self.base + path, data=data, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            reply = e.read()
            return e.code, json.loads(reply) if e.headers["Content-Type"] == "application/json" else None

    def test_the_page_its_shared_files_and_the_layout(self) -> None:
        self.assertEqual(self.get("/"), (200, "text/html; charset=utf-8", b"<html></html>"))
        self.assertEqual(self.get("/mimic.css"), (200, "text/css; charset=utf-8", b"body {}\n"))
        status, kind, body = self.get("/api/layout")
        self.assertEqual((status, kind, json.loads(body)), (200, "application/json", LAYOUT))
        self.assertEqual(json.loads(self.get("/api/state")[2])["mqtt"], {"host": "fake", "connected": False})
        self.assertEqual(self.get("/nothing")[0], 404)

    def test_posts_reach_the_bus_and_a_refusal_is_a_400(self) -> None:
        self.assertEqual(self.post("/api/occupancy", {"addr": "100", "state": "ACTIVE"}), (200, {"ok": True}))
        self.assertEqual(self.post("/api/occupancy/clear", {}), (200, {"ok": True}))
        self.assertEqual(self.bus.calls, [("occupancy", "100", "ACTIVE"), ("clear",)])
        self.assertEqual(
            self.post("/api/turnout", {"addr": "7", "state": "open"}),
            (400, {"ok": False, "error": "turnout must be CLOSED or THROWN"}),
        )
        self.assertEqual(self.post("/api/occupancy", {"addr": "100"}), (400, {"ok": False, "error": "'state'"}))
        self.assertEqual(
            self.post("/api/occupancy", ["not", "an", "object"]),
            (400, {"ok": False, "error": "the request body is not a JSON object"}),
        )
        self.assertEqual(self.post("/api/nothing", {}), (404, None))

    def test_an_unknown_path_is_a_404_before_its_body_is_read(self) -> None:
        self.assertEqual(self.post("/api/nothing", raw=b"not json"), (404, None))
        self.assertEqual(self.post("/api/nothing", ["not", "an", "object"]), (404, None))
        self.assertEqual(self.post("/api/occupancy", raw=b"not json")[0], 400)
        self.assertEqual(self.bus.calls, [])

    def test_a_client_that_cannot_run_is_a_json_503(self) -> None:
        self.bus.client_gone = True
        status, body = self.post("/api/occupancy/clear", {})
        self.assertEqual((status, body), (503, {"ok": False, "error": "mosquitto_pub"}))


if __name__ == "__main__":
    unittest.main()
