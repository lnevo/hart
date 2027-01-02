"""Headless Chrome over the DevTools protocol for www/scripts/ux_measure.py: archive/history/wiki/projects/ux-eight.md (U-L0)."""

from __future__ import annotations

import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

CHROME_PATHS = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/usr/bin/google-chrome",
    "/usr/bin/google-chrome-stable",
    "/usr/bin/chromium",
    "/usr/bin/chromium-browser",
    "/opt/google/chrome/chrome",
)
CHROME_NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome")
# why: nav.js adds the owner-only Admin link on the home network (the measurer's), and the link checker follows it to sign-in
VISITOR_INIT = "try { sessionStorage.setItem('hart-admin-link', '0:' + Date.now()); } catch (e) {}"
MOBILE_HEIGHT = 812
DESKTOP_HEIGHT = 900
QUIET_S = 2.0
QUIET_MAX_S = 15.0
QUIET_OPEN = 2


class CdpError(Exception):
    pass


def find_chrome() -> str:
    named = os.environ.get("HART_CHROME")
    if named:
        if not Path(named).is_file():
            raise CdpError(f"HART_CHROME={named} is not a file")
        return named
    for path in CHROME_PATHS:
        if Path(path).is_file():
            return path
    for name in CHROME_NAMES:
        found = shutil.which(name)
        if found:
            return found
    raise CdpError("no Chrome found: install Google Chrome or Chromium, or set HART_CHROME to its binary")


