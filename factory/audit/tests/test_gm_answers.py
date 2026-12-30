from __future__ import annotations

import hashlib
import hmac
import http.client
import io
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
from contextlib import redirect_stderr
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
hartlib.root.use("factory/agent")
hartlib.root.use("factory/status")
hartlib.root.use("factory/repo")
import decisions  # noqa: E402
import decisions_feed  # noqa: E402

WWW = ROOT / "www"
FEED_SEED = "ab" * 32
TZ = timezone(timedelta(hours=-5))
WAITING = [{"id": "D1218-aaaa", "options": ["Yes", "No", "Later"]}, {"id": "D1218-bbbb", "options": ["One", "Two"]}]


def sign(since: str, t: int, seed: str = FEED_SEED) -> str:
    return hmac.new(seed.encode(), f"feed\n{since}\n{t}".encode(), hashlib.sha256).hexdigest()


class Signature(unittest.TestCase):
    def test_python_signs_the_text_the_feed_checks(self) -> None:
        self.assertEqual(decisions_feed.feed_signature(FEED_SEED, 7, 1_800_000_000), sign("7", 1_800_000_000))

    def test_php_checks_the_same_text_and_window(self) -> None:
        lib = (WWW / "admin/api/decisions_lib.php").read_text()
        self.assertIn('"feed\\n$since\\n$t"', lib)
        self.assertIn("const FEED_WINDOW_S = 300;", lib)


CONTAINER = f"hart-gm-answers-test-{os.getpid()}"


def php_server(site: Path, port: int) -> list[str] | None:
    if shutil.which("php"):
        return ["php", "-S", f"127.0.0.1:{port}", "-t", str(site)]
    if (
        shutil.which("docker")
        and subprocess.run(["docker", "image", "inspect", "php:8.5-cli"], capture_output=True).returncode == 0
    ):
        mount = str(site.parent)
        return [
            "docker", "run", "--rm", "--name", CONTAINER, "-p", f"127.0.0.1:{port}:8099", "-v", f"{mount}:/srv",
            "php:8.5-cli", "php", "-S", "0.0.0.0:8099", "-t", "/srv/public_html",
        ]  # fmt: skip
    return None


