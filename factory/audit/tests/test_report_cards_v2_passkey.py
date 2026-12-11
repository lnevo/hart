"""Passkey and CodeQL measures: wiki/projects/process-followups.md F23."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/audit")

import report_cards_v2_measures as m2  # noqa: E402
import report_cards_v2_passkey as pk  # noqa: E402

START = f"{pk.SITE}/oauth2/start?rd=%2Fstatus%2F"
AUTHORIZE = f"{pk.AUTH}/authorize?client_id=x&code_challenge=y&code_challenge_method=S256"
DISCOVERY = json.dumps({"issuer": pk.AUTH, "code_challenge_methods_supported": ["S256"]})


def good(url: str) -> tuple[int, str, str]:
    if url.startswith(f"{pk.SITE}/oauth2/start"):
        return 302, AUTHORIZE, ""
    if url.endswith("openid-configuration"):
        return 200, "", DISCOVERY
    if url.endswith("/device-login/"):
        return 302, "/status/", ""
    if url.endswith("device.php"):
        return 403, "", ""
    if "whoami" in url:
        return 200, "", '{"admin":false}'
    return 302, START, ""


def with_answer(url_part: str, answer: tuple[int, str, str]):
    def get(url: str) -> tuple[int, str, str]:
        return answer if url_part in url else good(url)

    return get


def down(url: str) -> tuple[int, str, str]:
    raise OSError("timed out")


def run_checks(get) -> tuple[dict[str, float], str]:
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        return pk.http_checks(get), err.getvalue()


class HttpChecks(unittest.TestCase):
    def test_all_five_pass(self) -> None:
        self.assertEqual(run_checks(good)[0], {"passkey_checks_failed": 0})

    def test_a_guarded_page_that_answers_200_fails_check_one_and_is_named(self) -> None:
        got, err = run_checks(with_answer("/remote/admin/", (200, "", "<html>")))
        self.assertEqual(got, {"passkey_checks_failed": 1})
        self.assertIn("guarded_pages_hand_over", err)

    def test_start_without_pkce_fails_check_two(self) -> None:
        plain = f"{pk.AUTH}/authorize?client_id=x&code_challenge=y"
        got, err = run_checks(with_answer("/oauth2/start", (302, plain, "")))
        self.assertEqual(got, {"passkey_checks_failed": 1})
        self.assertIn("authorize_uses_pkce", err)

    def test_discovery_without_s256_or_with_another_issuer_fails_check_three(self) -> None:
        no_s256 = json.dumps({"issuer": pk.AUTH, "code_challenge_methods_supported": ["plain"]})
        other = json.dumps({"issuer": "https://elsewhere.example", "code_challenge_methods_supported": ["S256"]})
        for body in (no_s256, other, "not json"):
            with self.subTest(body=body[:20]):
                got, _ = run_checks(with_answer("openid-configuration", (200, "", body)))
                self.assertEqual(got, {"passkey_checks_failed": 1})

    def test_device_login_open_fails_check_four(self) -> None:
        self.assertEqual(run_checks(with_answer("device.php", (200, "", "")))[0], {"passkey_checks_failed": 1})
        self.assertEqual(run_checks(with_answer("/device-login/", (200, "", "")))[0], {"passkey_checks_failed": 1})

    def test_whoami_admin_true_or_missing_fails_check_five(self) -> None:
        for body in ('{"admin":true}', "{}", "oops"):
            with self.subTest(body=body):
                self.assertEqual(run_checks(with_answer("whoami", (200, "", body)))[0], {"passkey_checks_failed": 1})

    def test_no_answer_is_could_not_measure_not_a_pass(self) -> None:
        got, err = run_checks(down)
        self.assertEqual(got, {})
        self.assertIn("could not measure", err)
        self.assertIn("whoami_not_admin", err)

    def test_one_check_without_an_answer_leaves_the_measure_out_even_when_another_fails(self) -> None:
        def get(url: str) -> tuple[int, str, str]:
            if "whoami" in url:
                raise OSError("reset")
            return with_answer("device.php", (200, "", ""))(url)

        got, err = run_checks(get)
        self.assertEqual(got, {})
        self.assertIn("device_login_closed", err)
        self.assertIn("could not measure", err)

    def test_fetch_refuses_a_host_that_is_not_this_site(self) -> None:
        with self.assertRaises(OSError):
            pk.fetch("https://elsewhere.example/")


class RepoChecks(unittest.TestCase):
    def config(self, doc: object) -> Path:
        root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        (root / "ops/crew-call").mkdir(parents=True)
        (root / pk.CONFIG).write_text(json.dumps(doc), encoding="utf-8")
        return root

    def measure(self, root: Path, hits: list[str] | None) -> tuple[dict[str, float], str]:
        err = io.StringIO()
        with mock.patch.object(pk, "grep_hits", lambda *_a: hits), contextlib.redirect_stderr(err):
            return pk.repo_checks(root), err.getvalue()

    def test_a_clean_config_and_no_hits_pass(self) -> None:
        self.assertEqual(self.measure(self.config({"jobs": [{"id": "a"}]}), [])[0], {"passkey_repo_checks_failed": 0})

    def test_a_secret_or_admin_auth_key_anywhere_in_the_config_fails(self) -> None:
        for doc in ({"admin_auth": 1}, {"jobs": [{"Shared_Secret": "x"}]}):
            with self.subTest(doc=doc):
                got, err = self.measure(self.config(doc), [])
                self.assertEqual(got, {"passkey_repo_checks_failed": 1})
                self.assertIn(pk.CONFIG, err)

    def test_each_grep_with_a_hit_counts_and_is_named(self) -> None:
        got, err = self.measure(self.config({}), ["www/a.conf"])
        self.assertEqual(got, {"passkey_repo_checks_failed": 3})
        self.assertIn("fastcgi_secret_param: www/a.conf", err)

    def test_a_grep_that_did_not_run_is_could_not_measure(self) -> None:
        got, err = self.measure(self.config({}), None)
        self.assertEqual(got, {})
        self.assertIn("could not measure", err)

    def test_a_missing_or_broken_config_is_could_not_measure(self) -> None:
        root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        self.assertEqual(self.measure(root, [])[0], {})

    def test_the_patterns_match_what_they_name(self) -> None:
        import re

        hexed = "0123456789abcdef" * 4
        self.assertTrue(re.search(pk.HEX_SECRET, f"cookie_secret = {hexed}", re.I))
        self.assertTrue(re.search(pk.HEX_SECRET, f"{hexed} # secret", re.I))
        self.assertFalse(re.search(pk.HEX_SECRET, f"sha256 {hexed}", re.I))
        self.assertTrue(re.search(pk.FASTCGI.replace("[[:space:]]", r"\s"), "fastcgi_param  APP_" + "SECRET x", re.I))
        self.assertTrue(re.search(pk.PROXY_SECRET, "client-secret=abc", re.I))

    def test_git_grep_finds_the_hex_secret_on_this_host(self) -> None:
        root = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(root, ignore_errors=True))
        hexed = "0123456789abcdef" * 4
        (root / "a.txt").write_text(f"cookie_secret = {hexed}\n", encoding="utf-8")
        (root / "b.txt").write_text(f"sha256 {hexed}\n", encoding="utf-8")
        (root / "c.txt").write_text(f"{hexed}0 secret\n", encoding="utf-8")
        for args in (["init", "-q"], ["add", "."]):
            subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)
        self.assertEqual(pk.grep_hits(root, pk.HEX_SECRET), ["a.txt"])


class Codeql(unittest.TestCase):
    def gh(self, code: int, out: str, err: str = ""):
        def fake(argv, **_kw):
            self.assertIn("code-scanning/alerts?state=open", " ".join(argv))
            return subprocess.CompletedProcess(argv, code, out, err)

        return fake

    def test_severities_are_grouped_high_and_other(self) -> None:
        out = "high\ncritical\nerror\nmedium\nlow\nwarning\nnote\nunknown\n"
        with mock.patch.object(m2.subprocess, "run", self.gh(0, out)):
            self.assertEqual(m2.codeql_alerts(Path(".")), {"codeql_high_alerts": 3, "codeql_other_alerts": 5})

    def test_no_alerts_is_two_zeros(self) -> None:
        with mock.patch.object(m2.subprocess, "run", self.gh(0, "")):
            self.assertEqual(m2.codeql_alerts(Path(".")), {"codeql_high_alerts": 0, "codeql_other_alerts": 0})

    def test_a_gh_failure_leaves_both_out_and_says_so(self) -> None:
        err = io.StringIO()
        with mock.patch.object(m2.subprocess, "run", self.gh(1, "", "HTTP 403")), contextlib.redirect_stderr(err):
            self.assertEqual(m2.codeql_alerts(Path(".")), {})
        self.assertIn("not measured: HTTP 403", err.getvalue())

    def test_alerts_adds_codeql_to_the_dependabot_and_secret_counts(self) -> None:
        def fake(argv, **_kw):
            text = " ".join(argv)
            out = "high\n" if "code-scanning" in text else "4\n"
            return subprocess.CompletedProcess(argv, 0, out, "")

        with mock.patch.object(m2.subprocess, "run", fake):
            self.assertEqual(
                m2.alerts(Path(".")),
                {
                    "dependabot_open_alerts": 4,
                    "secret_scanning_open_alerts": 4,
                    "codeql_high_alerts": 1,
                    "codeql_other_alerts": 0,
                },
            )


if __name__ == "__main__":
    unittest.main()
