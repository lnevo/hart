"""Shell scripts read host settings from load_env.sh in the same order as hartlib/control/hosts.py.

Order: the environment, then hart.env, then the default. Older names follow the new one.
No ssh, no MQTT: the shell only prints what it resolved.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib import root  # noqa: E402

root.use("www/scripts")
from prepare_site import PRIVATE_ADDRESS  # noqa: E402

ROOT = root.REPO_ROOT
LOAD_ENV = ROOT / "tools/env/load_env.sh"
EXAMPLE = ROOT / "tools/env/hart.env.example"
NAMES = (
    "HART_MQTT_BROKER",
    "HART_MQTT_PORT",
    "HART_JMRI_JSON",
    "HART_PI_SSH",
    "HART_PI_USERFILES",
    "HART_PI_WEB_HOST",
    "HART_WIN_SSH",
    "HART_WIN_SSH_PORT",
    "HART_WIN_USERFILES",
)
DEFAULTS_ENV = ROOT / "tools/env/defaults.env"
NO_DEFAULT = ("HART_WIN_SSH", "HART_WIN_USERFILES")
LOOPBACK = ("127.0.0.1", "localhost")


def read_defaults() -> dict[str, str]:
    """defaults.env as hartlib reads it, the same parser the Python tools use."""
    return load_hartlib_hosts().read_env_file(DEFAULTS_ENV)


# Every name load_env.sh or hartlib/control/hosts.py reads, so the caller's environment cannot leak in.
CLEAR = NAMES + ("MQTT_HOST", "HART_MQTT_HOST", "JMRI_JSON", "PI_HOST", "HART_ENV_FILE", "HART_REPO_ROOT")


def load_hartlib_hosts():
    path = ROOT / "tools/hartlib/src/hartlib/control/hosts.py"
    spec = importlib.util.spec_from_file_location("hartlib_hosts_for_shell_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def resolve(env: dict[str, str], file_text: str | None) -> dict[str, str]:
    with tempfile.TemporaryDirectory() as tmp:
        env_file = Path(tmp) / "hart.env"
        if file_text is not None:
            env_file.write_text(file_text, encoding="utf-8")
        base = {k: v for k, v in os.environ.items() if k not in CLEAR}
        base.update(env, HART_ENV_FILE=str(env_file))
        script = f'set -euo pipefail; source "{LOAD_ENV}"; ' + "; ".join(
            f'printf "%s=%s\\n" {n} "${{{n}}}"' for n in NAMES
        )
        for shell in ("/bin/bash", "bash"):
            done = subprocess.run([shell, "-c", script], env=base, capture_output=True, text=True, check=True)
            values = dict(line.split("=", 1) for line in done.stdout.splitlines())
        return values


def python_or_empty(lookup, env: dict[str, str], file_values: dict[str, str]) -> str:
    try:
        return lookup(env, file_values)
    except SystemExit:
        return ""


DEFAULTS = read_defaults()
UNSET = {**DEFAULTS, **dict.fromkeys(NO_DEFAULT, "")}


class Defaults(unittest.TestCase):
    def test_no_settings_gives_the_defaults_and_leaves_the_private_names_empty(self) -> None:
        self.assertEqual(resolve({}, None), UNSET)

    def test_example_file_changes_nothing(self) -> None:
        self.assertEqual(resolve({}, EXAMPLE.read_text(encoding="utf-8")), UNSET)

    def need(self, env: dict[str, str], names: str, file_text: str = "") -> subprocess.CompletedProcess[str]:
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / "hart.env"
            env_file.write_text(file_text, encoding="utf-8")
            base = {k: v for k, v in os.environ.items() if k not in CLEAR}
            base.update(env, HART_ENV_FILE=str(env_file))
            script = f'source "{LOAD_ENV}"; hart_need {names}; echo "rc=$?"'
            return subprocess.run(["bash", "-c", script], env=base, capture_output=True, text=True, timeout=30)

    def test_hart_need_names_an_unset_or_defaulted_setting(self) -> None:
        done = self.need({"HART_WIN_SSH": "me@win.example.invalid"}, "HART_WIN_SSH HART_MQTT_BROKER HART_WIN_USERFILES")
        self.assertEqual(done.stdout.strip(), "rc=1")
        self.assertIn(
            "HART_MQTT_BROKER HART_WIN_USERFILES not set on this machine: set it in tools/env/hart.env", done.stderr
        )
        self.assertIn("other than the one in tools/env/defaults.env", done.stderr)
        self.assertNotIn("HART_WIN_SSH", done.stderr)

    def test_hart_need_takes_the_environment_or_hart_env(self) -> None:
        self.assertEqual(self.need({"HART_MQTT_BROKER": "192.0.2.1"}, "HART_MQTT_BROKER").stdout.strip(), "rc=0")
        self.assertEqual(self.need({}, "HART_MQTT_BROKER", "HART_MQTT_BROKER=192.0.2.2\n").stdout.strip(), "rc=0")

    def test_hart_need_refuses_a_default_a_parent_script_exported(self) -> None:
        done = self.need({"HART_MQTT_BROKER": DEFAULTS["HART_MQTT_BROKER"]}, "HART_MQTT_BROKER")
        self.assertEqual(done.stdout.strip(), "rc=1")

    def test_example_documents_every_host_setting(self) -> None:
        text = EXAMPLE.read_text(encoding="utf-8")
        for name in NAMES:
            self.assertIn(name, text)


class WorktreeWithoutHartEnvReadsTheMainCheckouts(unittest.TestCase):
    def test_shell_and_hartlib(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            main, wt = Path(tmp) / "main", Path(tmp) / "wt"
            gitdir = main / ".git/worktrees/wt"
            gitdir.mkdir(parents=True)
            (gitdir / "commondir").write_text("../..\n", encoding="utf-8")
            (wt / "tools/env").mkdir(parents=True)
            (wt / ".git").write_text(f"gitdir: {gitdir}\n", encoding="utf-8")
            for name in ("load_env.sh", "defaults.env"):
                (wt / "tools/env" / name).write_text((ROOT / "tools/env" / name).read_text(encoding="utf-8"))
            (main / "tools/env").mkdir(parents=True)
            (main / "tools/env/hart.env").write_text("HART_MQTT_BROKER=192.0.2.44\n", encoding="utf-8")
            env = {k: v for k, v in os.environ.items() if k not in CLEAR}
            done = subprocess.run(
                ["bash", "-c", f'source "{wt}/tools/env/load_env.sh"; echo "$HART_MQTT_BROKER"'],
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(done.stdout.strip(), "192.0.2.44", done.stderr)
            hosts = load_hartlib_hosts()
            self.assertEqual(hosts.main_checkout(wt), main.resolve())
            self.assertIsNone(hosts.main_checkout(main))
            (wt / "tools/env/hart.env").write_text("HART_MQTT_BROKER=192.0.2.45\n", encoding="utf-8")
            done = subprocess.run(
                ["bash", "-c", f'source "{wt}/tools/env/load_env.sh"; echo "$HART_MQTT_BROKER"'],
                env=env,
                capture_output=True,
                text=True,
                timeout=30,
            )
            self.assertEqual(done.stdout.strip(), "192.0.2.45", "the worktree's own file wins")


class Order(unittest.TestCase):
    def test_environment_beats_file(self) -> None:
        got = resolve(
            {"HART_PI_SSH": "envpi", "HART_WIN_SSH_PORT": "22"},
            "HART_PI_SSH=filepi\nHART_WIN_SSH_PORT=2200\nHART_WIN_SSH=me@filewin\n",
        )
        self.assertEqual(got["HART_PI_SSH"], "envpi")
        self.assertEqual(got["HART_WIN_SSH_PORT"], "22")
        self.assertEqual(got["HART_WIN_SSH"], "me@filewin")

    def test_stale_pi_host_never_moves_the_deploy(self) -> None:
        """Deploy and pi_quit/pi_start never read PI_HOST; an exported one must not change their target."""
        self.assertEqual(resolve({"PI_HOST": "oldpi"}, None)["HART_PI_SSH"], "pi")
        self.assertEqual(resolve({"PI_HOST": "oldpi"}, "HART_PI_SSH=filepi\n")["HART_PI_SSH"], "filepi")

    def test_sts_helpers_still_put_pi_host_first(self) -> None:
        for name in ("pi_sts_update.sh", "pi_sts_pull_backups.sh"):
            text = (ROOT / "tools/hosts" / name).read_text(encoding="utf-8")
            self.assertIn('HOST="${PI_HOST:-$HART_PI_SSH}"', text, name)
        for name in ("sync_hart_package.sh", "pi_quit_panelpro.sh", "pi_start_panelpro.sh"):
            self.assertNotIn("PI_HOST:-", (ROOT / "tools/hosts" / name).read_text(encoding="utf-8"), name)

    def test_hart_env_with_forward_reference_under_set_u(self) -> None:
        """A hart.env line naming a variable set only later must not abort a set -u caller."""
        got = resolve({}, "STS_BACKUPS_DIR=$STS_DATA_ROOT/backups\nHART_PI_SSH=filepi\n")
        self.assertEqual(got["HART_PI_SSH"], "filepi")

    def test_nounset_is_restored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            env_file = Path(tmp) / "hart.env"
            env_file.write_text("X=$UNSET_LATER\n", encoding="utf-8")
            env = {k: v for k, v in os.environ.items() if k not in CLEAR}
            env["HART_ENV_FILE"] = str(env_file)
            done = subprocess.run(
                ["bash", "-c", f'set -u; source "{LOAD_ENV}"; echo "[$-]"'],
                env=env,
                capture_output=True,
                text=True,
                check=True,
            )
            self.assertIn("u", done.stdout.strip().strip("[]"))

    def test_same_answers_as_hartlib_hosts(self) -> None:
        hosts = load_hartlib_hosts()
        cases = [
            ({}, None),
            ({}, "HART_MQTT_BROKER=192.0.2.1   # comment\nHART_MQTT_PORT=1884\n"),
            ({"MQTT_HOST": "192.0.2.9"}, "HART_MQTT_BROKER=192.0.2.1\n"),
            ({"HART_MQTT_HOST": "192.0.2.8"}, None),
            ({"HART_MQTT_BROKER": "192.0.2.7", "MQTT_HOST": "192.0.2.9"}, None),
            ({}, "MQTT_HOST=192.0.2.5\n"),
            ({"JMRI_JSON": "http://192.0.2.4:12080/json"}, "HART_JMRI_JSON=http://192.0.2.3:12080/json\n"),
            ({"HART_MQTT_PORT": "1885"}, "HART_MQTT_PORT=1886\n"),
        ]
        for env, text in cases:
            with self.subTest(env=env, file=text):
                with tempfile.TemporaryDirectory() as tmp:
                    path = Path(tmp) / "hart.env"
                    file_values = {}
                    if text is not None:
                        path.write_text(text, encoding="utf-8")
                        file_values = hosts.read_env_file(path)
                    want = {
                        "HART_MQTT_BROKER": python_or_empty(hosts.mqtt_broker, env, file_values),
                        "HART_MQTT_PORT": str(hosts.mqtt_port(env, file_values)),
                        "HART_JMRI_JSON": python_or_empty(hosts.jmri_json_url, env, file_values),
                    }
                got = resolve(env, text)
                self.assertEqual({k: got[k] for k in want}, want)


class DefaultsFile(unittest.TestCase):
    """defaults.env holds every host setting load_env.sh exports, and nothing else."""

    def test_names_match(self) -> None:
        self.assertEqual(set(DEFAULTS), set(NAMES) - set(NO_DEFAULT))

    def test_plain_values_only(self) -> None:
        """No quotes, comments, $VAR or blanks in a value, so shell and Python read the same text."""
        for line in DEFAULTS_ENV.read_text(encoding="utf-8").splitlines():
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            key, sep, value = line.partition("=")
            self.assertTrue(sep and key.isidentifier(), line)
            self.assertRegex(value, r"^[^\s'\"#$]+$", line)

    def test_missing_name_stops(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            env_dir = Path(d) / "tools/env"
            env_dir.mkdir(parents=True)
            (env_dir / "load_env.sh").write_text(LOAD_ENV.read_text(encoding="utf-8"), encoding="utf-8")
            text = DEFAULTS_ENV.read_text(encoding="utf-8")
            (env_dir / "defaults.env").write_text(
                "\n".join(l for l in text.splitlines() if not l.startswith("HART_PI_SSH=")) + "\n", encoding="utf-8"
            )
            env = {k: v for k, v in os.environ.items() if k not in CLEAR}
            done = subprocess.run(
                ["bash", "-c", f'set -e; source "{env_dir}/load_env.sh"; echo "after:${{HART_PI_SSH-unset}}"'],
                capture_output=True,
                text=True,
                timeout=30,
                env=env,
            )
        self.assertNotIn("after:", done.stdout)
        self.assertIn("HART_PI_SSH has no default", done.stderr)

    def test_no_default_literal_in_load_env(self) -> None:
        text = LOAD_ENV.read_text(encoding="utf-8")
        for name, value in DEFAULTS.items():
            if len(value) > 4:  # skip short values such as pi, 1883 and 2222
                self.assertNotIn(value, text, name)

    def test_missing_defaults_file_stops(self) -> None:
        with tempfile.TemporaryDirectory() as d:
            env_dir = Path(d) / "tools/env"
            env_dir.mkdir(parents=True)
            (env_dir / "load_env.sh").write_text(LOAD_ENV.read_text(encoding="utf-8"), encoding="utf-8")
            env = {k: v for k, v in os.environ.items() if k not in CLEAR}
            done = subprocess.run(
                ["bash", "-c", f'source "{env_dir}/load_env.sh"'], capture_output=True, text=True, timeout=30, env=env
            )
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("defaults.env", done.stderr)


class NoHardCodedHosts(unittest.TestCase):
    """Mac-side shell scripts take hosts from load_env.sh, not their own literals."""

    MAC_SIDE = sorted(ROOT.glob("tools/hosts/*.sh")) + [ROOT / "ops/hart-ops/bin/pull_ops.sh"]
    LITERALS = ("/home/pi",)

    @staticmethod
    def private_literals() -> list[str]:
        # why: the Windows host name and home come only from tools/env/hart.env (unit runs force HART_WIN_SSH to an
        # why: .invalid name), so without that file only the broker from the environment is checked
        found = load_hartlib_hosts().read_env_file()
        values = {n: os.environ.get(n) or found.get(n, "") for n in ("HART_MQTT_BROKER", *NO_DEFAULT)}
        values["HART_WIN_SSH"] = found.get(
            "HART_WIN_SSH", ""
        )  # why: unit runs force an .invalid value in the environment
        win_host = values["HART_WIN_SSH"].rpartition("@")[2].split(".")[0]
        win_home = values["HART_WIN_USERFILES"].rpartition("/")[0]
        broker = values["HART_MQTT_BROKER"]
        if broker in LOOPBACK or PRIVATE_ADDRESS.fullmatch(broker):
            broker = ""
        return [v for v in (broker, win_host, win_home) if len(v) > 4]

    def test_scripts_source_load_env(self) -> None:
        for path in self.MAC_SIDE:
            if path.name in (
                "profile_tables_guard.sh",
                "panelpro_session.sh",
                "operating.sh",
                "run_panelpro_roundtrip.sh",
                "sts_dump_ok.sh",
                "mac_launch.sh",
            ):
                continue  # Mac-only helpers, the Mac PanelPro round trip and the dump check (a local file test): no host
            text = path.read_text(encoding="utf-8")
            if path.name == "sync_hart_package.sh":  # the entry point sources it through the steps' shared file
                text += (ROOT / "tools/hosts/deploy/common.sh").read_text(encoding="utf-8")
            self.assertIn("load_env.sh", text, path.name)

    def test_no_host_literals(self) -> None:
        for path in self.MAC_SIDE:
            text = path.read_text(encoding="utf-8")
            for literal in self.LITERALS:
                self.assertNotIn(literal, text, f"{path.name}: {literal}")

    def test_no_private_host_values(self) -> None:
        literals = self.private_literals()
        if not literals:
            self.skipTest("no private host settings here (tools/env/hart.env)")
        hits = [
            f"{path.name}:{n}"
            for path in self.MAC_SIDE
            for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
            if any(literal in line for literal in literals)
        ]
        self.assertFalse(hits, "a private host value (tools/env/hart.env) is in these lines")

    def test_a_loopback_or_lan_broker_is_no_private_value_and_any_other_is(self) -> None:
        settings = {"HART_WIN_SSH": "me@made-up-box.example.invalid", "HART_WIN_USERFILES": "/made/up/home/JMRI"}
        hosts = mock.Mock(**{"read_env_file.return_value": settings})
        for broker, found in (("127.0.0.1", []), ("localhost", []), ("10.1.2.3", []), ("192.0.2.1", ["192.0.2.1"])):
            env = {**settings, "HART_MQTT_BROKER": broker}
            with (
                self.subTest(broker),
                mock.patch.dict(os.environ, env),
                mock.patch.object(sys.modules[__name__], "load_hartlib_hosts", return_value=hosts),
            ):
                self.assertEqual([*found, "made-up-box", "/made/up/home"], self.private_literals())

    def test_a_windows_host_or_home_named_like_loopback_is_still_private(self) -> None:
        settings = {"HART_WIN_SSH": "me@localhost.example.invalid", "HART_WIN_USERFILES": "localhost/JMRI"}
        hosts = mock.Mock(**{"read_env_file.return_value": settings})
        with (
            mock.patch.dict(os.environ, {**settings, "HART_MQTT_BROKER": "localhost"}),
            mock.patch.object(sys.modules[__name__], "load_hartlib_hosts", return_value=hosts),
        ):
            self.assertEqual(["localhost", "localhost"], self.private_literals())

    def test_a_private_host_value_is_named_by_file_and_line_only(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "x.sh"
            script.write_text("#!/bin/sh\nssh made-up-box ls\n", encoding="utf-8")
            case = NoHardCodedHosts("test_no_private_host_values")
            case.MAC_SIDE, case.private_literals = [script], lambda: ["made-up-box"]
            result = case.run()
        [(_, said)] = result.failures
        self.assertIn("x.sh:2", said)
        self.assertNotIn("made-up-box", said)

    def test_pi_scripts_use_home(self) -> None:
        for path in sorted((ROOT / "tools/hosts/pi").glob("*.sh")) + [ROOT / "tools/hosts/pi/JMRI_CATS"]:
            lines = [l for l in path.read_text(encoding="utf-8").splitlines() if not l.lstrip().startswith("#")]
            self.assertNotIn("/home/pi", "\n".join(lines), path.name)


if __name__ == "__main__":
    unittest.main()
