"""The Pocket ID reading says a page is open only when the site served it, and nothing at all when the Mac is offline."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import headquarters  # noqa: E402
import sign_in  # noqa: E402

START = (302, f"{sign_in.SITE}/oauth2/start?rd=x", b"")
ISSUER = (200, "", json.dumps({"issuer": sign_in.ISSUER}).encode())


def site(issuer=ISSUER, **pages):
    odd = {k.replace("_", "/"): v for k, v in pages.items()}
    return lambda url: issuer if url.startswith(sign_in.ISSUER) else odd.get(url.removeprefix(sign_in.SITE), START)


class SignIn(unittest.TestCase):
    def test_all_locked(self):
        got = sign_in.read(site())
        self.assertEqual(got, {"up": True, "locked": len(sign_in.LOCKED), "open": [], "unread": []})

    def test_a_served_page_or_a_redirect_elsewhere_is_open(self):
        got = sign_in.read(site(_admin_=(200, "", b"<html>"), _status_=(302, "https://evil.test/oauth2/start", b"")))
        self.assertEqual(got["open"], ["/admin/", "/status/"])

    def test_an_error_is_unread_not_locked(self):
        got = sign_in.read(site(_admin_=(502, "", b""), _status_=None, _admin_ops_=(404, "", b"")))
        self.assertEqual((got["open"], got["unread"]), ([], ["/admin/", "/admin/ops/", "/status/"]))

    def test_pocket_id_down_and_the_mac_offline(self):
        self.assertFalse(sign_in.read(site(issuer=None))["up"])
        self.assertFalse(sign_in.read(site(issuer=(200, "", b"<html>")))["up"])
        self.assertIsNone(sign_in.read(lambda _url: None))


class SpeedMatch(unittest.TestCase):
    def test_counts_used_runs_of_rostered_locos(self):
        roster = "<r><roster>" + "".join(
            f'<locomotive roadName="CSX" roadNumber="{n}"/>' for n in (1, 2, 3)
        ) + "</roster></r>"  # fmt: skip
        runs = [
            {"road": "CSX 1", "outcome": "used", "start": 5.5},
            {"road": "CSX 2", "outcome": "not-used", "start": 9.0},
            {"road": "CSX 9", "outcome": "used", "start": 1.0},
        ]
        got = headquarters.speed_match(roster, json.dumps({"runs": runs}))
        self.assertEqual(got, {"matched": ["CSX 1"], "unmatched": 2, "latest": {"loco": "CSX 2", "at": 9}})


class PiUnsaved(unittest.TestCase):
    def answer(self, code, out):
        return headquarters.pi_unsaved(Path("/x"), lambda *_a, **_k: subprocess.CompletedProcess([], code, out, ""))

    def test_clean_changed_and_no_answer_are_told_apart(self):
        self.assertEqual(self.answer(0, ""), [])
        self.assertEqual(self.answer(0, "ops\nroster\n"), ["ops", "roster"])
        self.assertIsNone(self.answer(255, ""))
        self.assertIsNone(self.answer(0, "a login banner\n"))


if __name__ == "__main__":
    unittest.main()
