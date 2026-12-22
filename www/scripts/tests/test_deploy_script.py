"""deploy_hartrailroad.sh guards (ADR-040), run in a throwaway repo whose build step is a stub that exits 7.

Exit 7 means the guards let the deploy through to the build; exit 1 means a guard stopped it. gh, ssh and rsync are
stand-ins on PATH that log each call: gh answers the check.yml runs list from runs.json (the main red check,
tools/hosts/deploy/ci_pass.py --main-red, copied into the repo) and fails every other call, so nothing reaches GitHub
or the web server."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

SCRIPT = hartlib.root.REPO_ROOT / "www/scripts/deploy_hartrailroad.sh"
CI_PASS = hartlib.root.REPO_ROOT / "tools/hosts/deploy/ci_pass.py"
HOLDS = hartlib.root.REPO_ROOT / "factory/agent/holds.py"
SKIP = hartlib.root.REPO_ROOT / "factory/agent/portal_skip.py"
URL = "https://github.com/owner/repo/actions/runs/999"
hartlib.root.use("tools/hosts/deploy")
from ci_pass import NOT_BLOCKING  # noqa: E402


def _git(cwd: Path, *args: str) -> str:
    return subprocess.run(["git", "-C", str(cwd), *args], check=True, capture_output=True, text=True).stdout.strip()


class DeployScriptTest(unittest.TestCase):
    # why: the repo, origin and pushed commit are built once per class; each test copies them
    _template: tuple[Path, str]
    _plain: "tuple[DeployScriptTest, subprocess.CompletedProcess] | None" = None

    @classmethod
    def setUpClass(cls) -> None:
        root = Path(tempfile.mkdtemp())
        origin, repo = root / "origin.git", root / "repo"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(origin)], check=True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
        for key, value in (("user.name", "t"), ("user.email", "t@example.invalid"), ("commit.gpgsign", "false")):
            _git(repo, "config", key, value)
        scripts = repo / "www" / "scripts"
        scripts.mkdir(parents=True)
        shutil.copy(SCRIPT, scripts / SCRIPT.name)
        # why: committed, so each test's tree is clean as in a real deploy; it marks <test tmp>/built (repo's parent)
        (scripts / "prepare_site.py").write_text(
            "import pathlib, sys\n(pathlib.Path(__file__).resolve().parents[3] / 'built').touch()\nsys.exit(7)\n"
        )
        (repo / "tools/hosts/deploy").mkdir(parents=True)
        for name in ("ci_pass.py", "ci_wait.py", "site_wait.py", "site_wait.csv", "timing.sh"):
            shutil.copy(CI_PASS.parent / name, repo / "tools/hosts/deploy" / name)
        link = repo / HOLDS.relative_to(hartlib.root.REPO_ROOT)
        link.parent.mkdir(parents=True)
        link.symlink_to(HOLDS)  # why: it finds hartlib through the link
        (repo / "ops" / "hart-ops" / "operator_logos").mkdir(parents=True)
        (repo / "www" / "index.html").write_text("a\n")
        _git(repo, "add", ".")
        _git(repo, "commit", "-q", "-m", "one")
        _git(repo, "remote", "add", "origin", str(origin))
        _git(repo, "push", "-q", "origin", "main")
        cls._template = (root, _git(repo, "rev-parse", "HEAD"))

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls._template[0], True)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        origin, self.repo = self.tmp / "origin.git", self.tmp / "repo"
        root, self.sha = self._template
        shutil.copytree(root / "origin.git", origin, symlinks=True)
        shutil.copytree(root / "repo", self.repo, symlinks=True)
        _git(self.repo, "remote", "set-url", "origin", str(origin))
        self.holds = self.tmp / "holds"
        self.home = self.tmp / "home"
        self.cache = self.home / ".cache" / "hart"
        self.cache.mkdir(parents=True)
        self.lock = self.repo / ".git" / "hart-site-deploy.lock"
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        for name in ("ssh", "rsync"):
            tool = self.bin / name
            tool.write_text(f'#!/bin/sh\necho "{name} $*" >>"{self.tmp}/network.log"\nexit 99\n')
            tool.chmod(0o755)
        gh = self.bin / "gh"
        gh.write_text(f"""#!/bin/bash
echo "gh $*" >>"{self.tmp}/gh.log"
for a in "$@"; do
  if [[ "$a" == repos/owner/repo/actions/workflows/check.yml/runs && -f "{self.tmp}/runs.json" ]]; then
    cat "{self.tmp}/runs.json"
    [[ ! -f "{self.tmp}/runs_next.json" ]] || mv "{self.tmp}/runs_next.json" "{self.tmp}/runs.json"
    exit 0
  fi