class Php(unittest.TestCase):
    proc: subprocess.Popen[bytes]
    tmp: Path
    private: Path
    base: str

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = Path(tempfile.mkdtemp(prefix="gm-answers-"))
        site = cls.tmp / "public_html"
        for rel in ("admin/api", "admin-feed", "status/data"):
            (site / rel).mkdir(parents=True)
        shutil.copy(WWW / "admin/api/decisions.php", site / "admin/api")
        shutil.copy(WWW / "admin/api/decisions_lib.php", site / "admin/api")
        shutil.copy(WWW / "admin-feed/decisions.php", site / "admin-feed")
        (site / "status/data/summary.json").write_text(json.dumps({"decisions": WAITING}))
        cls.private = cls.tmp / "private" / "decisions"
        cls.private.mkdir(parents=True)
        (cls.private / "config.php").write_text(f"<?php return ['feed_secret' => '{FEED_SEED}'];\n")
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            port = s.getsockname()[1]
        env = {k: v for k, v in os.environ.items() if not k.startswith("HART_DECISIONS")}
        cmd = php_server(site, port)
        if cmd is None:
            shutil.rmtree(cls.tmp, ignore_errors=True)
            raise unittest.SkipTest("needs php or docker with php:8.5-cli")
        cls.proc = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        cls.base = f"127.0.0.1:{port}"
        for _ in range(100):
            try:
                urllib.request.urlopen(f"http://{cls.base}/admin-feed/decisions.php", timeout=1)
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

    def setUp(self) -> None:
        (self.private / "answers.jsonl").write_text("")

    def call(self, method: str, path: str, body: object = None, headers: dict | None = None) -> tuple[int, bytes]:
        data = body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(f"http://{self.base}{path}", method=method, headers=headers or {}, data=data)
        try:
            with urllib.request.urlopen(req, timeout=5) as res:
                return res.status, res.read()
        except urllib.error.HTTPError as e:
            return e.code, e.read()

    def post(self, body: object, **over: str | None) -> tuple[int, dict]:
        headers = {
            "X-Requested-With": "hart",
            "Origin": f"http://{self.base}",
            "X-Admin-User": "owner",
            "X-Admin-Email": "owner@example.test",
            "X-Admin-Groups": "admins",
        }
        for k, v in over.items():
            key = k.replace("_", "-")
            if v is None:
                headers.pop(key, None)
            else:
                headers[key] = v
        status, raw = self.call("POST", "/admin/api/decisions.php", body, headers)
        return status, json.loads(raw or b"{}")

    def feed(
        self, since: str = "0", t: int | None = None, sig: str | None = None, method: str = "GET"
    ) -> tuple[int, bytes]:
        t = int(time.time()) if t is None else t
        sig = sign(since, t) if sig is None else sig
        return self.call(method, f"/admin-feed/decisions.php?since={since}&t={t}&sig={sig}")

    def lines(self) -> list[dict]:
        text = (self.private / "answers.jsonl").read_text()
        return [json.loads(x) for x in text.splitlines()]

    def test_post_appends_a_line_with_user_and_seq(self) -> None:
        status, body = self.post({"id": "D1218-aaaa", "pick": "b", "note": " why \n"})
        self.assertEqual((status, body["ok"], body["seq"]), (200, True, 1))
        [line] = self.lines()
        self.assertEqual((line["id"], line["pick"], line["note"], line["seq"]), ("D1218-aaaa", "B", "why", 1))
        self.assertIn("owner", line["user"])
        self.assertRegex(line["at"], r"^\d{4}-\d\d-\d\dT")

    def test_an_edit_is_a_later_line_and_the_feed_gives_both(self) -> None:
        self.post({"id": "D1218-aaaa", "pick": "A"})
        self.post({"id": "D1218-aaaa", "pick": "C"})
        self.assertEqual([x["pick"] for x in self.lines()], ["A", "C"])
        status, raw = self.feed("0")
        self.assertEqual(status, 200)
        got = json.loads(raw)["lines"]
        self.assertEqual([x["seq"] for x in got], [1, 2])
        self.assertEqual(json.loads(raw)["max_seq"], 2)
        self.assertNotIn("user", got[0])
        # why: the reader takes the latest line per id
        self.assertEqual({x["id"]: x["pick"] for x in got}, {"D1218-aaaa": "C"})

    def test_the_feed_keeps_the_user_on_a_ticket_only(self) -> None:
        self.post({"id": "D1218-aaaa", "pick": "A"})
        self.post({"type": "ticket", "id": "T1218-0a1b2c", "text": "one"})
        self.post({"type": "ticket", "id": "T1218-0a1b2d", "text": "two"})
        got = json.loads(self.feed("0")[1])["lines"]
        self.assertEqual([x["id"] for x in got], ["D1218-aaaa", "T1218-0a1b2c", "T1218-0a1b2d"])
        self.assertNotIn("user", got[0])
        self.assertIn("owner", got[1]["user"])
        self.assertIn("owner", got[2]["user"])

    def test_a_note_alone_is_a_comment_and_a_ticket_is_its_own_line(self) -> None:
        status, body = self.post({"id": "D1218-aaaa", "note": "think about X " * 80})
        self.assertEqual((status, body["pick"]), (200, ""))
        self.assertEqual(len(self.lines()[0]["note"]), 1000)
        self.assertEqual(self.post({"id": "D1218-aaaa"})[0], 400)
        self.assertEqual(self.post({"id": "D1218-aaaa", "pick": "Z", "note": "n"})[0], 400)
        status, body = self.post({"type": "ticket", "id": "T1218-0a1b2c", "text": "Please look at the east yard"})
        self.assertEqual((status, body["ok"]), (200, True))
        self.assertEqual(self.lines()[-1]["type"], "ticket")
        self.assertEqual(self.post({"type": "ticket", "id": "T1218-0a1b2c", "text": " "})[0], 400)
        self.assertEqual(self.post({"type": "ticket", "id": "D1218-aaaa", "text": "x"})[0], 400)
        self.assertEqual(self.post({"type": "other", "id": "D1218-aaaa", "pick": "A"})[0], 400)
        self.assertEqual(
            self.post({"type": "ticket", "id": "T1218-0a1b2c", "text": "x"}, X_Requested_With=None)[0], 403
        )
        self.assertEqual(
            self.post({"type": "ticket", "id": "T1218-0a1b2c", "text": "x"}, X_Admin_Groups="guests")[0], 403
        )
        # why: a body over 16k is refused
        self.assertEqual(self.post({"type": "ticket", "id": "T1218-0a1b2c", "text": "x" * 17000})[0], 400)

    def test_refusals(self) -> None:
        ok = {"id": "D1218-aaaa", "pick": "A"}
        self.assertEqual(self.post(ok, X_Requested_With=None)[0], 403)
        self.assertEqual(self.post(ok, Origin="http://elsewhere.example")[0], 403)
        self.assertEqual(self.post(ok, Origin=None)[0], 403)
        self.assertEqual(self.post(ok, X_Admin_User=None)[0], 401)
        self.assertEqual(self.post(ok, X_Admin_Groups="guests")[0], 403)
        self.assertEqual(self.post({"id": "D1218-zzzz", "pick": "A"})[0], 400)
        self.assertEqual(self.post({"id": "D1218-cccc", "pick": "A"})[0], 404)
        self.assertEqual(self.post({"id": "D1218-bbbb", "pick": "C"})[0], 400)
        self.assertEqual(self.post({"id": "D1218-bbbb", "pick": "AB"})[0], 400)
        self.assertEqual(self.post(b"not json")[0], 400)
        self.assertEqual(self.call("GET", "/admin/api/decisions.php")[0], 403)
        self.assertEqual(self.call("PUT", "/admin/api/decisions.php")[0], 405)
        self.assertEqual((self.private / "answers.jsonl").read_text(), "")

    def history(self, **over: str) -> tuple[int, dict]:
        headers = {"X-Requested-With": "hart", "X-Admin-User": "owner", "X-Admin-Groups": "admins"} | over
        status, raw = self.call("GET", "/admin/api/decisions.php", None, headers)
        return status, json.loads(raw or b"{}")

    def chat_line(self, body: dict) -> None:
        # why: an older build wrote chat lines to the site; they stay in answers.jsonl
        line = {
            "seq": 99,
            "type": "answer",
            "where": "chat",
            "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            **body,
        }
        with (self.private / "answers.jsonl").open("a") as f:
            f.write(json.dumps(line) + "\n")

    def test_get_lists_the_recent_tray_answers_only(self) -> None:
        self.post({"id": "D1218-aaaa", "pick": "c", "note": "after the holiday"})
        self.post({"id": "D1218-bbbb", "note": "a comment only"})
        self.chat_line({"id": "D1218-cccc", "pick": "A", "option": "Land it", "question": "Land #1?", "note": "go"})
        status, body = self.history()
        self.assertEqual(status, 200)
        got = {a["id"]: (a["pick"], a["option"], a["question"], a["note"]) for a in body["answers"]}
        self.assertEqual(got, {"D1218-aaaa": ("C", "Later", "", "after the holiday")})
        self.assertTrue(all("where" not in a for a in body["answers"]))
        self.assertEqual(self.history(**{"X-Admin-Groups": "guests"})[0], 403)

    def test_a_legacy_chat_line_claims_its_id_so_a_later_tray_pick_stays_hidden(self) -> None:
        self.chat_line({"id": "D1218-aaaa", "pick": "A", "note": "chat first"})
        self.post({"id": "D1218-aaaa", "pick": "B", "note": "tray after"})
        self.assertEqual([a for a in self.history()[1]["answers"] if a["id"] == "D1218-aaaa"], [])

    def test_a_tray_pick_stays_when_a_legacy_chat_line_for_the_id_comes_later(self) -> None:
        self.post({"id": "D1218-aaaa", "pick": "A", "note": "tray first"})
        self.chat_line({"id": "D1218-aaaa", "pick": "B", "note": "chat after"})
        got = [(a["pick"], a["note"]) for a in self.history()[1]["answers"] if a["id"] == "D1218-aaaa"]
        self.assertEqual(got, [("A", "tray first")])

    def test_a_legacy_chat_line_for_another_id_does_not_hide_a_tray_pick(self) -> None:
        self.chat_line({"id": "D1218-cccc", "pick": "A", "note": "chat"})
        self.post({"id": "D1218-aaaa", "pick": "B", "note": "tray"})
        self.assertEqual([a["id"] for a in self.history()[1]["answers"]], ["D1218-aaaa"])

    def test_a_signed_post_to_the_feed_is_refused(self) -> None:
        t = int(time.time())
        raw = json.dumps({"id": "D1218-cccc", "pick": "B"}).encode()
        sig = hmac.new(FEED_SEED.encode(), b"post\n" + str(t).encode() + b"\n" + raw, hashlib.sha256).hexdigest()
        headers = {"X-Hart-Time": str(t), "X-Hart-Sig": sig, "Content-Type": "application/json"}
        self.assertEqual(self.call("POST", "/admin-feed/decisions.php", raw, headers)[0], 405)
        self.assertEqual((self.private / "answers.jsonl").read_text().count("chat"), 0)

    def test_an_info_request_is_a_line_for_a_waiting_decision(self) -> None:
        status, body = self.post({"type": "info", "id": "D1218-aaaa", "text": "Which yard?"})
        self.assertEqual((status, body["ok"]), (200, True))
        self.assertEqual((self.lines()[-1]["type"], self.lines()[-1]["text"]), ("info", "Which yard?"))
        self.assertEqual(self.post({"type": "info", "id": "D1218-cccc", "text": "x"})[0], 404)
        self.assertEqual(self.post({"type": "info", "id": "D1218-aaaa", "text": " "})[0], 400)

    def test_feed_signature_window_and_methods(self) -> None:
        self.post({"id": "D1218-aaaa", "pick": "A"})
        now = int(time.time())
        self.assertEqual(self.feed("0")[0], 200)
        self.assertEqual(self.feed("1")[0], 200)
        self.assertEqual(json.loads(self.feed("1")[1])["lines"], [])
        self.assertEqual(self.feed("0", sig="0" * 64)[0], 404)
        self.assertEqual(self.feed("0", sig="")[0], 404)
        # why: the server reads its own clock after `now`; 60 s margins keep this stable under load
        self.assertEqual(self.feed("0", t=now - 240)[0], 200)
        self.assertEqual(self.feed("0", t=now + 240)[0], 200)
        self.assertEqual(self.feed("0", t=now - 360)[0], 404)
        self.assertEqual(self.feed("0", t=now + 360)[0], 404)
        self.assertEqual(self.feed("0", sig=sign("0", now, "cd" * 32))[0], 404)
        self.assertEqual(self.call("GET", "/admin-feed/decisions.php")[0], 404)
        self.assertEqual(self.feed("0", method="HEAD")[0], 200)
        # why: the feed is read-only; a POST is refused
        self.assertEqual(self.feed("0", method="POST")[0], 405)
        self.assertEqual(self.feed("0", method="PUT")[0], 405)
        # why: a signature for another cursor does not carry over
        t = int(time.time())
        self.assertEqual(self.call("GET", f"/admin-feed/decisions.php?since=0&t={t}&sig={sign('1', t)}")[0], 404)


