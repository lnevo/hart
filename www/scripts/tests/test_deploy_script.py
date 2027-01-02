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
LOGIN_CHECK = SCRIPT.with_name("deploy_need_login.sh")
CI_PASS = hartlib.root.REPO_ROOT / "tools/hosts/deploy/ci_pass.py"
LOCK_PY = hartlib.root.REPO_ROOT / "tools/hosts/deploy/deploy_lock.py"
SKIP = hartlib.root.REPO_ROOT / "factory/agent/portal_skip.py"
URL = "https://github.com/owner/repo/actions/runs/999"
hartlib.root.use("tools/hosts/deploy", "factory/audit/tests")
from ci_pass import NOT_BLOCKING  # noqa: E402
from stand_in import stand_in  # noqa: E402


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
        for script in (SCRIPT, LOGIN_CHECK, SCRIPT.with_name("build_times_views.py")):
            shutil.copy(script, scripts / script.name)
        # why: committed, so each test's tree is clean as in a real deploy; it marks <test tmp>/built (repo's parent)
        (scripts / "prepare_site.py").write_text(
            "import pathlib, sys\n(pathlib.Path(__file__).resolve().parents[3] / 'built').touch()\nsys.exit(7)\n"
        )
        (repo / "tools/hosts/deploy").mkdir(parents=True)
        for name in ("ci_pass.py", "ci_wait.py", "site_wait.py", "site_wait.csv", "timing.sh"):
            shutil.copy(CI_PASS.parent / name, repo / "tools/hosts/deploy" / name)
        link = repo / LOCK_PY.relative_to(hartlib.root.REPO_ROOT)
        link.symlink_to(LOCK_PY)  # why: it finds factory/agent through the link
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
        for name in ("ssh", "rsync", "curl"):  # why: no test reaches a real host
            stand_in(self.bin / name, f'#!/bin/sh\necho "{name} $*" >>"{self.tmp}/network.log"\nexit 99\n')
        gh = f"""#!/bin/bash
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
"""
        stand_in(self.bin / "gh", gh)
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
        log = self.timed()
        self.hold(self.other_deploy())
        done = self.deploy()
        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertEqual([], self.rows(log))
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

    def test_status_prints_the_record(self):
        self.manifest.unlink()
        done = self.deploy("--status")
        self.assertEqual(done.returncode, 0)
        self.assertIn("No deploy record", done.stdout)

    # ---- --portal (ADR-040 amendment of 2026-11-30): the status portal, every minute from cron ----

    def portal_stubs(self, status: str = "401", start: str = "401", known: bool = True) -> None:
        """A build stub (a new "built" time each run), an rsync that logs, a curl that answers `status`."""
        (self.repo / "factory/status").mkdir(parents=True, exist_ok=True)
        (self.repo / "factory/status/build.py").write_text(
            "import pathlib, sys, time\nout = pathlib.Path(sys.argv[1]); (out / 'data').mkdir(parents=True)\n"
            "(out / 'index.html').write_text('x')\n"
            "(out / 'data' / 'samples.json').write_text('{\"samples\": []}')\n"
            "(out / 'data' / 'projects').mkdir()\n"
            "(out / 'data' / 'projects' / 'one.json').write_text('{}')\n"
            "(out / 'data' / 'netdata.json').write_text('{}')\n"
            f"p =pathlib.Path({str(self.tmp / 'payload')!r})\n"
            "body = p.read_text() if p.exists() else 'one'\n"
            '(out / \'data\' / \'work-light.json\').write_text(\'{"built": "%s", "v": "%s"}\' % (time.time_ns(), body))\n'
        )
        if known:
            (self.cache / "deploy_known_hosts").write_text("server.invalid ssh-ed25519 AAAA\n")
        stand_in(self.bin / "rsync", f'#!/bin/sh\necho "rsync $*" >>"{self.tmp}/network.log"\nexit 0\n')
        self.curl_answers(status, start)

    def curl_answers(self, status: str, start: str = "401") -> None:
        stand_in(
            self.bin / "curl",
            f'#!/bin/sh\necho "curl $*" >>"{self.tmp}/network.log"\n'
            f'case "$*" in *oauth2/start*) printf {start} ;; *) printf {status} ;; esac\n',
        )

    def test_portal_copies_only_status_and_skips_the_site_gates_and_locks(self):
        self.portal_stubs()
        self.push_from_elsewhere()  # behind origin/main: a site deploy would stop; the portal does not look
        log = self.timed()
        self.hold(self.other_deploy())  # why: a site deploy is running: it holds both locks, and the portal goes on
        self.lock.mkdir()
        (self.lock / "pid").write_text(f"{os.getpid()}\n")
        done = self.portal_run()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([("portal", "run", "ok")], self.rows(log))
        curl, pages, line, admin_curl, admin, projects = self.network()
        # why: the first run has no pages hash, so the pages go up before the data
        self.assertTrue(pages.endswith("/status/ nowhere.invalid:/nowhere/status/"), pages)
        self.assertIn("https://www.hartrailroad.com/status/", curl)
        self.assertTrue(
            line.startswith("rsync -az ")
            and " --delete " in line
            and line.endswith("/net-data/ nowhere.invalid:/nowhere/status/data/"),
            line,
        )
        # why: then the work files go to admin/data/, by name, once admin/ asks for a login
        self.assertIn("https://www.hartrailroad.com/admin/", admin_curl)
        self.assertTrue(admin.endswith("/status/data/ nowhere.invalid:/nowhere/admin/data/"), admin)
        self.assertIn(" --delete --include=work-light.json ", admin)
        self.assertNotIn("netdata", admin)
        self.assertTrue(projects.endswith("/data/projects/ nowhere.invalid:/nowhere/admin/data/projects/"), projects)
        for sent in (pages, line, admin, projects):
            self.assertIn("StrictHostKeyChecking=yes", sent)
            self.assertIn(f"UserKnownHostsFile={self.cache}/deploy_known_hosts", sent)
            for loose in ("LogLevel", "/dev/null", "accept-new", "StrictHostKeyChecking=no"):
                self.assertNotIn(loose, sent)
        self.assertFalse((self.tmp / "built").exists())  # the site build never ran
        self.assertTrue(self.lock.exists())  # the site deploy's lock is left alone
        # why: report cards are not scored; the cron run starts no daily scoring and says nothing of it
        self.assertNotIn("daily run", done.stderr)

    def test_portal_cron_skips_the_build_while_its_inputs_are_unchanged(self):
        # why: factory/agent/portal_skip.py exits 3 and the run ends before the build and the upload
        self.portal_stubs()
        link = self.repo / SKIP.relative_to(hartlib.root.REPO_ROOT)
        link.parent.mkdir(parents=True, exist_ok=True)
        link.symlink_to(SKIP)
        os.environ["HART_RSYNC"] = str(self.bin / "rsync")
        self.addCleanup(os.environ.pop, "HART_RSYNC", None)
        os.environ["HART_PORTAL_NO_SAMPLE"] = "1"  # why: the skip's host-load sample would probe the real hosts
        self.addCleanup(os.environ.pop, "HART_PORTAL_NO_SAMPLE", None)
        netdata = self.tmp / "netdata.json"
        os.environ["HART_NETDATA"] = str(netdata)
        self.addCleanup(os.environ.pop, "HART_NETDATA", None)
        first = self.deploy("--portal")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertIn("portal: step build ", first.stdout)
        sent = len(self.network())
        second = self.deploy("--portal")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("build skipped this minute", second.stdout)
        self.assertNotIn("portal: step build ", second.stdout)
        self.assertEqual(sent, len(self.network()))
        netdata.write_text("{}")  # why: the network data alone changed, so that file goes up and nothing is built
        for uploads in (1, 0):
            sent = len(self.network())
            third = self.deploy("--portal")
            self.assertEqual(third.returncode, 0, third.stderr)
            self.assertNotIn("portal: step build ", third.stdout)
            self.assertEqual(uploads, sum(f"{netdata} " in line for line in self.network()[sent:]))

    def local_rsync(self) -> None:
        # why: the real rsync runs with the ssh option dropped and the server mapped to self.tmp/server
        stand_in(
            self.bin / "rsync",
            "#!/bin/bash\nargs=()\nwhile [[ $# -gt 0 ]]; do\n"
            '  if [[ "$1" == -e ]]; then shift 2; continue; fi\n'
            f'  args+=("${{1/nowhere.invalid:\\/nowhere\\//{self.tmp}/server/}}"); shift\n'
            f'done\nexec "{shutil.which("rsync")}" "${{args[@]}}"\n',
        )

    def server_files(self) -> set[str]:
        root = self.tmp / "server"
        return {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()}

    def seed_server(self) -> None:
        names = ("status/index.html", "status/old.html", "status/data/work.json", "status/data/gone.json")
        for name in (
            *names,
            "status/data/keep.txt",
            "admin/data/build-times.json",
            "admin/data/news.json",
            "admin/data/work-light.json",
            "admin/data/projects/gone.json",
        ):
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
        # why: status/data/ keeps the network's file and no other .json: work.json and gone.json go, pages and other files stay
        self.assertEqual(
            self.server_files(),
            {
                "status/index.html",
                "status/old.html",
                "status/data/netdata.json",
                "status/data/keep.txt",
                "admin/data/work-light.json",
                "admin/data/projects/one.json",
                "admin/data/build-times.json",
            },
        )
        # why: news.json, a work file the build did not make, is deleted; the file others send is untouched
        self.assertEqual((self.tmp / "server/admin/data/build-times.json").read_text(), "old")
        self.assertIn('"v": "two"', (self.tmp / "server/admin/data/work-light.json").read_text())
        self.assertEqual((self.tmp / "server/status/index.html").read_text(), "old")  # why: the page is not sent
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
            {
                "status/index.html",
                "status/data/work.json",
                "status/data/gone.json",
                "status/data/keep.txt",
                "admin/data/build-times.json",
                "admin/data/news.json",
                "admin/data/work-light.json",
                "admin/data/projects/gone.json",
            },
        )
        self.assertEqual((self.tmp / "server/status/index.html").read_text(), "x")
        self.assertEqual((self.tmp / "server/status/data/work.json").read_text(), "old")
        self.assertIn("portal: step upload_pages ", done.stdout)

    def test_portal_pages_checks_the_login_and_the_host_key_before_any_upload(self):
        os.environ["HART_RSYNC"] = str(self.bin / "rsync")
        self.addCleanup(os.environ.pop, "HART_RSYNC", None)
        self.portal_stubs(status="200")
        self.assertEqual(self.deploy("--portal-pages").returncode, 1)
        self.assertEqual(self.rsyncs(), [])
        (self.cache / "deploy_known_hosts").write_text("")
        self.portal_stubs(known=False)
        self.assertEqual(self.deploy("--portal-pages").returncode, 1)
        self.assertEqual(self.rsyncs(), [])

    def test_portal_skips_quietly_while_the_last_portal_run_goes_on(self):
        self.portal_stubs()
        portal_lock = self.lock.with_name("hart-portal-deploy.lock")
        portal_lock.mkdir()
        (portal_lock / "pid").write_text(f"{os.getpid()}\n")
        done = self.deploy("--portal")
        self.assertEqual(done.returncode, 0)
        self.assertIn("the last portal run is still going; skipped", done.stderr)
        self.assertEqual(self.network(), [])

    def test_portal_copies_nothing_without_the_login(self):
        # why: NeedLoginTest has every answer that is no login; this run shows the portal stops on one
        self.portal_stubs(status="200")
        done = self.portal_run()
        self.assertEqual(done.returncode, 1)
        self.assertIn("not 401 or a redirect to the passkey login", done.stderr)
        self.assertEqual([], self.rsyncs())

    PASSKEY = "'302 https://www.hartrailroad.com/oauth2/start?rd=https://www.hartrailroad.com/status/'"

    def test_a_missing_login_check_file_stops_the_site_and_the_portal(self):
        self.portal_stubs()
        self.build_passes()
        (self.repo / "www" / "scripts" / LOGIN_CHECK.name).unlink()
        for args in ((), ("--portal",), ("--portal-pages",)):
            with self.subTest(args):
                done = self.deploy(*args)
                self.assertEqual(done.returncode, 1, done.stderr)
                self.assertIn(f"/www/scripts/{LOGIN_CHECK.name} is missing; it holds the login check", done.stderr)
                self.assertEqual([], self.network())
                self.assertFalse(self.lock.exists())

    def test_an_empty_login_check_file_stops_though_a_need_login_is_inherited(self):
        self.portal_stubs()
        self.build_passes()
        (self.repo / "www" / "scripts" / LOGIN_CHECK.name).write_text("")
        # why: BASH_ENV gives the script's bash the function an `export -f` would, under any bash version
        inherited = self.tmp / "inherited.sh"
        inherited.write_text("need_login() { :; }\nexport -f need_login\n")
        program = self.bin / "need_login"
        program.write_text("#!/bin/sh\nexit 0\n")
        program.chmod(0o755)
        with unittest.mock.patch.dict(os.environ, {"BASH_ENV": str(inherited)}):
            for args in ((), ("--portal",), ("--portal-pages",)):
                with self.subTest(args):
                    done = self.deploy(*args)
                    self.assertEqual(done.returncode, 1, done.stderr)
                    self.assertIn(f"/www/scripts/{LOGIN_CHECK.name} does not define need_login", done.stderr)
                    self.assertEqual([], self.network())
                    self.assertFalse(self.lock.exists())

    def test_portal_copies_behind_the_passkey_login(self):
        self.portal_stubs(
            status=self.PASSKEY,
            start="'302 https://auth.hartrailroad.com/authorize?client_id=abc&redirect_uri=x'",
        )
        done = self.portal_run()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(any(line.startswith("rsync") for line in self.network()))

    # ---- main red (ci_pass.py --main-red) ----

    def test_a_red_main_stops_before_the_build_and_any_upload(self):
        # why: test_ci_pass_main_red.py has the other conclusions, a run still going and no run yet
        self.main_run(conclusion="failure")
        done = self.deploy()
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn(
            f"STOP: main is red: the push run of .github/workflows/check.yml on main for "
            f"{self.sha[:12]} ended failure ({URL}). Fix forward or revert first",
            done.stderr,
        )
        self.assertFalse((self.tmp / "built").exists(), "the site was built after a red main")
        self.assertEqual([], self.network())
        self.assertFalse(self.lock.exists())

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

    def test_portal_sends_the_pages_only_when_changed_and_probes_the_login_every_run(self):
        self.portal_stubs()
        pages_hash = self.cache / "portal-pages-upload.sha256"

        def run() -> list[str]:
            (self.tmp / "network.log").unlink(missing_ok=True)
            self.done = self.portal_run()
            self.assertTrue(any(line.startswith("curl") for line in self.network()))
            return self.rsyncs()

        self.assertEqual(len(run()), 4)  # why: the pages, then the data for status/, admin/ and admin/data/projects/
        self.assertEqual(self.done.returncode, 0, self.done.stderr)
        first = pages_hash.read_text()
        self.assertEqual(len(first.strip()), 40)  # why: shasum, a SHA-1 hex digest
        data, admin, _ = run()
        self.assertIn("--include=*.json", data)
        self.assertIn("/admin/data/", admin)
        stub = self.repo / "factory/status/build.py"
        stub.write_text(stub.read_text().replace("write_text('x')", "write_text('y')"))
        pages, data, _, _ = run()  # why: a changed page goes up before the data
        self.assertIn("--exclude=/data/", pages)
        self.assertIn("--include=*.json", data)
        self.assertNotEqual(pages_hash.read_text(), first)
        self.portal_stubs(status="200")
        self.assertEqual([], run())  # why: an open portal is refused
        self.assertEqual(self.done.returncode, 1)
        self.assertIn("answered 200", self.done.stderr)

    def test_portal_a_failed_upload_leaves_no_hash(self):
        self.portal_stubs()
        stand_in(self.bin / "rsync", "#!/bin/sh\nexit 23\n")
        self.assertNotEqual(self.portal_run().returncode, 0)
        self.assertFalse((self.cache / "portal-pages-upload.sha256").exists())

    def test_portal_without_the_known_hosts_file_refuses_the_upload(self):
        self.portal_stubs(known=False)
        done = self.portal_run()
        self.assertEqual(done.returncode, 1)
        self.assertIn("deploy_known_hosts is missing or empty; the owner must create it", done.stderr)
        self.assertEqual(self.rsyncs(), [])
        self.assertTrue(any(line.startswith("curl") for line in self.network()))

    def timed(self) -> Path:
        # why: step-timings rows (tools/hosts/deploy/timing.sh, archive/history/wiki/projects/timings.md T4b): their writer and the
        # why: end row's deploy_row.py in the repo; events and rows go to this test's folder, never the shared log
        for rel in ("factory/pipeline/step_timings.sh", "tools/hosts/deploy/deploy_row.py"):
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

    def test_a_finished_deploy_writes_each_phase_ok_and_the_whole_deploy(self):
        log = self.timed()
        self.build_passes()
        self.curl_answers("401")
        done = self.deploy()
        self.assertEqual(done.returncode, 0, done.stderr)
        (sent,) = self.rsyncs()
        self.assertIn("--delete --filter=P /status/ ", sent)  # why: the site copy leaves the portal alone
        self.assertIn(" --filter=P /admin/data/build-times.json ", sent)  # why: a build with no feed keeps the live one
        self.assertIn(" --filter=P /admin/data/projects/*** ", sent)
        phases = ("gate-main", "gate-ci-wait", "build", "check", "rsync", "record")
        self.assertEqual(
            [("deploy", "start", "ok"), *[("deploy-site", p, "ok") for p in phases], ("deploy", "site", "ok")],
            self.rows(log),
        )

    def test_feed_sends_the_three_feed_files_and_only_behind_the_login(self):
        os.environ["HART_RSYNC"] = str(self.bin / "rsync")
        self.addCleanup(os.environ.pop, "HART_RSYNC", None)
        feed = self.repo / "www/admin/data/build-times.json"
        self.portal_stubs()
        missing = self.deploy("--feed")
        self.assertEqual(missing.returncode, 1)
        self.assertIn("feed: not sent", missing.stderr)
        feed.parent.mkdir(parents=True, exist_ok=True)
        feed.write_text('{"built": "2027-01-02T00:00:00Z", "series": []}')
        for answer, copies in (("200", 0), ("401", 1)):
            self.portal_stubs(status=answer)
            sent = len(self.network())
            done = self.deploy("--feed")
            self.assertEqual(done.returncode, 1 - copies, done.stderr)
            lines = [ln for ln in self.network()[sent:] if "build-times.json" in ln]
            self.assertEqual(len(lines), copies, lines)
            for name in ("build-times-hq.json", "code-size.json"):
                self.assertEqual(name in "".join(lines), bool(copies), name)
            self.assertNotIn("--delete", "".join(lines))

    # ---- the site deploy asks /admin/ for a login before it copies ----

    ADMIN = "https://www.hartrailroad.com/admin/"

    def build_passes(self) -> None:
        """A build and check that pass, and an rsync that logs, so a site deploy reaches the copy."""
        scripts = self.repo / "www" / "scripts"
        (scripts / "prepare_site.py").write_text("import pathlib, sys\npathlib.Path(sys.argv[1]).mkdir()\n")
        (scripts / "check_portal_build.py").write_text(
            "import sys\nopen(sys.argv[sys.argv.index('--manifest') + 1], 'w').write('{}')\n"
        )
        stand_in(self.bin / "rsync", f'#!/bin/sh\necho "rsync $*" >>"{self.tmp}/network.log"\nexit 0\n')
        os.environ["HART_RSYNC"] = str(self.bin / "rsync")
        self.addCleanup(os.environ.pop, "HART_RSYNC", None)

    def test_the_site_deploy_copies_nothing_without_the_admin_login(self):
        # why: NeedLoginTest has every answer that is no login; this run shows the site copy stops on one
        self.build_passes()
        before = self.manifest.read_text()
        self.curl_answers("200")
        done = self.deploy()
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn(f"Refusing to deploy: {self.ADMIN} answered 200", done.stderr)
        self.assertEqual([], self.rsyncs())
        self.assertEqual(before, self.manifest.read_text())
        self.assertFalse(self.lock.exists())

    def test_the_site_deploy_copies_behind_the_admin_login(self):
        self.build_passes()
        start = "'302 https://auth.hartrailroad.com/authorize?client_id=abc&redirect_uri=x'"
        self.curl_answers(self.PASSKEY.replace("/status/", "/admin/"), start)
        done = self.deploy()
        self.assertEqual(done.returncode, 0, done.stderr)
        first, second, sent = self.network()
        self.assertTrue(first.endswith(f" {self.ADMIN}"), first)
        self.assertIn("/oauth2/start?rd=", second)
        self.assertTrue(sent.startswith("rsync "), sent)

    def test_the_admin_address_can_be_set_for_the_tests(self):
        self.build_passes()
        self.curl_answers("200")
        with unittest.mock.patch.dict(os.environ, {"HART_ADMIN_URL": "https://site.invalid/admin/"}):
            done = self.deploy()
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("Refusing to deploy: https://site.invalid/admin/ answered 200", done.stderr)


