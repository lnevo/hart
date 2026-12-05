"""Remote invite portal API, www/remote/api.php, under PHP (wiki/projects/remote-dispatch.md)."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

try:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    HAVE_CRYPTO = True
except ImportError:
    HAVE_CRYPTO = False

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
REMOTE = ROOT / "www/remote"
AGENT_TOKEN = "agent-token-for-tests-0123456789abcdef"
ROUTER = """<?php
if (str_starts_with(parse_url($_SERVER['REQUEST_URI'], PHP_URL_PATH), '/remote/api/')) {
    require '/srv/remote/api.php';
    return true;
}
return false;
"""


CONTAINER = f"hart-remote-portal-test-{os.getpid()}"


def php_command(data: Path, port: int) -> list[str] | None:
    if shutil.which("php"):
        return ["php", "-S", f"127.0.0.1:{port}", str(data / "router.php")]
    if (
        shutil.which("docker")
        and subprocess.run(["docker", "image", "inspect", "php:8.5-cli"], capture_output=True).returncode == 0
    ):
        return [
            "docker",
            "run",
            "--rm",
            "--name",
            CONTAINER,
            "-p",
            f"127.0.0.1:{port}:8099",
            "-v",
            f"{REMOTE}:/srv/remote:ro",
            "-v",
            f"{data}:/data",
            "-e",
            "HART_REMOTE_DATA=/data",
            "php:8.5-cli",
            "php",
            "-S",
            "0.0.0.0:8099",
            "/data/router.php",
        ]
    return None


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def iso(t: datetime) -> str:
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical(invite: dict) -> bytes:
    return json.dumps(invite, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


class JobList(unittest.TestCase):
    def test_every_job_fits_the_api_and_the_page(self) -> None:
        jobs = json.loads((REMOTE / "jobs.json").read_text())
        ids = [j["id"] for j in jobs]
        self.assertTrue(ids)
        self.assertEqual(len(ids), len(set(ids)))
        for job in jobs:
            self.assertRegex(job["id"], r"^[a-z][a-z0-9-]{0,19}$")
            self.assertTrue(job["label"].strip())
        tagged = set(re.findall(r'data-job="([^"]+)"', (REMOTE / "index.html").read_text()))
        self.assertLessEqual(tagged, set(ids))
        self.assertIn("^[a-z][a-z0-9-]{0,19}$", (REMOTE / "api.php").read_text())


class Portal(unittest.TestCase):
    proc: subprocess.Popen[bytes]
    tmp: str
    base: str
    admin_key: Ed25519PrivateKey

    @classmethod
    def setUpClass(cls) -> None:
        if not HAVE_CRYPTO:
            raise unittest.SkipTest("needs the cryptography package")
        cls.tmp = tempfile.mkdtemp(prefix="remote-portal-")
        data = Path(cls.tmp)
        os.chmod(data, 0o777)
        cls.admin_key = Ed25519PrivateKey.generate()
        pub = cls.admin_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
        (data / "config.php").write_text(
            "<?php return ['agent_token_sha256' => '%s', 'admin_public_key' => '%s'];\n"
            % (hashlib.sha256(AGENT_TOKEN.encode()).hexdigest(), base64.b64encode(pub).decode())
        )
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

    def call(self, method: str, path: str, body: dict | None = None, headers: dict | None = None) -> tuple[int, Any]:
        req = urllib.request.Request(
            self.base + path,
            method=method,
            headers=headers or {},
            data=json.dumps(body).encode() if body is not None else None,
        )
        if body is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=5) as res:
                return res.status, json.loads(res.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def invite(self, **over: object) -> dict:
        now = datetime.now(timezone.utc)
        inv = {
            "v": 1,
            "invite_id": "inv_" + base64.urlsafe_b64encode(os.urandom(18)).decode().rstrip("="),
            "name": "Bob Smith",
            "email": "bob@example.com",
            "job": "remote-dispatcher",
            "session_date": (now + timedelta(days=7)).strftime("%Y-%m-%d"),
            "invite_expires": iso(now + timedelta(hours=48)),
            "created": iso(now),
        }
        inv.update(over)
        return inv

    def admin(
        self,
        method: str,
        path: str,
        body: dict | None = None,
        key: Ed25519PrivateKey | None = None,
        when: int | None = None,
    ) -> tuple[int, Any]:
        text = json.dumps(body) if body is not None else ""
        stamp = str(when if when is not None else int(time.time()))
        nonce = base64.urlsafe_b64encode(os.urandom(16)).decode().rstrip("=")
        msg = f"{method}\n{path}\n{stamp}\n{nonce}\n{hashlib.sha256(text.encode()).hexdigest()}".encode()
        sig = base64.b64encode((key or self.admin_key).sign(msg)).decode()
        req = urllib.request.Request(
            self.base + "/remote" + path,
            method=method,
            data=text.encode() if body is not None else None,
            headers={
                "X-Admin-Time": stamp,
                "X-Admin-Nonce": nonce,
                "X-Admin-Sig": sig,
                "Content-Type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as res:
                return res.status, json.loads(res.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def make(self, inv: dict, sig: bytes | None = None) -> tuple[int, Any]:
        sig = sig if sig is not None else self.admin_key.sign(canonical(inv))
        return self.admin("POST", "/api/admin/invites", {"invite": inv, "invite_sig": base64.b64encode(sig).decode()})

    def agent(self, method: str, path: str, body: dict | None = None, token: str = AGENT_TOKEN) -> tuple[int, Any]:
        return self.call(method, "/remote/api/wg/v1" + path, body, {"Authorization": "Bearer " + token})

    def test_whole_flow_to_an_active_key(self) -> None:
        inv = self.invite()
        self.assertEqual(self.make(inv)[0], 200)
        code, view = self.call("GET", f"/remote/api/guest/invite/{inv['invite_id']}")
        self.assertEqual((code, view["name"], view["state"]), (200, "Bob Smith", "open"))
        self.assertNotIn("email", view)
        key = base64.b64encode(os.urandom(32)).decode()
        claim = base64.b64encode(os.urandom(32)).decode()
        code, _ = self.call(
            "POST", f"/remote/api/guest/invite/{inv['invite_id']}/key", {"public_key": key, "claim": claim}
        )
        self.assertEqual(code, 200)
        code, pending = self.agent("GET", "/requests?status=pending")
        mine = [r for r in pending if r["invite"]["invite_id"] == inv["invite_id"]]
        self.assertEqual(len(mine), 1)
        req = mine[0]
        self.assertEqual(req["public_key"], key)
        self.admin_key.public_key().verify(base64.b64decode(req["invite_sig"]), canonical(req["invite"]))
        result = {
            "status": "active",
            "address": "10.99.0.17",
            "server_public_key": key,
            "endpoint": "example:51820",
            "allowed_ips": "10.99.0.150/32",
            "persistent_keepalive": 25,
            "expires": inv["session_date"],
            "layout_address": "10.99.0.150",
            "mumble_port": 64738,
            "mumble_password": "pw",
        }
        self.assertEqual(self.agent("POST", f"/requests/{req['request_id']}/result", result)[0], 200)
        self.assertEqual(self.agent("POST", f"/requests/{req['request_id']}/result", result)[0], 200)
        self.assertEqual(self.agent("POST", f"/requests/{req['request_id']}/result", {"status": "rejected"})[0], 409)
        self.assertEqual(self.agent("POST", "/requests/req_none/result", {"status": "active", "address": "x"})[0], 400)
        code, got = self.call("GET", f"/remote/api/guest/invite/{inv['invite_id']}/result", headers={"X-Claim": claim})
        self.assertEqual((code, got["status"], got["result"]["mumble_password"]), (200, "active", "pw"))
        code, _ = self.call("GET", f"/remote/api/guest/invite/{inv['invite_id']}/result", headers={"X-Claim": "wrong"})
        self.assertEqual(code, 403)
        self.assertEqual(self.agent("POST", f"/invites/{inv['invite_id']}/state", {"status": "expired"})[0], 200)
        _, listing = self.admin("GET", "/api/admin/invites")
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
        self.assertEqual(self.admin("POST", f"/api/admin/invites/{inv['invite_id']}/cancel", {})[0], 200)
        self.assertEqual(self.call("POST", f"/remote/api/guest/invite/{inv['invite_id']}/key", body)[0], 409)

    def test_admin_requests_need_the_admin_key_fresh_and_once(self) -> None:
        inv = self.invite()
        sig = base64.b64encode(self.admin_key.sign(canonical(inv))).decode()
        self.assertEqual(self.call("POST", "/remote/api/admin/invites", {"invite": inv, "invite_sig": sig})[0], 403)
        other = Ed25519PrivateKey.generate()
        self.assertEqual(self.admin("GET", "/api/admin/invites", key=other)[0], 403)
        self.assertEqual(self.admin("GET", "/api/admin/invites", when=int(time.time()) - 3600)[0], 403)
        self.assertEqual(self.make(inv, other.sign(canonical(inv)))[0], 400)
        stamp, nonce = str(int(time.time())), "replay-test-nonce-0001"
        msg = f"GET\n/api/admin/invites\n{stamp}\n{nonce}\n{hashlib.sha256(b'').hexdigest()}".encode()
        headers = {
            "X-Admin-Time": stamp,
            "X-Admin-Nonce": nonce,
            "X-Admin-Sig": base64.b64encode(self.admin_key.sign(msg)).decode(),
        }
        self.assertEqual(self.call("GET", "/remote/api/admin/invites", headers=headers)[0], 200)
        self.assertEqual(self.call("GET", "/remote/api/admin/invites", headers=headers)[0], 403)
        self.assertEqual(
            self.make(self.invite(invite_expires=iso(datetime.now(timezone.utc) + timedelta(hours=72))))[0], 400
        )
        self.assertEqual(self.make(self.invite(name="<script>"))[0], 400)
        self.assertEqual(self.make(self.invite(job="dispatcher"))[0], 400)

    def test_agent_endpoints_need_the_token(self) -> None:
        self.assertEqual(self.agent("GET", "/requests?status=pending", token="wrong")[0], 401)
        self.assertEqual(self.call("GET", "/remote/api/wg/v1/requests")[0], 401)

    def test_a_bad_public_key_is_refused(self) -> None:
        inv = self.invite()
        self.make(inv)
        code, _ = self.call(
            "POST", f"/remote/api/guest/invite/{inv['invite_id']}/key", {"public_key": "abc", "claim": "c" * 40}
        )
        self.assertEqual(code, 400)


if __name__ == "__main__":
    unittest.main()