class Pull(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.seedfile = self.dir / "secret"
        self.seedfile.write_text(FEED_SEED + "\n")
        self.seedfile.chmod(0o600)
        env = {
            "HART_EVENTS_DIR": str(self.dir / "events"),
            "HART_DECISIONS_FILE": str(self.dir / "answers.jsonl"),
            "HART_DECISIONS_FEED_SECRET_FILE": str(self.seedfile),
            "HART_DECISIONS_FEED_SEQ_FILE": str(self.dir / "seq"),
        }
        self.enterContext(mock.patch.dict(os.environ, env))
        self.when = datetime(2026, 12, 18, 9, 0, tzinfo=TZ)

    def ask(self) -> str:
        with mock.patch.object(decisions, "project_page", return_value=None):
            ev = decisions.ask(
                decisions.Question("unowned", "Keep one file?", ["Yes", "No"]), at=self.when, check=lambda _t: False
            )
        return str(ev["id"])

    def lines(self, did: str) -> list[dict]:
        return [
            {"seq": 1, "id": did, "pick": "A", "note": "first", "user": "x", "at": "t"},
            {"seq": 2, "id": did, "pick": "B", "note": "second", "user": "x", "at": "t"},
        ]

    def test_pull_records_the_latest_line_once_and_keeps_the_seq(self) -> None:
        did = self.ask()
        with mock.patch.object(decisions_feed, "fetch_feed", return_value=(self.lines(did), 2)) as fetch:
            done = decisions_feed.pull(now=self.when)
            self.assertEqual([(r["id"], r["pick"], r["note"]) for r in done], [(did, "B", "second")])
            self.assertEqual(fetch.call_args.args[0], 0)
        self.assertEqual(decisions_feed.read_seq(), 2)
        # why: the same lines again, as a feed that ignored the cursor would send them, record nothing new
        stderr = io.StringIO()
        with (
            mock.patch.object(decisions_feed, "fetch_feed", return_value=(self.lines(did), 2)),
            redirect_stderr(stderr),
        ):
            self.assertEqual(decisions_feed.pull(now=self.when), [])
        self.assertEqual(len(decisions.recorded()), 1)
        self.assertEqual(len((self.dir / "answers.jsonl").read_text().splitlines()), 1)

    def test_the_cron_logs_each_new_ticket_and_the_user_is_kept(self) -> None:
        feed = [
            {"seq": 1, "type": "ticket", "id": "T1218-0a1b2c", "text": "one", "user": "owner <o@x>", "at": "t"},
            {"seq": 2, "type": "ticket", "id": "T1218-0a1b2d", "text": "two", "user": "owner <o@x>", "at": "t"},
        ]
        stderr = io.StringIO()
        with mock.patch.object(decisions_feed, "fetch_feed", return_value=(feed, 2)), redirect_stderr(stderr):
            decisions_feed.pull_quietly()
        self.assertIn("recorded ticket T1218-0a1b2c, T1218-0a1b2d", stderr.getvalue())
        self.assertEqual([t["user"] for t in decisions.read_jsonl(self.dir / "tickets.jsonl")], ["owner <o@x>"] * 2)
        stderr = io.StringIO()
        with mock.patch.object(decisions_feed, "fetch_feed", return_value=(feed, 2)), redirect_stderr(stderr):
            decisions_feed.pull_quietly()
        self.assertEqual(stderr.getvalue(), "")

    def test_a_line_for_an_unknown_decision_is_passed_and_the_cursor_moves(self) -> None:
        stderr = io.StringIO()
        line = {"seq": 5, "id": "D1218-ffff", "pick": "A", "note": ""}
        with mock.patch.object(decisions_feed, "fetch_feed", return_value=([line], 5)), redirect_stderr(stderr):
            self.assertEqual(decisions_feed.pull(now=self.when), [])
        self.assertEqual(decisions_feed.read_seq(), 5)
        self.assertIn("skipped", stderr.getvalue())

    def test_a_failure_is_one_line_without_the_secret_and_breaks_nothing(self) -> None:
        stderr = io.StringIO()
        with mock.patch("urllib.request.urlopen", side_effect=OSError("boom")), redirect_stderr(stderr):
            decisions_feed.pull_quietly()
        out = stderr.getvalue()
        self.assertEqual(len(out.strip().splitlines()), 1)
        self.assertNotIn(FEED_SEED, out)
        self.assertEqual(decisions_feed.read_seq(), 0)

    def test_pull_routes_tickets_and_comments_and_is_idempotent(self) -> None:
        did = self.ask()
        feed = [
            {"seq": 1, "type": "ticket", "id": "T1218-0a1b2c", "text": "East yard?", "user": "x", "at": "t"},
            {"seq": 2, "type": "answer", "id": did, "pick": "", "note": "think again", "user": "x", "at": "t"},
        ]
        for _ in range(2):
            with mock.patch.object(decisions_feed, "fetch_feed", return_value=(feed, 2)):
                self.assertEqual(decisions_feed.pull(now=self.when), [])
        self.assertEqual(decisions.ticket_ids(self.when), ["T1218-0a1b2c"])
        self.assertEqual(len(decisions.read_jsonl(self.dir / "comments.jsonl")), 1)
        self.assertEqual(decisions.read_jsonl(self.dir / "info.jsonl"), [])
        self.assertIn("1 comment(s)", "\n".join(decisions.orient_lines(now=self.when, short=True)))
        self.assertEqual(decisions.recorded(), [])
        lines = "\n".join(decisions.orient_lines(now=self.when))
        self.assertIn("T1218-0a1b2c", lines)
        self.assertIn("East yard?", lines)
        self.assertIn("think again", lines)
        # why: a pick sent after the comment closes the decision and keeps the note
        later = [{"seq": 3, "type": "answer", "id": did, "pick": "B", "note": "final", "user": "x", "at": "t"}]
        with mock.patch.object(decisions_feed, "fetch_feed", return_value=(later, 3)):
            [rec] = decisions_feed.pull(now=self.when)
        self.assertEqual((rec["pick"], rec["note"]), ("B", "final"))

    def test_http_errors_cursor_reset_and_refused_edits(self) -> None:
        stderr = io.StringIO()
        with mock.patch("urllib.request.urlopen", side_effect=http.client.IncompleteRead(b"")), redirect_stderr(stderr):
            decisions_feed.pull_quietly()
        self.assertEqual(len(stderr.getvalue().strip().splitlines()), 1)
        decisions_feed.write_seq(40)
        with mock.patch.object(decisions_feed, "fetch_feed", return_value=([], 0)):
            with self.assertRaises(decisions.DecisionError):
                decisions_feed.pull(now=self.when)
        self.assertEqual(decisions_feed.read_seq(), 0)
        did = self.ask()
        first = [{"seq": 1, "type": "answer", "id": did, "pick": "A", "note": "", "user": "x", "at": "t"}]
        edit = [{"seq": 2, "type": "answer", "id": did, "pick": "B", "note": "", "user": "x", "at": "t"}]
        with mock.patch.object(decisions_feed, "fetch_feed", return_value=(first, 1)):
            decisions_feed.pull(now=self.when)
        with mock.patch.object(decisions_feed, "fetch_feed", return_value=(edit, 2)), redirect_stderr(stderr):
            self.assertEqual(decisions_feed.pull(now=self.when), [])
        self.assertEqual(decisions.refused_ids(self.when), [did])
        self.assertEqual([r["pick"] for r in decisions.recorded()], ["A"])
        short = "\n".join(decisions.orient_lines(now=self.when, short=True))
        self.assertNotIn("east", short)

    def test_the_request_is_signed_and_the_secret_file_must_be_private(self) -> None:
        seen: list[str] = []

        class Reply:
            def __enter__(self) -> Reply:
                return self

            def __exit__(self, *a: object) -> None:
                return None

            def read(self, n: int) -> bytes:
                return b'{"ok": true, "lines": []}'

        def opener(url: str, timeout: int) -> Reply:
            seen.append(url)
            return Reply()

        with mock.patch("urllib.request.urlopen", opener):
            decisions_feed.fetch_feed(3, FEED_SEED, now=1_800_000_000)
        self.assertRegex(
            seen[0], r"^https://www\.hartrailroad\.com/admin-feed/decisions\.php\?since=3&t=1800000000&sig="
        )
        self.assertIn(sign("3", 1_800_000_000), seen[0])
        self.seedfile.chmod(0o644)
        with self.assertRaises(decisions.DecisionError):
            decisions_feed.read_secret()
        self.seedfile.chmod(0o600)
        self.assertEqual(decisions_feed.read_secret(), FEED_SEED)


@unittest.skipUnless(shutil.which("node"), "needs node")
class PageStore(unittest.TestCase):
    @staticmethod
    def script() -> str:
        html = (WWW / "admin/index.html").read_text()
        a = html.index("const HART_PICKS_KEY")
        b = html.index("function hartShowPick")
        c = html.index("function hartTicketState")
        d = html.index("async function hartSaveTicket")
        return (WWW / "admin/tickets.js").read_text() + html[a:b] + html[c:d]

    def run_js(self, driver: str) -> object:
        out = subprocess.run(
            ["node", "-e", self.script() + "\n" + driver], capture_output=True, text=True, timeout=30, check=False
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_state_prune_and_repaint(self) -> None:
        got = self.run_js(
            """
const store = { d: {}, getItem(k) { return this.d[k] ?? null; }, setItem(k, v) { this.d[k] = v; } };
const now = Date.parse("2026-12-18T12:00:00Z");
const sentAt = "2026-12-18T11:00:00Z";
const picks = {
  "D1-a": { pick: "A", note: "" },
  "D1-b": { pick: "B", note: "n", sent: { pick: "B", note: "n", at: sentAt } },
  "D1-c": { pick: "C", note: "", sent: { pick: "A", note: "", at: sentAt } },
  "D1-d": { pick: "A", note: "", sent: { pick: "A", note: "", at: "2026-12-01T00:00:00Z" } },
  "D1-e": { pick: "A", note: "" }
};
hartPicksSave(store, picks);
const kept = hartPicksPrune(hartPicksLoad(store), new Set(["D1-a", "D1-b", "D1-c"]), now);
store.d[HART_PICKS_KEY] = "{broken";
console.log(JSON.stringify({
  states: Object.keys(picks).map(id => hartPickState(picks[id])),
  kept: Object.keys(kept),
  broken: hartPicksLoad(store),
  none: hartPickState(undefined),
  text: hartPickText("D1-c", picks["D1-c"])
}));
"""
        )
        assert isinstance(got, dict)
        self.assertEqual(got["states"], ["draft", "sent", "draft", "sent", "draft"])
        self.assertEqual(
            got["kept"], ["D1-a", "D1-b", "D1-c"]
        )  # why: an old sent pick and an unsent one that left are dropped
        self.assertEqual(got["broken"], {})
        self.assertEqual(got["none"], "none")
        self.assertIn("Sent earlier: A", got["text"])

    def test_note_only_and_tickets(self) -> None:
        got = self.run_js(
            """
const store = { d: {}, getItem(k) { return this.d[k] ?? null; }, setItem(k, v) { this.d[k] = v; } };
const note = { pick: "", note: "think" };
const sentNote = { pick: "", note: "think", sent: { pick: "", note: "think", at: "2026-12-18T11:00:00Z" } };
hartTicketsSave(store, { draft: "d", items: [{ id: "T1218-0a1b2c", text: "hi", at: "2026-12-18T11:00:00Z" }, { bad: 1 }] });
const t = hartTicketsLoad(store);
store.d[HART_TICKETS_KEY] = "nope";
console.log(JSON.stringify({
  noteState: hartPickState(note), sentState: hartPickState(sentNote), none: hartPickState({ pick: "", note: "" }),
  text: hartPickText("D1", note), tickets: t, broken: hartTicketsLoad(store),
  id: /^T\\d{4}-[0-9a-f]{6}$/.test(hartTicketId(new Date())),
  received: hartTicketText(hartTicketState({ id: "a" }, new Set(["a"]))), waiting: hartTicketText(hartTicketState({ id: "a" }, null)),
  x: 1,
  spaceState: hartPickState({ pick: "A", note: "east ", sent: { pick: "A", note: "east", at: "2026-12-18T11:00:00Z" } }),
  pending: hartTicketsLoad({ getItem: () => JSON.stringify({ draft: "d", items: [], pending: { id: "T1218-0a1b2c", text: "d" } }) }).pending
}));
"""
        )
        assert isinstance(got, dict)
        self.assertEqual((got["noteState"], got["sentState"], got["none"]), ("draft", "sent", "none"))
        self.assertIn("note only", got["text"])
        self.assertEqual(got["tickets"]["draft"], "d")
        self.assertEqual([i["id"] for i in got["tickets"]["items"]], ["T1218-0a1b2c"])
        self.assertEqual(got["broken"], {"draft": "", "items": [], "pending": None})
        self.assertTrue(got["id"])
        self.assertEqual(got["spaceState"], "sent")
        self.assertEqual(got["pending"], {"id": "T1218-0a1b2c", "text": "d"})
        self.assertEqual(got["received"], "Received by the desk")
        self.assertEqual(got["waiting"], "Sent, waiting for the desk")

    def test_replies_and_the_request(self) -> None:
        got = self.run_js(
            """
(async () => {
  const sent = [];
  const reply = (status, type, text) => async (url, init) => { sent.push({ url, init }); return { status, type, text: async () => text }; };
  const entry = { pick: "B", note: "why" };
  const ok = await hartSendPick("D1-a", entry, reply(200, "basic", '{"ok":true,"at":"2026-12-18T12:00:00Z"}'));
  const out = {
    ok,
    request: { url: sent[0].url, method: sent[0].init.method, body: sent[0].init.body, headers: sent[0].init.headers, redirect: sent[0].init.redirect },
    r401: hartInterpretReply(401, "basic", ""),
    html: hartInterpretReply(200, "basic", "<html>sign in</html>"),
    redirect: hartInterpretReply(0, "opaqueredirect", ""),
    gone: hartInterpretReply(404, "basic", '{"ok":false,"error":"x"}'),
    refused: hartInterpretReply(403, "basic", '{"ok":false,"error":"admins only"}'),
    offline: await hartSendPick("D1-a", entry, async () => { throw new Error("down"); })
  };
  console.log(JSON.stringify(out));
})();
"""
        )
        assert isinstance(got, dict)
        self.assertEqual(got["ok"], {"ok": True, "at": "2026-12-18T12:00:00Z"})
        req = got["request"]
        self.assertEqual((req["url"], req["method"], req["redirect"]), ("/admin/api/decisions.php", "POST", "manual"))
        self.assertEqual(json.loads(req["body"]), {"type": "answer", "id": "D1-a", "pick": "B", "note": "why"})
        self.assertEqual(req["headers"]["X-Requested-With"], "hart")
        for key in ("r401", "html", "redirect"):
            self.assertTrue(got[key]["signin"], key)
            self.assertIn("sign in again", got[key]["msg"])
        self.assertFalse(got["gone"]["signin"])
        self.assertEqual(got["refused"]["msg"], "Not sent: admins only.")
        self.assertEqual(got["offline"]["msg"], "Not sent: no connection.")

    def test_page_keeps_the_confirmation_and_drops_the_draft_banner(self) -> None:
        html = (WWW / "admin/index.html").read_text()
        self.assertIn("to the crew? It is recorded and acted on.", html)
        self.assertIn("sent; recorded (no longer waiting).", html)
        self.assertNotIn("Nothing sent", html)
        self.assertNotIn("Draft only", html)
        self.assertTrue(re.search(r"hartPicksPrune\(before, waitingIds, now\)", html))


if __name__ == "__main__":
    unittest.main()
