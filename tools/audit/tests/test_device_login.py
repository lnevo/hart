from __future__ import annotations

import hashlib
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
APP = ROOT / "www/device-login"
ROUTER = """<?php
$path = parse_url($_SERVER['REQUEST_URI'], PHP_URL_PATH);
if ($path === '/_device_check') {
    $_SERVER['DEVICE_LOGIN_MODE'] = 'check';
    require '/srv/device-login/device.php';
    return true;
}
if (str_starts_with($path, '/device-login/')) {
    $_SERVER['REMOTE_USER'] = $_SERVER['HTTP_X_TEST_USER'] ?? '';
    $_SERVER['DEVICE_LOGIN_MODE'] = $_SERVER['HTTP_X_TEST_MODE'] ?? 'signin';
    require '/srv/device-login/device.php';
    return true;
}
return false;
"""
CONTAINER = f"hart-device-login-test-{os.getpid()}"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        return None


OPENER = urllib.request.build_opener(NoRedirect)


class DeviceLogin(unittest.TestCase):
    proc: subprocess.Popen[bytes]
    tmp: str
    base: str

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.mkdtemp(prefix="device-login-")
        data = Path(cls.tmp)
        os.chmod(data, 0o777)
        port = free_port()
        if shutil.which("php"):
            (data / "router.php").write_text(ROUTER.replace("/srv/device-login", str(APP)))
            cmd = ["php", "-S", f"127.0.0.1:{port}", str(data / "router.php")]
        elif (
            shutil.which("docker")
            and subprocess.run(["docker", "image", "inspect", "php:8.5-cli"], capture_output=True).returncode == 0
        ):
            (data / "router.php").write_text(ROUTER)
            cmd = ["docker", "run", "--rm", "--name", CONTAINER, "-p", f"127.0.0.1:{port}:8099",
                   "-v", f"{APP}:/srv/device-login:ro", "-v", f"{data}:/data", "-e", "HART_DEVICE_DATA=/data",
                   "php:8.5-cli", "php", "-S", "0.0.0.0:8099", "/data/router.php"]  # fmt: skip
        else:
            raise unittest.SkipTest("needs php or docker with php:8.5-cli")
        env = dict(os.environ, HART_DEVICE_DATA=str(data))
        cls.proc = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.base = f"http://127.0.0.1:{port}"
        for _ in range(100):
            try:
                OPENER.open(cls.base + "/_device_check", timeout=1)
                break
            except urllib.error.HTTPError:
                break
            except OSError:
                time.sleep(0.2)

    @classmethod
    def tearDownClass(cls) -> None:
        if shutil.which("docker"):
            subprocess.run(["docker", "rm", "-f", CONTAINER], capture_output=True)
        cls.proc.terminate()
        cls.proc.wait(timeout=10)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def call(self, path: str, *, cookie: str = "", user: str = "", form: dict | None = None,
             origin: str = "", extra: dict[str, str] | None = None) -> tuple[int, dict[str, str], str]:  # fmt: skip
        headers = {"Host": "www.example.test", **(extra or {})}
        if cookie:
            headers["Cookie"] = f"hart_device={cookie}"
        if user:
            headers["X-Test-User"] = user
        if origin:
            headers["Origin"] = origin
        body = urllib.parse.urlencode(form).encode() if form is not None else None
        req = urllib.request.Request(self.base + path, data=body, headers=headers)
        try:
            with OPENER.open(req, timeout=10) as r:
                return r.status, dict(r.headers), r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, dict(e.headers), e.read().decode()

    def sign_in(self, nxt: str = "/status/") -> tuple[str, str]:
        code, headers, _ = self.call(f"/device-login/?next={nxt}", user="owner")
        self.assertEqual(code, 303)
        m = re.match(r"hart_device=([0-9a-f]{64}); Max-Age=7776000; Path=/; Secure; HttpOnly; SameSite=Lax$",
                     headers.get("Set-Cookie", ""))  # fmt: skip
        self.assertIsNotNone(m, headers.get("Set-Cookie"))
        assert m
        return m.group(1), headers["Location"]

    def test_no_cookie_or_a_wrong_one_is_refused(self) -> None:
        self.assertEqual(self.call("/_device_check")[0], 401)
        self.assertEqual(self.call("/_device_check", cookie="0" * 64)[0], 401)
        self.assertEqual(self.call("/_device_check", cookie="not-a-token")[0], 401)

    def test_sign_in_then_the_cookie_passes(self) -> None:
        token, location = self.sign_in("/remote/admin/?x=1&y=2")
        self.assertEqual(location, "/remote/admin/?x=1&y=2")
        code, headers, _ = self.call("/_device_check", cookie=token)
        self.assertEqual(code, 204)
        self.assertNotIn("Set-Cookie", headers)

    def test_the_server_keeps_only_the_hash(self) -> None:
        token, _ = self.sign_in()
        with sqlite3.connect(Path(self.tmp) / "devices.sqlite") as db:
            hashes = [r[0] for r in db.execute("SELECT token_hash FROM devices")]
        self.assertNotIn(token, hashes)
        self.assertIn(hashlib.sha256(token.encode()).hexdigest(), hashes)

    def test_a_day_old_device_is_renewed(self) -> None:
        token, _ = self.sign_in()
        with sqlite3.connect(Path(self.tmp) / "devices.sqlite") as db:
            db.execute("UPDATE devices SET renewed = renewed - 90000, expires = expires - 90000 WHERE token_hash = ?",
                       (hashlib.sha256(token.encode()).hexdigest(),))  # fmt: skip
        code, headers, _ = self.call("/_device_check", cookie=token)
        self.assertEqual(code, 204)
        self.assertIn(f"hart_device={token}; Max-Age=7776000", headers.get("Set-Cookie", ""))

    def test_an_expired_device_is_refused(self) -> None:
        token, _ = self.sign_in()
        with sqlite3.connect(Path(self.tmp) / "devices.sqlite") as db:
            db.execute("UPDATE devices SET expires = 1 WHERE token_hash = ?",
                       (hashlib.sha256(token.encode()).hexdigest(),))  # fmt: skip
        self.assertEqual(self.call("/_device_check", cookie=token)[0], 401)

    def test_next_outside_the_three_areas_goes_to_status(self) -> None:
        for nxt in ("https://evil.test/", "//evil.test/status/", "/status/../x", "/index.html", "/status/a\\b"):
            _, location = self.sign_in(nxt)
            self.assertEqual(location, "/status/", nxt)

    def test_without_the_password_check_nothing_is_minted(self) -> None:
        code, headers, _ = self.call("/device-login/?next=/status/")
        self.assertEqual(code, 403)
        self.assertNotIn("Set-Cookie", headers)

    def test_without_the_signin_mode_nothing_is_minted(self) -> None:
        code, headers, _ = self.call("/device-login/?next=/status/", user="owner", extra={"X-Test-Mode": ""})
        self.assertEqual(code, 403)
        self.assertNotIn("Set-Cookie", headers)

    def test_a_sign_in_started_by_another_site_is_refused(self) -> None:
        for extra in ({"Sec-Fetch-Site": "cross-site"}, {"Sec-Fetch-Site": "same-site", "Sec-Fetch-Dest": "image"}):
            code, headers, _ = self.call("/device-login/?next=/status/", user="owner", extra=extra)
            self.assertEqual(code, 403, extra)
            self.assertNotIn("Set-Cookie", headers)

    def test_a_background_fetch_of_this_site_signs_in(self) -> None:
        extra = {"Sec-Fetch-Site": "same-origin", "Sec-Fetch-Dest": "empty"}
        code, headers, _ = self.call("/device-login/?next=/status/data/work.json", user="owner", extra=extra)
        self.assertEqual(code, 303)
        self.assertEqual(headers["Location"], "/status/data/work.json")
        self.assertIn("hart_device=", headers.get("Set-Cookie", ""))

    def test_a_year_after_sign_in_the_password_is_asked_again(self) -> None:
        token, _ = self.sign_in()
        with sqlite3.connect(Path(self.tmp) / "devices.sqlite") as db:
            db.execute("UPDATE devices SET created = created - 366 * 86400 WHERE token_hash = ?",
                       (hashlib.sha256(token.encode()).hexdigest(),))  # fmt: skip
        self.assertEqual(self.call("/_device_check", cookie=token)[0], 401)

    def test_sign_out_without_an_origin_is_refused(self) -> None:
        a, _ = self.sign_in()
        code, _, _ = self.call("/device-login/signout", cookie=a, user="owner", form={"scope": "all"})
        self.assertEqual(code, 403)
        self.assertEqual(self.call("/_device_check", cookie=a)[0], 204)

    def test_sign_out_this_device(self) -> None:
        mine, _ = self.sign_in()
        other, _ = self.sign_in()
        code, headers, body = self.call(
            "/device-login/signout",
            cookie=mine,
            user="owner",
            form={"scope": "this"},
            origin="https://www.example.test",
        )
        self.assertEqual(code, 200)
        self.assertIn("hart_device=; Max-Age=0", headers.get("Set-Cookie", ""))
        self.assertIn("This device is signed out.", body)
        self.assertEqual(self.call("/_device_check", cookie=mine)[0], 401)
        self.assertEqual(self.call("/_device_check", cookie=other)[0], 204)

    def test_sign_out_all_devices(self) -> None:
        a, _ = self.sign_in()
        b, _ = self.sign_in()
        code, _, _ = self.call(
            "/device-login/signout", cookie=a, user="owner", form={"scope": "all"}, origin="https://www.example.test"
        )
        self.assertEqual(code, 200)
        self.assertEqual(self.call("/_device_check", cookie=a)[0], 401)
        self.assertEqual(self.call("/_device_check", cookie=b)[0], 401)

    def test_sign_out_from_another_site_is_refused(self) -> None:
        a, _ = self.sign_in()
        code, _, _ = self.call("/device-login/signout", cookie=a, user="owner", form={"scope": "all"},
                               origin="https://evil.test")  # fmt: skip
        self.assertEqual(code, 403)
        self.assertEqual(self.call("/_device_check", cookie=a)[0], 204)

    def test_devices_page(self) -> None:
        a, _ = self.sign_in()
        code, _, body = self.call("/device-login/devices", cookie=a, user="owner")
        self.assertEqual(code, 200)
        self.assertIn("This device is remembered.", body)
        self.assertIn("Sign out all devices", body)


if __name__ == "__main__":
    unittest.main()