class WebSocket:
    def __init__(self, host: str, port: int, path: str, timeout: float = 30) -> None:
        self.sock = socket.create_connection((host, port), timeout)
        key = base64.b64encode(os.urandom(16)).decode()
        head = (
            f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
            f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n\r\n"
        )
        self.sock.sendall(head.encode())
        reply = b""
        while b"\r\n\r\n" not in reply:
            chunk = self.sock.recv(4096)
            if not chunk:
                raise CdpError("Chrome closed the connection during the WebSocket handshake")
            reply += chunk
        if b" 101 " not in reply.split(b"\r\n", 1)[0]:
            status = reply.split(b"\r\n", 1)[0].decode(errors="replace")
            raise CdpError(f"WebSocket handshake refused: {status}")
        self.rest = reply.split(b"\r\n\r\n", 1)[1]
        self.sock.settimeout(None)
        self.lock = threading.Lock()

    def send(self, text: str) -> None:
        data = text.encode()
        n = len(data)
        if n < 126:
            head = bytes([0x81, 0x80 | n])
        elif n < 1 << 16:
            head = bytes([0x81, 0x80 | 126]) + n.to_bytes(2, "big")
        else:
            head = bytes([0x81, 0x80 | 127]) + n.to_bytes(8, "big")
        mask = os.urandom(4)
        pad = (mask * (n // 4 + 1))[:n]
        body = (int.from_bytes(data, "big") ^ int.from_bytes(pad, "big")).to_bytes(n, "big") if n else b""
        with self.lock:
            self.sock.sendall(head + mask + body)

    def _exact(self, n: int) -> bytes:
        out = self.rest[:n]
        self.rest = self.rest[n:]
        while len(out) < n:
            chunk = self.sock.recv(max(65536, n - len(out)))
            if not chunk:
                raise CdpError("Chrome closed the DevTools connection")
            out += chunk
        if len(out) > n:
            self.rest = out[n:] + self.rest
            out = out[:n]
        return out

    def recv(self) -> str:
        parts: list[bytes] = []
        while True:
            b0, b1 = self._exact(2)
            n = b1 & 0x7F
            if n == 126:
                n = int.from_bytes(self._exact(2), "big")
            elif n == 127:
                n = int.from_bytes(self._exact(8), "big")
            mask = self._exact(4) if b1 & 0x80 else b""
            data = self._exact(n)
            if mask:
                pad = (mask * (n // 4 + 1))[:n]
                data = (int.from_bytes(data, "big") ^ int.from_bytes(pad, "big")).to_bytes(n, "big")
            op = b0 & 0x0F
            if op == 8:
                raise CdpError("Chrome closed the DevTools connection")
            if op == 9:
                self._control(0xA, data)
                continue
            if op in (0, 1, 2):
                parts.append(data)
                if b0 & 0x80:
                    return b"".join(parts).decode("utf-8", errors="replace")

    def _control(self, op: int, data: bytes) -> None:
        mask = os.urandom(4)
        body = bytes(b ^ mask[i % 4] for i, b in enumerate(data))
        with self.lock:
            self.sock.sendall(bytes([0x80 | op, 0x80 | len(data)]) + mask + body)

    def close(self) -> None:
        try:
            self.sock.close()
        except OSError:
            pass


def on_wsl() -> bool:
    try:
        return "microsoft" in Path("/proc/version").read_text(encoding="utf-8").lower()
    except OSError:
        return False


def chrome_args(chrome: str, profile: str, platform: str, wsl: bool = False) -> list[str]:
    argv = [
        chrome,
        "--headless=new",
        "--use-mock-keychain",
        "--remote-debugging-port=0",
        f"--user-data-dir={profile}",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-gpu",
        "--disable-extensions",
        "--disable-background-networking",
        "--disable-sync",
        "--hide-scrollbars",
        "--mute-audio",
        # why: pages are measured in several tabs at once; a background tab's timers are otherwise throttled
        "--disable-background-timer-throttling",
        "--disable-renderer-backgrounding",
        "--disable-backgrounding-occluded-windows",
        "about:blank",
    ]
    if platform.startswith("linux"):
        # why: Ubuntu 24.04 (CI, WSL) refuses Chrome's user-namespace sandbox; only the site under test loads
        argv.insert(1, "--no-sandbox")
    if wsl:
        # why: headless Chrome on WSL hangs its renderer in software raster on a 2D canvas (the home page title art)
        argv.insert(1, "--disable-software-rasterizer")
    return argv


STDERR_NAME = "chrome-stderr.log"
STDERR_LINES = 8


def start_failure(chrome: str, code: int | None, timeout: float, stderr: str) -> str:
    # why: a start that fails once in hundreds of CI runs needs to say whether Chrome exited or hung, and what it said
    how = f"exited with code {code}" if code is not None else f"was still running after {timeout:g} s"
    tail = [line for line in stderr.splitlines() if line.strip()][-STDERR_LINES:]
    said = "; stderr: " + " | ".join(tail) if tail else "; stderr: empty"
    return f"{chrome} did not open its DevTools port: it {how}{said}"


class Browser:
    def __init__(self, chrome: str | None = None, timeout: float = 30) -> None:
        self.chrome = chrome or find_chrome()
        try:
            port, path = self._launch(timeout)
        except CdpError as err:
            # why: 1 CI start in about 300 hung past the wait (PR #2267) with no cause found; the line logs each retry
            print(f"ux_cdp: Chrome start flake, trying once more: {err}", file=sys.stderr)
            port, path = self._launch(timeout)
        self.ws = WebSocket("127.0.0.1", int(port), path)
        self.next_id = 0
        self.replies: dict[int, dict[str, Any]] = {}
        self.abandoned: set[int] = set()
        self.events: dict[str, list[dict[str, Any]]] = {}
        self.cond = threading.Condition()
        self.dead: str | None = None
        self.reader = threading.Thread(target=self._read, daemon=True)
        self.reader.start()

    def _read(self) -> None:
        try:
            while True:
                msg = json.loads(self.ws.recv())
                with self.cond:
                    if "id" in msg:
                        if msg["id"] in self.abandoned:
                            self.abandoned.discard(msg["id"])
                        else:
                            self.replies[msg["id"]] = msg
                    else:
                        self.events.setdefault(msg.get("sessionId", ""), []).append(msg)
                    self.cond.notify_all()
        except (CdpError, OSError, ValueError) as err:
            with self.cond:
                self.dead = str(err) or type(err).__name__
                self.cond.notify_all()

    def send(self, method: str, params: dict[str, Any] | None = None, session: str = "", timeout: float = 60) -> Any:
        with self.cond:
            self.next_id += 1
            mid = self.next_id
        msg: dict[str, Any] = {"id": mid, "method": method, "params": params or {}}
        if session:
            msg["sessionId"] = session
        self.ws.send(json.dumps(msg))
        end = time.monotonic() + timeout
        with self.cond:
            while mid not in self.replies:
                if self.dead:
                    raise CdpError(f"{method}: {self.dead}")
                left = end - time.monotonic()
                if left <= 0:
                    # why: a reply that comes after the timeout is dropped by the reader, not kept for the whole run
                    self.abandoned.add(mid)
                    raise CdpError(f"{method}: no answer in {timeout:g} s")
                self.cond.wait(left)
            reply = self.replies.pop(mid)
        if "error" in reply:
            raise CdpError(f"{method}: {reply['error'].get('message', reply['error'])}")
        return reply.get("result", {})

    def mark(self, session: str) -> int:
        with self.cond:
            return len(self.events.get(session, []))

    def since(self, session: str, start: int = 0) -> list[dict[str, Any]]:
        with self.cond:
            return list(self.events.get(session, [])[start:])

    def wait_event(self, session: str, method: str, start: int, timeout: float) -> dict[str, Any] | None:
        end = time.monotonic() + timeout
        with self.cond:
            while True:
                for ev in self.events.get(session, [])[start:]:
                    if ev.get("method") == method:
                        return ev
                left = end - time.monotonic()
                if left <= 0 or self.dead:
                    return None
                self.cond.wait(left)

    def _launch(self, timeout: float) -> tuple[str, str]:
        self.profile = tempfile.mkdtemp(prefix="ux-chrome-")
        argv = chrome_args(self.chrome, self.profile, sys.platform, sys.platform.startswith("linux") and on_wsl())
        stderr_file = Path(self.profile) / STDERR_NAME
        with stderr_file.open("wb") as err:
            self.proc = subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=err)
        port_file = Path(self.profile) / "DevToolsActivePort"
        end = time.monotonic() + timeout
        while not port_file.is_file() or len(port_file.read_text().splitlines()) < 2:
            code = self.proc.poll()
            if code is not None or time.monotonic() > end:
                self._stop()
                said = stderr_file.read_text(errors="replace") if stderr_file.is_file() else ""
                shutil.rmtree(self.profile, ignore_errors=True)
                raise CdpError(start_failure(self.chrome, code, timeout, said))
            time.sleep(0.1)
        port, path = port_file.read_text().splitlines()[:2]
        return port, path

    def tab(self, width: int, mobile: bool, scripts: bool = True) -> Tab:
        return Tab(self, width, mobile, scripts)

    def close(self) -> None:
        if getattr(self, "ws", None) is not None:
            self.ws.close()
        self._stop()
        shutil.rmtree(self.profile, ignore_errors=True)

    def _stop(self) -> None:
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(10)

    def __enter__(self) -> Browser:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


def load_failure(url: str, timeout: float, parsed: bool, still_open: list[str]) -> str:
    # why: a host where a page never loads needs to say whether it parsed and what it was still fetching
    shown = ", ".join(still_open[:5]) + (f" and {len(still_open) - 5} more" if len(still_open) > 5 else "")
    state = "DOMContentLoaded fired" if parsed else "DOMContentLoaded never fired"
    return f"{url}: no load event in {timeout:g} s; {state}; {len(still_open)} open: {shown or 'none'}"


class Tab:
    def __init__(self, browser: Browser, width: int, mobile: bool, scripts: bool) -> None:
        self.b = browser
        self.target = browser.send("Target.createTarget", {"url": "about:blank"})["targetId"]
        self.session = browser.send("Target.attachToTarget", {"targetId": self.target, "flatten": True})["sessionId"]
        for domain in ("Page", "Network", "Runtime"):
            self.send(f"{domain}.enable")
        self.send("Page.addScriptToEvaluateOnNewDocument", {"source": VISITOR_INIT})
        self.send("Network.setCacheDisabled", {"cacheDisabled": True})
        self.send("Network.setBypassServiceWorker", {"bypass": True})
        height = MOBILE_HEIGHT if mobile else DESKTOP_HEIGHT
        metrics = {"width": width, "height": height, "deviceScaleFactor": 2 if mobile else 1, "mobile": mobile}
        self.send("Emulation.setDeviceMetricsOverride", metrics)
        self.send("Emulation.setFocusEmulationEnabled", {"enabled": True})
        if mobile:
            self.send("Emulation.setTouchEmulationEnabled", {"enabled": True, "maxTouchPoints": 5})
        if not scripts:
            self.send("Emulation.setScriptExecutionDisabled", {"value": True})
        self.start = 0
        self.held: list[str] = []

    def send(self, method: str, params: dict[str, Any] | None = None, timeout: float = 60) -> Any:
        return self.b.send(method, params, self.session, timeout)

    def goto(self, url: str, timeout: float = 45) -> None:
        self.start = self.b.mark(self.session)
        self.held = []
        done = self.send("Page.navigate", {"url": url}, timeout)
        if done.get("errorText"):
            raise CdpError(f"{url}: {done['errorText']}")
        if self.b.wait_event(self.session, "Page.loadEventFired", self.start, timeout) is not None:
            return
        # why: a request a host cannot finish holds load; a parsed page on a quiet network is measured, held listed
        parsed = self.b.wait_event(self.session, "Page.domContentEventFired", self.start, 0) is not None
        if parsed:
            held = self.quiet(QUIET_S, QUIET_MAX_S)
            if held is not None:
                self.held = held
                return
        raise CdpError(load_failure(url, timeout, parsed, self.open_requests()) + "; " + self.page_state())

    def page_state(self) -> str:
        # why: a page whose script never returns cannot answer; one that answers names how far it parsed
        expr = "document.readyState + ', ' + document.scripts.length + ' scripts, last ' + (document.scripts[document.scripts.length - 1] || {}).src"
        try:
            done = self.send("Runtime.evaluate", {"expression": expr, "returnByValue": True}, 5)
        except CdpError:
            return "the page did not answer in 5 s (its renderer is stuck)"
        return "page says " + str(done.get("result", {}).get("value"))

    def open_requests(self) -> list[str]:
        sent: dict[str, str] = {}
        for ev in self.network():
            p = ev.get("params", {})
            if ev.get("method") == "Network.requestWillBeSent":
                sent[p.get("requestId", "")] = p.get("request", {}).get("url", "")
            elif ev.get("method") in ("Network.loadingFinished", "Network.loadingFailed"):
                sent.pop(p.get("requestId", ""), None)
        return sorted(sent.values())

    def quiet(self, still_s: float, most_s: float) -> list[str] | None:
        # why: quiet is at most QUIET_OPEN requests open, the same ones, for still_s; None when not quiet by most_s
        end = time.monotonic() + most_s
        last: list[str] | None = None
        since = time.monotonic()
        while time.monotonic() < end:
            now = self.open_requests()
            if now != last:
                last, since = now, time.monotonic()
            elif len(now) <= QUIET_OPEN and time.monotonic() - since >= still_s:
                return now
            time.sleep(0.25)
        return None

    def eval(self, expr: str, wait: bool = False, timeout: float = 120) -> Any:
        params = {"expression": expr, "returnByValue": True, "awaitPromise": wait}
        done = self.send("Runtime.evaluate", params, timeout)
        if "exceptionDetails" in done:
            det = done["exceptionDetails"]
            text = (det.get("exception") or {}).get("description") or det.get("text")
            raise CdpError(f"page script failed: {text}")
        return done.get("result", {}).get("value")

    def network(self) -> list[dict[str, Any]]:
        return [ev for ev in self.b.since(self.session, self.start) if ev.get("method", "").startswith("Network.")]

    def close(self) -> None:
        try:
            self.b.send("Target.closeTarget", {"targetId": self.target}, timeout=10)
        except (CdpError, OSError):
            pass
        finally:
            # why: the browser lives for the whole run; a closed tab's events are read by nothing after this
            with self.b.cond:
                self.b.events.pop(self.session, None)


def transferred(events: list[dict[str, Any]]) -> int:
    done: dict[str, int] = {}
    partial: dict[str, int] = {}
    for ev in events:
        p = ev.get("params", {})
        rid = p.get("requestId", "")
        if ev.get("method") == "Network.loadingFinished":
            done[rid] = int(p.get("encodedDataLength", 0))
        elif ev.get("method") == "Network.dataReceived":
            partial[rid] = partial.get(rid, 0) + int(p.get("encodedDataLength", 0))
    return sum(done.get(rid, partial.get(rid, 0)) for rid in done.keys() | partial.keys())


def responses(events: list[dict[str, Any]]) -> list[tuple[str, int, str]]:
    out = []
    for ev in events:
        if ev.get("method") == "Network.responseReceived":
            p = ev["params"]
            out.append((p["response"].get("url", ""), int(p["response"].get("status", 0)), p.get("type", "")))
    return out