SITE = "https://www.hartrailroad.com"
STATUS, ADMIN_PAGE = f"{SITE}/status/", f"{SITE}/admin/"
TO_START = f"302 {SITE}/oauth2/start?rd={STATUS}"
TO_START_ADMIN = f"302 {SITE}/oauth2/start?rd={ADMIN_PAGE}"
HAND_OVER = "302 https://auth.hartrailroad.com/authorize?client_id=abc&redirect_uri=x"


class NeedLoginTest(unittest.TestCase):
    """need_login (deploy_need_login.sh) against a table of answers: one bash process, curl a shell function."""

    # why: (case, address, its answer, curl's exit for it, the passkey start's answer, the code the refusal names,
    # why: None where the login is asked for). The portal and /admin/ hold LAN addresses.
    TABLE = (
        ("status 401", STATUS, "401 ", 0, "", None),
        ("admin 401", ADMIN_PAGE, "401 ", 0, "", None),
        ("status behind the passkey", STATUS, TO_START, 0, HAND_OVER, None),
        ("admin behind the passkey", ADMIN_PAGE, TO_START_ADMIN, 0, HAND_OVER, None),
        ("a start that answers 401", STATUS, TO_START, 0, "401 ", None),
        ("open", STATUS, "200 ", 0, "401 ", "200"),
        ("admin open", ADMIN_PAGE, "200 ", 0, "401 ", "200"),
        ("forbidden", STATUS, "403 ", 0, "401 ", "403"),
        ("the retired device login", STATUS, f"302 {SITE}/device-login/?next=/status/", 0, "401 ", "302"),
        ("a start on another site", STATUS, "302 https://evil.test/oauth2/start?rd=x", 0, HAND_OVER, "302"),
        ("a start that does not hand over", STATUS, TO_START, 0, "200 ", "200"),
        ("admin start does not hand over", ADMIN_PAGE, TO_START_ADMIN, 0, "200 ", "200"),
        ("another provider", STATUS, TO_START, 0, "302 https://evil.test/authorize?client_id=a", "302"),
        ("admin another provider", ADMIN_PAGE, TO_START_ADMIN, 0, "302 https://evil.test/authorize?client_id=a", "302"),
        ("no client", STATUS, TO_START, 0, "302 https://auth.hartrailroad.com/authorize?x=1", "302"),
        ("another path", STATUS, TO_START, 0, "302 https://auth.hartrailroad.com/other?client_id=a", "302"),
        ("plain http", STATUS, TO_START, 0, "302 http://auth.hartrailroad.com/authorize?client_id=a", "302"),
        ("no answer", ADMIN_PAGE, "", 0, "401 ", ""),
        ("curl failed", ADMIN_PAGE, "000 ", 7, "401 ", "000"),
    )

    # why: each case runs in a subshell under the deploy's own set -euo pipefail, since need_login exits
    DRIVER = r"""
source "$1"
curl() {
  local url; for url; do :; done
  echo "$*" >>"$CALLS"
  if [[ "$url" == */oauth2/start* ]]; then printf '%s' "$ROW_START"; return 0; fi
  printf '%s' "$ROW_ANSWER"; return "$ROW_RC"
}
# why: the ROW_ names, since a function sees its caller's locals and need_login has answer and start
n=0
while IFS=$'\x1f' read -r ROW_URL ROW_WHAT ROW_ANSWER ROW_RC ROW_START; do
  CALLS="$2/$n.calls"
  (set -euo pipefail; need_login "$ROW_URL" "$ROW_WHAT"; echo "went on") >"$2/$n.out" 2>"$2/$n.err"
  echo "$?" >"$2/$n.exit"
  n=$((n + 1))
done
"""

    def test_the_table_of_answers(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        what = {STATUS: "copy the portal", ADMIN_PAGE: "deploy"}
        rows = "".join(
            "\x1f".join((url, what[url], answer, str(rc), start)) + "\n" for _, url, answer, rc, start, _ in self.TABLE
        )
        done = subprocess.run(
            ["bash", "-c", self.DRIVER, "need_login", str(LOGIN_CHECK), str(tmp)],
            input=rows,
            capture_output=True,
            text=True,
        )
        self.assertEqual((0, ""), (done.returncode, done.stderr))
        flags = "-s -o /dev/null -m 15 -w %{http_code} %{redirect_url} "
        for n, (name, url, answer, _, _, code) in enumerate(self.TABLE):
            with self.subTest(name):
                got = [(tmp / f"{n}.{kind}").read_text() for kind in ("exit", "out", "err")]
                if code is None:
                    self.assertEqual(["0\n", "went on\n", ""], got)
                else:
                    refusal = (
                        f"Refusing to {what[url]}: {url} answered {code}, not 401 or a redirect to the passkey login "
                        "(its login is missing).\n"
                    )
                    self.assertEqual(["1\n", "", refusal], got)
                # why: only a redirect to the site's own passkey start is followed, once
                followed = [answer.removeprefix("302 ")] if answer.startswith(f"302 {SITE}/oauth2/start?") else []
                self.assertEqual([flags + u for u in (url, *followed)], (tmp / f"{n}.calls").read_text().splitlines())


if __name__ == "__main__":
    unittest.main()
