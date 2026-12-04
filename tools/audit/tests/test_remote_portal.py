"""Remote invite portal API, www/remote/api.php, under PHP (wiki/projects/remote-dispatch.md)."""
from __future__ import annotations

import base64
import hashlib
import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

ROOT = Path(__file__).resolve().parents[3]
REMOTE = ROOT / "www/remote"
AGENT_TOKEN = "agent-token-for-tests-0123456789abcdef"
ROUTER = """<?php
$path = parse_url($_SERVER['REQUEST_URI'], PHP_URL_PATH);
if (str_starts_with($path, '/remote/admin/api/')) {
    $_SERVER['HART_REMOTE_ADMIN'] = '1';
    $_SERVER['REMOTE_USER'] = $_SERVER['HTTP_X_TEST_USER'] ?? '';
}
if (str_starts_with($path, '/remote/api/') || str_starts_with($path, '/remote/admin/api/')) {
    require '/srv/remote/api.php';
    return true;
}
return false;
"""


CONTAINER = f"hart-remote-portal-test-{os.getpid()}"


def php_command(data: Path, port: int) -> list[str] | None:
    if shutil.which("php"):
        return ["php", "-S", f"127.0.0.1:{port}", str(data / "router.php")]
    if shutil.which("docker") and subprocess.run(["docker", "image", "inspect", "php:8.5-cli"],
                                                 capture_output=True).returncode == 0:
        return ["docker", "run", "--rm", "--name", CONTAINER, "-p", f"127.0.0.1:{port}:8099", "-v", f"{REMOTE}:/srv/remote:ro",
                "-v", f"{data}:/data", "-e", "HART_REMOTE_DATA=/data", "php:8.5-cli",
                "php", "-S", "0.0.0.0:8099", "/data/router.php"]
    return None


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical(invite: dict) -> bytes:
    return json.dumps(invite, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


class Portal(unittest.TestCase):
    proc: subprocess.Popen
    base: str
    admin_key: Ed25519PrivateKey

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.mkdtemp(prefix="remote-portal-")
        data = Path(cls.tmp)
        os.chmod(data, 0o777)
        cls.admin_key = Ed25519PrivateKey.generate()
        pub = cls.admin_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        (data / "config.php").write_text(
            "<?php return ['agent_token_sha256' => '%s', 'admin_public_key' => '%s'];\n"
            % (hashlib.sha256(AGENT_TOKEN.encode()).hexdigest(), base64.b64encode(pub).decode()))
        router = ROUTER if not shutil.which("php") else ROUTER.replace("/srv/remote", str(REMOTE))
        (data / "router.php").write_text(router)
        port = free_port()
        cmd = php_command(data, port)
        if cmd is None:
            raise unittest.SkipTest("needs php or docker with php:8.5-cli")
        env = dict(os.environ, HART_REMOTE_DATA=str(data))
        cls.proc = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.base = f"http://127.0.0.1:{port}"
        for _ in range(100):
            try:
                urllib.request.urlopen(cls.base + "/remote/api/none", timeout=1)
            except urllib.error.HTTPError:
                return
            except OSError:
                time.sleep(0.1)
        cls.proc.kill()
        raise RuntimeError("php server did not start")

    @classmethod
    def tearDownClass(cls) -> None:
        if not shutil.which("php"):
            subprocess.run(["docker", "rm", "-f", CONTAINER], capture_output=True)
        cls.proc.terminate()
        cls.proc.wait(timeout=10)
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def call(self, method: str, path: str, body: dict | None = None, headers: dict | None = None) -> tuple[int, object]:
        req = urllib.request.Request(self.base + path, method=method, headers=headers or {},
                                     data=json.dumps(body).encode() if body is not None else None)
        if body is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=5) as res:
                return res.status, json.loads(res.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def invite(self, **over: object) -> dict:
        now = datetime.now(timezone.utc)
        inv = {"v": 1, "invite_id": "inv_" + base64.urlsafe_b64encode(os.urandom(18)).decode().rstrip("="),
               "name": "Bob Smith", "email": "bob@example.com", "job": "dispatcher",
               "session_date": (now + timedelta(days=7)).strftime("%Y-%m-%d"),
               "invite_expires": iso(now + timedelta(hours=48)), "created": iso(now)}
        inv.update(over)
        return inv

    def make(self, inv: dict, sig: bytes | None = None) -> tuple[int, object]:
        sig = sig if sig is not None else self.admin_key.sign(canonical(inv))
        return self.call("POST", "/remote/admin/api/invites", {"invite": inv, "invite_sig": base64.b64encode(sig).decode()},
                         {"X-Test-User": "owner"})

    def agent(self, method: str, path: str, body: dict | None = None, token: str = AGENT_TOKEN) -> tuple[int, object]:
        return self.call(method, "/remote/api/wg/v1" + path, body, {"Authorization": "Bearer " + token})

    def test_whole_flow_to_an_active_key(self) -> None:
        inv = self.invite()
        self.assertEqual(self.make(inv)[0], 200)
        code, view = self.call("GET", f"/remote/api/guest/invite/{inv['invite_id']}")
        self.assertEqual((code, view["name"], view["state"]), (200, "Bob Smith", "open"))
        self.assertNotIn("email", view)
        key = base64.b64encode(os.urandom(32)).decode()
        claim = base64.b64encode(os.urandom(32)).decode()
        code, _ = self.call("POST", f"/remote/api/guest/invite/{inv['invite_id']}/key", {"public_key": key, "claim": claim})
        self.assertEqual(code, 200)
        code, pending = self.agent("GET", "/requests?status=pending")
        mine = [r for r in pending if r["invite"]["invite_id"] == inv["invite_id"]]
        self.assertEqual(len(mine), 1)
        req = mine[0]
        self.assertEqual(req["public_key"], key)
        self.admin_key.public_key().verify(base64.b64decode(req["invite_sig"]), canonical(req["invite"]))
        result = {"status": "active", "address": "10.99.0.17", "server_public_key": key, "endpoint": "example:51820",
                  "allowed_ips": "10.99.0.150/32", "persistent_keepalive": 25, "expires": inv["session_date"],
                  "layout_address": "10.99.0.150", "mumble_port": 64738, "mumble_password": "pw"}
        self.assertEqual(self.agent("POST", f"/requests/{req['request_id']}/result", result)[0], 200)
        self.assertEqual(self.agent("POST", f"/requests/{req['request_id']}/result", result)[0], 200)
        self.assertEqual(self.agent("POST", f"/requests/{req['request_id']}/result", {"status": "rejected"})[0], 409)
        code, got = self.call("GET", f"/remote/api/guest/invite/{inv['invite_id']}/result", headers={"X-Claim": claim})
        self.assertEqual((code, got["status"], got["result"]["mumble_password"]), (200, "active", "pw"))
        code, _ = self.call("GET", f"/remote/api/guest/invite/{inv['invite_id']}/result", headers={"X-Claim": "wrong"})
        self.assertEqual(code, 403)
        self.assertEqual(self.agent("POST", f"/invites/{inv['invite_id']}/state", {"status": "expired"})[0], 200)
        _, listing = self.call("GET", "/remote/admin/api/invites", headers={"X-Test-User": "owner"})
        row = [i for i in listing["invites"] if i["invite_id"] == inv["invite_id"]][0]
        self.assertEqual((row["state"], row["request"], row["address"]), ("expired", "active", "10.99.0.17"))
        self.assertNotIn("mumble_password", json.dumps(listing))

    def test_an_invite_works_once(self) -> None:
        inv = self.invite()
        self.make(inv)
        body = {"public_key": base64.b64encode(os.urandom(32)).decode(), "claim": "c" * 40}
        self.assertEqual(self.call("POST", f"/remote/api/guest/invite/{inv['invite_id']}/key", body)[0], 200)
        self.assertEqual(self.call("POST", f"/remote/api/guest/invite/{inv['invite_id']}/key", body)[0], 409)

    def test_an_expired_or_cancelled_link_takes_no_key(self) -> None:
        now = datetime.now(timezone.utc)
        old = self.invite(created=iso(now - timedelta(hours=3)), invite_expires=iso(now - timedelta(hours=1)))
        self.make(old)
        body = {"public_key": base64.b64encode(os.urandom(32)).decode(), "claim": "c" * 40}
        self.assertEqual(self.call("POST", f"/remote/api/guest/invite/{old['invite_id']}/key", body)[0], 410)
        inv = self.invite()
        self.make(inv)
        self.assertEqual(self.call("POST", f"/remote/admin/api/invites/{inv['invite_id']}/cancel", {},
                                   {"X-Test-User": "owner"})[0], 200)
        self.assertEqual(self.call("POST", f"/remote/api/guest/invite/{inv['invite_id']}/key", body)[0], 409)

    def test_admin_needs_the_web_login_and_a_good_signature(self) -> None:
        inv = self.invite()
        sig = base64.b64encode(self.admin_key.sign(canonical(inv))).decode()
        code, _ = self.call("POST", "/remote/admin/api/invites", {"invite": inv, "invite_sig": sig})
        self.assertEqual(code, 403)
        other = Ed25519PrivateKey.generate()
        self.assertEqual(self.make(inv, other.sign(canonical(inv)))[0], 400)
        self.assertEqual(self.make(self.invite(invite_expires=iso(datetime.now(timezone.utc) + timedelta(hours=72))))[0], 400)
        self.assertEqual(self.make(self.invite(name="<script>"))[0], 400)

    def test_agent_endpoints_need_the_token(self) -> None:
        self.assertEqual(self.agent("GET", "/requests?status=pending", token="wrong")[0], 401)
        self.assertEqual(self.call("GET", "/remote/api/wg/v1/requests")[0], 401)

    def test_a_bad_public_key_is_refused(self) -> None:
        inv = self.invite()
        self.make(inv)
        code, _ = self.call("POST", f"/remote/api/guest/invite/{inv['invite_id']}/key", {"public_key": "abc", "claim": "c" * 40})
        self.assertEqual(code, 400)


if __name__ == "__main__":
    unittest.main()