done
echo "HTTP 401: Bad credentials (stand-in)" >&2
exit 1
""")
        gh.chmod(0o755)
        self.manifest = self.repo / ".deploy-manifest.json"
        self.manifest.write_text(json.dumps({"deploy": {"commit": self.sha}}))

    def deploy(self, *args: str) -> subprocess.CompletedProcess:
        env = {
            **os.environ,
            "HART_WEB_HOST": "nowhere.invalid",
            "HART_WEB_DOCROOT": "/nowhere/",  # skips the openrsync check; rsync is never reached
            "HART_CI_REPO": "owner/repo",
            "HART_CI_POLL_SECONDS": "0",
            "HART_CI_NO_RUN_SECONDS": "0",
            "HART_HOLDS_DIR": str(self.holds),
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "HOME": str(
                self.home
            ),  # why: the portal keeps its upload hash and known_hosts file under $HOME/.cache/hart
        }
        return subprocess.run(
            ["bash", str(self.repo / "www" / "scripts" / SCRIPT.name), *args], capture_output=True, text=True, env=env
        )

    def main_run(self, status: str = "completed", conclusion: str | None = "success") -> None:
        run = {
            "id": 999,
            "run_number": 9,
            "head_sha": self.sha,
            "head_branch": "main",
            "event": "push",
            "path": ".github/workflows/check.yml",
            "status": status,
            "conclusion": conclusion,
            "html_url": URL,
        }
        (self.tmp / "runs.json").write_text(json.dumps({"total_count": 1, "workflow_runs": [run]}))

    def network(self) -> list[str]:
        log = self.tmp / "network.log"
        return log.read_text().splitlines() if log.exists() else []

    def push_from_elsewhere(self):
        other = self.tmp / "other"
        subprocess.run(["git", "clone", "-q", str(self.tmp / "origin.git"), str(other)], check=True)
        (other / "www" / "new.html").write_text("b\n")
        _git(other, "add", ".")
        _git(other, "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "two")
        _git(other, "push", "-q", "origin", "main")

    def plain_run(self) -> subprocess.CompletedProcess:
        # why: the tests of the plain run (nothing held, no runs.json) read one, made in a fresh case of its own
        if DeployScriptTest._plain is None:
            holder = DeployScriptTest()
            holder.setUp()
            DeployScriptTest._plain = (holder, holder.deploy())
            unittest.addModuleCleanup(DeployScriptTest.drop_plain)
        holder, done = DeployScriptTest._plain
        self.tmp, self.repo, self.holds, self.lock = holder.tmp, holder.repo, holder.holds, holder.lock
        return done

    @staticmethod
    def drop_plain() -> None:
        holder, _ = DeployScriptTest._plain
        DeployScriptTest._plain = None
        holder.doCleanups()

    def test_a_current_checkout_reaches_the_build_and_frees_the_lock(self):
        done = self.plain_run()
        self.assertEqual(done.returncode, 7, done.stderr)
        self.assertFalse(self.lock.exists())

    def test_a_checkout_behind_origin_main_stops(self):
        self.push_from_elsewhere()
        done = self.deploy()
        self.assertEqual(done.returncode, 1)
        self.assertIn("HEAD lacks 1 commit(s) on origin/main, 1 of them under www/", done.stderr)
        self.assertFalse(self.lock.exists())

    def test_allow_behind_deploys_anyway(self):
        self.push_from_elsewhere()
        done = self.deploy("--allow-behind")
        self.assertEqual(done.returncode, 7, done.stderr)
        self.assertIn("deploying anyway", done.stderr)

    def test_a_running_deploy_holds_the_lock(self):
        self.lock.mkdir()
        (self.lock / "pid").write_text(f"{os.getpid()}\n")
        done = self.deploy()
        self.assertEqual(done.returncode, 1)
        self.assertIn("another site deploy is running", done.stderr)
        self.assertTrue(self.lock.exists())  # the other run's lock is left alone

    def test_a_stale_lock_is_taken_over(self):
        dead = subprocess.Popen(["true"])
        dead.wait()
        self.lock.mkdir()
        (self.lock / "pid").write_text(f"{dead.pid}\n")
        done = self.deploy()
        self.assertEqual(done.returncode, 7, done.stderr)
        self.assertIn("Took over a stale deploy lock", done.stderr)
        self.assertFalse(self.lock.exists())

    def hold(self, pid: int, started: str = "") -> None:
        self.holds.mkdir(exist_ok=True)
        record = dict(what="layout deploy", session="hart-99", pid=pid, started=started, since="2026-12-11T02:00")
        (self.holds / "deploy.json").write_text(json.dumps(dict(record, where="/elsewhere")))

    def test_the_deploy_lock_is_taken_and_given_back(self):
        done = self.plain_run()
        self.assertEqual(done.returncode, 7, done.stderr)
        self.assertTrue(self.holds.is_dir())
        self.assertFalse((self.holds / "deploy.json").exists())

    def other_deploy(self) -> int:
        other = subprocess.Popen(["sleep", "60"])  # why: a live holder that is not the deploy's ancestor
        self.addCleanup(other.wait)
        self.addCleanup(other.kill)
        return other.pid

    def test_a_held_deploy_lock_stops_before_anything_and_names_the_holder(self):
        self.hold(self.other_deploy())
        done = self.deploy()
        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertIn("Refusing to deploy: the deploy lock is held: layout deploy by hart-99", done.stderr)
        self.assertFalse((self.tmp / "built").exists())
        self.assertFalse(self.lock.exists())
        self.assertTrue((self.holds / "deploy.json").exists())

    def test_a_dead_holders_deploy_lock_is_taken_over_with_a_line(self):
        dead = subprocess.Popen(["true"])
        dead.wait()
        self.hold(dead.pid)
        done = self.deploy()
        self.assertEqual(done.returncode, 7, done.stderr)
        self.assertIn("deploy lock: took over from layout deploy by hart-99", done.stderr)
        self.assertFalse((self.holds / "deploy.json").exists())

    def test_the_portal_takes_no_deploy_lock(self):
        self.portal_stubs()
        self.hold(self.other_deploy())
        os.environ["HART_RSYNC"] = str(self.bin / "rsync")
        self.addCleanup(os.environ.pop, "HART_RSYNC", None)
        done = self.deploy("--portal")
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_status_prints_the_record(self):
        self.manifest.unlink()
        done = self.deploy("--status")
        self.assertEqual(done.returncode, 0)
        self.assertIn("No deploy record", done.stdout)

    # ---- --portal (ADR-040 amendment of 2026-11-30): the status portal, every minute from cron ----

    def portal_stubs(self, status: str = "401", start: str = "401", known: bool = True) -> None:
        """A build stub (a new "built" time each run), an rsync that logs, a curl that answers `status`."""
        (self.repo / "factory/status").mkdir(parents=True)
        (self.repo / "factory/status/build.py").write_text(
            "import pathlib, sys, time\nout = pathlib.Path(sys.argv[1]); (out / 'data').mkdir(parents=True)\n"
            "(out / 'index.html').write_text('x')\n"
            "(out / 'data' / 'samples.json').write_text('{\"samples\": []}')\n"
            f"p =pathlib.Path({str(self.tmp / 'payload')!r})\n"
            "body = p.read_text() if p.exists() else 'one'\n"
            '(out / \'data\' / \'work.json\').write_text(\'{"built": "%s", "v": "%s"}\' % (time.time_ns(), body))\n'
        )
        if known:
            (self.cache / "deploy_known_hosts").write_text("server.invalid ssh-ed25519 AAAA\n")
        rsync = self.bin / "rsync"
        rsync.write_text(f'#!/bin/sh\necho "rsync $*" >>"{self.tmp}/network.log"\nexit 0\n')
        rsync.chmod(0o755)
        curl = self.bin / "curl"
        curl.write_text(
            f'#!/bin/sh\necho "curl $*" >>"{self.tmp}/network.log"\n'
            f'case "$*" in *oauth2/start*) printf {start} ;; *) printf {status} ;; esac\n'
        )
        curl.chmod(0o755)

    def test_portal_copies_only_status_and_skips_the_site_gates(self):
        self.portal_stubs()
        self.push_from_elsewhere()  # behind origin/main: a site deploy would stop; the portal does not look
        os.environ["HART_RSYNC"] = str(self.bin / "rsync")
        self.addCleanup(os.environ.pop, "HART_RSYNC", None)
        done = self.deploy("--portal")
        self.assertEqual(done.returncode, 0, done.stderr)
        curl, pages, line = self.network()
        # why: the first run has no pages hash, so the pages go up before the data
        self.assertTrue(pages.endswith("/status/ nowhere.invalid:/nowhere/status/"), pages)
        self.assertIn("https://www.hartrailroad.com/status/", curl)
        self.assertTrue(
            line.startswith("rsync -az --delete ")
            and line.endswith("/status/data/ nowhere.invalid:/nowhere/status/data/"),
            line,
        )
        self.assertFalse((self.tmp / "built").exists())  # the site build never ran
        self.assertFalse(self.lock.exists())
        # why: this stand-in repo has no report_cards_v2.py, so the daily run's skip is a line in the cron log
        self.assertIn("the report cards' daily run did not start", done.stderr)

    def test_portal_cron_skips_the_build_while_its_inputs_are_unchanged(self):
        # why: D1220-2b96 A; factory/agent/portal_skip.py exits 3 and the run ends before the build and the upload
        self.portal_stubs()
        link = self.repo / SKIP.relative_to(hartlib.root.REPO_ROOT)
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(SKIP)
        os.environ["HART_RSYNC"] = str(self.bin / "rsync")
        self.addCleanup(os.environ.pop, "HART_RSYNC", None)
        os.environ["HART_PORTAL_NO_SAMPLE"] = "1"  # why: the skip's host-load sample would probe the real hosts
        self.addCleanup(os.environ.pop, "HART_PORTAL_NO_SAMPLE", None)
        first = self.deploy("--portal")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn("portal: step build ", first.stdout)
        sent = len(self.network())
        second = self.deploy("--portal")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("build skipped this minute", second.stdout)
        self.assertNotIn("portal: step build ", second.stdout)
        self.assertEqual(sent, len(self.network()))

    def local_rsync(self) -> None:
        # why: the real rsync runs with the ssh option dropped and the server mapped to self.tmp/server
        stub = self.bin / "rsync"
        stub.write_text(
            "#!/bin/bash\nargs=()\nwhile [[ $# -gt 0 ]]; do\n"
            '  if [[ "$1" == -e ]]; then shift 2; continue; fi\n'
            f'  args+=("${{1/nowhere.invalid:\\/nowhere\\//{self.tmp}/server/}}"); shift\n'
            f'done\nexec "{shutil.which("rsync")}" "${{args[@]}}"\n'
        )
        stub.chmod(0o755)

    def server_files(self) -> set[str]:
        root = self.tmp / "server"
        return {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()}

    def seed_server(self) -> None:
        names = ("status/index.html", "status/old.html", "status/data/work.json", "status/data/gone.json")
        for name in (*names, "status/data/keep.txt"):
            f = self.tmp / "server" / name
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text("old")

    def test_portal_cron_sends_only_the_data_json_files(self):
        self.portal_stubs()
        self.local_rsync()
        os.environ["HART_RSYNC"] = str(self.bin / "rsync")
        self.addCleanup(os.environ.pop, "HART_RSYNC", None)
        self.seed_server()  # why: the local rsync needs the server folder to exist
        self.assertEqual(
            self.deploy("--portal").returncode, 0
        )  # why: the first run sends the pages and sets their hash
        self.seed_server()
        (self.tmp / "payload").write_text("two")
        done = self.deploy("--portal")
        self.assertEqual(done.returncode, 0, done.stderr)
        # why: work.json is replaced, gone.json (a .json the build no longer makes) is deleted, pages and other files stay
        self.assertEqual(
            self.server_files(),
            {
                "status/index.html",
                "status/old.html",
                "status/data/work.json",
                "status/data/samples.json",
                "status/data/keep.txt",
            },
        )
        self.assertEqual((self.tmp / "server/status/index.html").read_text(), "old")  # why: the page is not sent
        self.assertIn('"v": "two"', (self.tmp / "server/status/data/work.json").read_text())
        self.assertIn("portal: step upload ", done.stdout)
        self.assertIn("portal: total ", done.stdout)

    def test_portal_pages_sends_the_pages_and_leaves_data_alone(self):
        self.portal_stubs()
        self.local_rsync()
        self.seed_server()
        os.environ["HART_RSYNC"] = str(self.bin / "rsync")
        self.addCleanup(os.environ.pop, "HART_RSYNC", None)
        done = self.deploy("--portal-pages")
        self.assertEqual(done.returncode, 0, done.stderr)
        # why: old.html is deleted, index.html replaced, everything under data/ untouched
        self.assertEqual(
            self.server_files(),
            {"status/index.html", "status/data/work.json", "status/data/gone.json", "status/data/keep.txt"},
        )
        self.assertEqual((self.tmp / "server/status/index.html").read_text(), "x")
        self.assertEqual((self.tmp / "server/status/data/work.json").read_text(), "old")
        self.assertFalse((self.cache / "portal-upload.sha256").exists())
        self.assertIn("portal: step upload_pages ", done.stdout)

    def test_portal_pages_checks_the_login_and_the_host_key_before_any_upload(self):
        os.environ["HART_RSYNC"] = str(self.bin / "rsync")
        self.addCleanup(os.environ.pop, "HART_RSYNC", None)
        self.portal_stubs(status="200")
        self.assertEqual(self.deploy("--portal-pages").returncode, 1)
        self.assertEqual(self.rsyncs(), [])
        shutil.rmtree(self.repo / "factory/status")
        (self.cache / "deploy_known_hosts").unlink()
        self.portal_stubs(known=False)
        self.assertEqual(self.deploy("--portal-pages").returncode, 1)
        self.assertEqual(self.rsyncs(), [])

    def test_portal_pages_command_line_keeps_data_out(self):
        self.portal_stubs()
        os.environ["HART_RSYNC"] = str(self.bin / "rsync")
        self.addCleanup(os.environ.pop, "HART_RSYNC", None)
        self.assertEqual(self.deploy("--portal-pages").returncode, 0)
        (line,) = self.rsyncs()
        self.assertIn("--exclude=/data/", line)
        self.assertIn("--filter=P /data/", line)
        self.assertTrue(line.endswith("/status/ nowhere.invalid:/nowhere/status/"), line)

    def test_portal_skips_quietly_while_the_last_portal_run_goes_on(self):
        self.portal_stubs()
        portal_lock = self.lock.with_name("hart-portal-deploy.lock")
        portal_lock.mkdir()
        (portal_lock / "pid").write_text(f"{os.getpid()}\n")
        done = self.deploy("--portal")
        self.assertEqual(done.returncode, 0)
        self.assertIn("the last portal run is still going; skipped", done.stderr)
        self.assertEqual(self.network(), [])

    def test_a_site_deploy_does_not_block_the_portal(self):
        self.portal_stubs()
        self.lock.mkdir()
        (self.lock / "pid").write_text(f"{os.getpid()}\n")
        os.environ["HART_RSYNC"] = str(self.bin / "rsync")
        self.addCleanup(os.environ.pop, "HART_RSYNC", None)
        done = self.deploy("--portal")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(self.lock.exists())  # the site deploy's lock is left alone

    def test_portal_copies_nothing_without_the_login(self):
        self.portal_stubs(status="200")
        os.environ["HART_RSYNC"] = str(self.bin / "rsync")
        self.addCleanup(os.environ.pop, "HART_RSYNC", None)
        done = self.deploy("--portal")
        self.assertEqual(done.returncode, 1)
        self.assertIn("answered 200, not 401 or a redirect to the passkey login", done.stderr)
        self.assertFalse(any(line.startswith("rsync") for line in self.network()))

    PASSKEY = "'302 https://www.hartrailroad.com/oauth2/start?rd=https://www.hartrailroad.com/status/'"

    def test_portal_copies_behind_the_passkey_login(self):
        self.portal_stubs(
            status=self.PASSKEY,
            start="'302 https://auth.hartrailroad.com/authorize?client_id=abc&redirect_uri=x'",
        )
        os.environ["HART_RSYNC"] = str(self.bin / "rsync")
        self.addCleanup(os.environ.pop, "HART_RSYNC", None)
        done = self.deploy("--portal")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(any(line.startswith("rsync") for line in self.network()))

    def test_portal_copies_nothing_when_the_passkey_start_does_not_hand_over(self):
        for start in ("200", "'302 https://www.hartrailroad.com/status/'", "502"):
            with self.subTest(start=start):
                if (self.repo / "factory/status").exists():
                    shutil.rmtree(self.repo / "factory/status")
                (self.tmp / "network.log").unlink(missing_ok=True)
                self.portal_stubs(status=self.PASSKEY, start=start)
                os.environ["HART_RSYNC"] = str(self.bin / "rsync")
                self.addCleanup(os.environ.pop, "HART_RSYNC", None)
                done = self.deploy("--portal")
                self.assertEqual(done.returncode, 1)
                self.assertFalse(any(line.startswith("rsync") for line in self.network()))

    def test_portal_copies_nothing_when_the_passkey_start_hands_over_to_another_provider(self):
        for start in (
            "'302 https://evil.test/authorize?client_id=a'",
            "'302 https://auth.hartrailroad.com/authorize?x=1'",
            "'302 https://auth.hartrailroad.com/other?client_id=a'",
        ):
            with self.subTest(start=start):
                if (self.repo / "factory/status").exists():
                    shutil.rmtree(self.repo / "factory/status")
                (self.tmp / "network.log").unlink(missing_ok=True)
                self.portal_stubs(status=self.PASSKEY, start=start)
                os.environ["HART_RSYNC"] = str(self.bin / "rsync")
                self.addCleanup(os.environ.pop, "HART_RSYNC", None)
                done = self.deploy("--portal")
                self.assertEqual(done.returncode, 1)
                self.assertFalse(any(line.startswith("rsync") for line in self.network()))

    def test_portal_copies_nothing_behind_the_retired_device_login(self):
        self.portal_stubs(status="'302 https://www.hartrailroad.com/device-login/?next=/status/'")
        os.environ["HART_RSYNC"] = str(self.bin / "rsync")
        self.addCleanup(os.environ.pop, "HART_RSYNC", None)
        done = self.deploy("--portal")
        self.assertEqual(done.returncode, 1)
        self.assertFalse(any(line.startswith("rsync") for line in self.network()))

    def test_portal_copies_nothing_when_the_passkey_hands_over_over_plain_http(self):
        self.portal_stubs(
            status="'302 https://www.hartrailroad.com/oauth2/start?rd=https://www.hartrailroad.com/status/'",
            start="'302 http://auth.hartrailroad.com/authorize?client_id=a'",
        )
        os.environ["HART_RSYNC"] = str(self.bin / "rsync")
        self.addCleanup(os.environ.pop, "HART_RSYNC", None)
        done = self.deploy("--portal")
        self.assertEqual(done.returncode, 1)
        self.assertFalse(any(line.startswith("rsync") for line in self.network()))

    def test_portal_copies_nothing_when_the_portal_answers_forbidden(self):
        self.portal_stubs(status="403")
        os.environ["HART_RSYNC"] = str(self.bin / "rsync")
        self.addCleanup(os.environ.pop, "HART_RSYNC", None)
        done = self.deploy("--portal")
        self.assertEqual(done.returncode, 1)
        self.assertFalse(any(line.startswith("rsync") for line in self.network()))

    def test_portal_copies_nothing_when_the_passkey_start_is_on_another_site(self):
        self.portal_stubs(
            status="'302 https://evil.test/oauth2/start?rd=x'", start="'302 https://evil.test/authorize?client_id=a'"
        )
        os.environ["HART_RSYNC"] = str(self.bin / "rsync")
        self.addCleanup(os.environ.pop, "HART_RSYNC", None)
        done = self.deploy("--portal")
        self.assertEqual(done.returncode, 1)
        self.assertFalse(any(line.startswith("rsync") for line in self.network()))

    def test_the_site_copy_leaves_status_alone(self):
        text = SCRIPT.read_text()
        self.assertIn('"$RSYNC" -az --delete --filter=\'P /status/\' "$DIST/" "$DEST"', text)

    # ---- main red (ci_pass.py --main-red) ----

    def test_a_red_main_stops_before_the_build_and_any_upload(self):
        for conclusion in ("failure", "cancelled", "timed_out"):
            with self.subTest(conclusion=conclusion):
                self.main_run(conclusion=conclusion)
                done = self.deploy()
                self.assertEqual(done.returncode, 1, done.stderr)
                self.assertIn(
                    f"STOP: main is red: the push run of .github/workflows/check.yml on main for "
                    f"{self.sha[:12]} ended {conclusion} ({URL}). Fix forward or revert first",
                    done.stderr,
                )
                self.assertFalse((self.tmp / "built").exists(), "the site was built after a red main")
                self.assertEqual([], self.network())
                self.assertFalse(self.lock.exists())

    def test_a_green_main_goes_on_to_the_build(self):
        self.main_run()
        done = self.deploy()
        self.assertEqual(done.returncode, 7, done.stderr)
        self.assertIn(f"main red check: main's push run for {self.sha[:12]} passed ({URL})", done.stdout)
        self.assertEqual([], self.network())

    def test_no_run_yet_does_not_block(self):
        (self.tmp / "runs.json").write_text(json.dumps({"total_count": 0, "workflow_runs": []}))
        done = self.deploy()
        self.assertEqual(done.returncode, 7, done.stderr)
        self.assertIn(
            f"main red check: no push run of check.yml on main for {self.sha[:12]} yet; {NOT_BLOCKING}", done.stdout
        )

    def test_a_run_still_going_does_not_block(self):
        self.main_run(status="in_progress", conclusion=None)
        done = self.deploy()
        self.assertEqual(done.returncode, 7, done.stderr)
        self.assertIn(f"is in_progress ({URL}); not waiting for it, {NOT_BLOCKING}", done.stdout)

    def test_a_gh_error_does_not_block_and_is_named(self):
        done = self.plain_run()  # no runs.json: gh fails as a logged-out gh does
        self.assertEqual(done.returncode, 7, done.stderr)
        self.assertIn(
            "main red check: could not ask GitHub (gh api -X failed (exit 1): HTTP 401: Bad credentials "
            f"(stand-in)); {NOT_BLOCKING}",
            done.stdout,
        )
        self.assertIn(
            "gh api -X GET repos/owner/repo/actions/workflows/check.yml/runs", (self.tmp / "gh.log").read_text()
        )

    def test_a_crash_of_the_check_does_not_block(self):
        """ci_pass.py --main-red that dies (an import error, exit 1) leaves the deploy going on to the build."""
        self.main_run(conclusion="failure")
        (self.repo / "tools/hosts/deploy/ci_pass.py").write_text("import not_a_module_here\n")
        done = self.deploy()
        self.assertEqual(done.returncode, 7, done.stderr)
        self.assertIn("ModuleNotFoundError", done.stderr)
        self.assertNotIn("main is red", done.stderr)

    def commit_and_push(self, path: str) -> None:
        (self.repo / path).parent.mkdir(parents=True, exist_ok=True)
        (self.repo / path).write_text("x\n")
        _git(self.repo, "add", path)
        _git(self.repo, "commit", "-q", "-m", "change")
        _git(self.repo, "push", "-q", "origin", "main")
        self.sha = _git(self.repo, "rev-parse", "HEAD")

    def test_server_config_since_the_last_deploy_waits_for_a_pending_run(self):
        self.commit_and_push("www/.htaccess")
        self.main_run(status="in_progress", conclusion=None)
        first = (self.tmp / "runs.json").read_text()
        self.main_run()
        (self.tmp / "runs.json").rename(self.tmp / "runs_next.json")
        (self.tmp / "runs.json").write_text(first)
        done = self.deploy()
        self.assertEqual(done.returncode, 7, done.stderr)
        self.assertIn("site wait: waiting for main's push run: 1 path(s) changed since the last deploy", done.stderr)
        self.assertIn("www/.htaccess (server config)", done.stderr)
        self.assertIn(f"main red check: main's push run for {self.sha[:12]} passed ({URL})", done.stdout)

    def test_a_run_still_going_when_the_wait_runs_out_stops_before_the_build(self):
        self.commit_and_push("www/scripts/portal_new.py")
        self.main_run(status="in_progress", conclusion=None)
        with unittest.mock.patch.dict(os.environ, {"HART_CI_WAIT_MINUTES": "0"}):
            done = self.deploy()
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn(f"for {self.sha[:12]} is still in_progress after 0 min ({URL})", done.stderr)
        self.assertFalse((self.tmp / "built").exists())
        self.assertEqual([], self.network())

    def test_page_text_since_the_last_deploy_does_not_wait(self):
        self.commit_and_push("www/about/index.html")
        self.main_run(status="in_progress", conclusion=None)
        done = self.deploy()
        self.assertEqual(done.returncode, 7, done.stderr)
        self.assertIn("site wait: not waiting for main's push run: none of the 1 path(s)", done.stderr)
        self.assertIn(f"is in_progress ({URL}); not waiting for it, {NOT_BLOCKING}", done.stdout)

    def portal_run(self):
        os.environ["HART_RSYNC"] = str(self.bin / "rsync")
        self.addCleanup(os.environ.pop, "HART_RSYNC", None)
        return self.deploy("--portal")

    def rsyncs(self) -> list[str]:
        return [line for line in self.network() if line.startswith("rsync")]

    def test_portal_changed_data_uploads_and_writes_the_hash(self):
        self.portal_stubs()
        done = self.portal_run()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(len(self.rsyncs()), 2)  # why: the pages, then the data
        self.assertEqual(
            len((self.cache / "portal-upload.sha256").read_text().strip()), 40
        )  # why: shasum, a SHA-1 hex digest
        (self.tmp / "payload").write_text("two")
        before = (self.cache / "portal-upload.sha256").read_text()
        self.assertEqual(self.portal_run().returncode, 0)
        self.assertEqual(len(self.rsyncs()), 3)  # why: the pages are unchanged, only the data went up
        self.assertNotEqual((self.cache / "portal-upload.sha256").read_text(), before)

    def test_portal_unchanged_skips_only_the_upload_and_still_probes(self):
        self.portal_stubs()
        self.assertEqual(self.portal_run().returncode, 0)
        (self.tmp / "network.log").unlink()
        done = self.portal_run()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("portal: unchanged since the last upload, no upload", done.stdout)
        log = self.network()
        self.assertTrue(log and all(line.startswith("curl") for line in log), log)

    def test_portal_failed_probe_still_refuses_when_nothing_changed(self):
        self.portal_stubs()
        self.assertEqual(self.portal_run().returncode, 0)
        shutil.rmtree(self.repo / "factory/status")
        self.portal_stubs(status="200")
        done = self.portal_run()
        self.assertEqual(done.returncode, 1)
        self.assertIn("answered 200", done.stderr)

    def test_portal_a_failed_upload_leaves_no_hash(self):
        self.portal_stubs()
        rsync = self.bin / "rsync"
        rsync.write_text("#!/bin/sh\nexit 23\n")
        self.assertNotEqual(self.portal_run().returncode, 0)
        self.assertFalse((self.cache / "portal-upload.sha256").exists())

    def test_portal_without_the_known_hosts_file_refuses_the_upload(self):
        self.portal_stubs(known=False)
        done = self.portal_run()
        self.assertEqual(done.returncode, 1)
        self.assertIn("deploy_known_hosts is missing or empty; the owner must create it", done.stderr)
        self.assertEqual(self.rsyncs(), [])
        self.assertTrue(any(line.startswith("curl") for line in self.network()))
        (self.cache / "deploy_known_hosts").write_text("")
        self.assertEqual(self.portal_run().returncode, 1)
        self.assertEqual(self.rsyncs(), [])

    def test_portal_ssh_options_check_the_owners_host_key_file(self):
        self.portal_stubs()
        self.assertEqual(self.portal_run().returncode, 0)
        lines = self.rsyncs()
        self.assertEqual(len(lines), 2)  # why: the pages and the data
        for line in lines:
            self.assertIn("StrictHostKeyChecking=yes", line)
            self.assertIn(f"UserKnownHostsFile={self.cache}/deploy_known_hosts", line)
            for loose in ("LogLevel", "/dev/null", "accept-new", "StrictHostKeyChecking=no"):
                self.assertNotIn(loose, line)

    def test_portal_a_changed_page_goes_up_before_the_data_even_when_the_data_is_the_same(self):
        self.portal_stubs()
        self.assertEqual(self.portal_run().returncode, 0)
        (self.tmp / "network.log").unlink()
        stub = self.repo / "factory/status/build.py"
        stub.write_text(stub.read_text().replace("write_text('x')", "write_text('y')"))
        self.assertEqual(self.portal_run().returncode, 0)
        first, second = self.rsyncs()
        self.assertIn("--exclude=/data/", first)
        self.assertIn("--include=*.json", second)

    def timed(self) -> Path:
        # why: step-timings rows (tools/hosts/deploy/timing.sh, wiki/projects/timings.md T4b): their writer and the
        # why: end row's events.py in the repo; events and rows go to this test's folder, never the shared log
        for rel in ("factory/pipeline/step_timings.sh", "factory/agent/events.py"):
            dest = self.repo / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.symlink_to(hartlib.root.REPO_ROOT / rel)
        log = self.tmp / "timings.tsv"
        env = {"HART_EVENTS_DIR": str(self.tmp / "events"), "HART_STEP_TIMINGS_LOG": str(log)}
        patch = unittest.mock.patch.dict(os.environ, {**env, "HART_RSYNC": str(self.bin / "rsync")})
        patch.start()
        self.addCleanup(patch.stop)
        return log

    def rows(self, log: Path) -> list[tuple[str, str, str]]:
        lines = log.read_text().splitlines() if log.exists() else []
        return [(cols[1], cols[2], cols[4]) for cols in (line.split("\t") for line in lines)]

    def test_a_deploy_stopped_at_the_build_writes_its_phases_and_the_whole_deploy(self):
        log = self.timed()
        done = self.deploy()
        self.assertEqual(done.returncode, 7, done.stderr)
        self.assertEqual(
            [
                ("deploy", "start", "ok"),
                ("deploy-site", "gate-main", "ok"),
                ("deploy-site", "gate-ci-wait", "ok"),
                ("deploy-site", "build", "failed"),
                ("deploy", "site", "failed"),
            ],
            self.rows(log),
        )

    def test_a_held_deploy_lock_writes_no_rows(self):
        log = self.timed()
        self.hold(self.other_deploy())
        self.assertEqual(self.deploy().returncode, 3)
        self.assertEqual([], self.rows(log))

    def test_a_finished_deploy_writes_each_phase_ok_and_the_whole_deploy(self):
        log = self.timed()
        scripts = self.repo / "www" / "scripts"
        (scripts / "prepare_site.py").write_text("import pathlib, sys\npathlib.Path(sys.argv[1]).mkdir()\n")
        (scripts / "check_portal_build.py").write_text(
            "import sys\nopen(sys.argv[sys.argv.index('--manifest') + 1], 'w').write('{}')\n"
        )
        rsync = self.bin / "rsync"
        rsync.write_text(f'#!/bin/sh\necho "rsync $*" >>"{self.tmp}/network.log"\nexit 0\n')
        done = self.deploy()
        self.assertEqual(done.returncode, 0, done.stderr)
        phases = ("gate-main", "gate-ci-wait", "build", "check", "rsync", "record")
        self.assertEqual(
            [("deploy", "start", "ok"), *[("deploy-site", p, "ok") for p in phases], ("deploy", "site", "ok")],
            self.rows(log),
        )

    def test_the_portal_writes_no_rows(self):
        log = self.timed()
        self.portal_stubs()
        self.assertEqual(self.portal_run().returncode, 0)
        self.assertEqual([], self.rows(log))


if __name__ == "__main__":
    unittest.main()
