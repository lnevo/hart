"""hartlib's paths modules: one checkout, one layout, the old name split by owner, and a check that the old shims are gone."""

import importlib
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

import hartlib.root  # noqa: E402
from hartlib.layout import devices  # noqa: E402
from hartlib.control import paths as K  # noqa: E402
from hartlib.core import paths as C  # noqa: E402
from hartlib.layout import paths as L  # noqa: E402
from hartlib.ops import paths as O  # noqa: E402

CHECKOUT = hartlib.root.find_root(__file__)


class CheckoutTest(unittest.TestCase):
    def test_root_is_the_checkout_holding_hartlib(self):
        self.assertEqual(C.REPO_ROOT, CHECKOUT)
        self.assertTrue(L.TABLES_XML.is_file())
        self.assertTrue(devices.MASTER.is_file())
        self.assertTrue(L.WIRING.is_file())
        self.assertTrue(L.SIGNAL_HEAD_PLAN.is_file())
        self.assertEqual(L.TABLES_XML, CHECKOUT / "jmri/layouts/hart/output/tables.xml")

    def test_env_roots_do_not_move_paths(self):
        # One answer for where files live: this checkout, so a worktree never reads main's.
        env = {"HART_REPO_ROOT": "/x/repo", "HART_RUNTIME_ROOT": "/y", "HART_CAR_IMAGES_FINAL": ""}
        with mock.patch.dict(os.environ, env):
            fresh = importlib.reload(L)
            self.assertEqual(fresh.REPO_ROOT, CHECKOUT)
            self.assertEqual(fresh.TABLES_XML, CHECKOUT / "jmri/layouts/hart/output/tables.xml")
            self.assertTrue(str(importlib.reload(O).car_images_final()).startswith(str(CHECKOUT)))
            self.assertFalse(hasattr(fresh, "runtime_root"))

    def test_rel(self):
        self.assertEqual(C.rel(L.TABLES_XML), "jmri/layouts/hart/output/tables.xml")
        self.assertEqual(C.rel("/nowhere/x"), "/nowhere/x")


class CarImagesTest(unittest.TestCase):
    """Moved from tools/audit/tests/test_hart_paths.py: no retired ~/Desktop/HART (ADR-007)."""

    def test_defaults_to_repo_copy(self):
        with mock.patch.dict(os.environ, {"HART_CAR_IMAGES_FINAL": ""}):
            self.assertEqual(O.car_images_final(), CHECKOUT / "ops/car-cards/car-images/CarImagesFinal")
            self.assertNotIn("Desktop/HART", str(O.car_images_final()))

    def test_env_override_still_wins(self):
        with mock.patch.dict(os.environ, {"HART_CAR_IMAGES_FINAL": "/tmp/elsewhere"}):
            self.assertEqual(O.car_images_final(), Path("/tmp/elsewhere").resolve())


class LayoutPathsTest(unittest.TestCase):
    KEYS = {
        "layout_dir",
        "anyrail",
        "authoritative",
        "output",
        "excel",
        "merge",
        "nx_pairs",
        "working",
        "style_defaults",
    }

    def test_keys_and_values(self):
        got = L.layout_paths()
        self.assertEqual(set(got), self.KEYS)
        self.assertEqual(Path(got["authoritative"]), L.TABLES_XML)
        self.assertTrue(got["output"].endswith("hart_blocked.xml"))
        self.assertTrue(Path(got["anyrail"]).is_file())
        self.assertTrue(Path(got["style_defaults"]).is_file())
        self.assertFalse(any(k.startswith("dispatcher") for k in got))

    def test_layout_is_pinned_to_hart(self):
        self.assertEqual(L.LAYOUT, "hart")
        self.assertTrue(L.layout_paths("other")["layout_dir"].endswith("layouts/other"))


class ShimsGoneTest(unittest.TestCase):
    def test_old_path_modules_are_gone(self):
        # Their callers moved onto hartlib; nothing may come back to them.
        for old in ("tools/ops/lib/hart_paths.py", "tools/ops/lib/hart_hosts.py", "jmri/layout_paths.py"):
            self.assertFalse((CHECKOUT / old).exists(), old)


class BootstrapTest(unittest.TestCase):
    """The two lines from README.md that scripts copy."""

    SNIPPET = (
        "import sys\n"
        "from pathlib import Path\n"
        'sys.path[:0] = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents\n'
        '                if (p / "tools/hartlib/src").is_dir()][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")\n'
        "from hartlib.core import paths  # noqa: E402\n"
        "print(paths.REPO_ROOT)\n"
    )

    def run_script(self, where):
        import subprocess
        import tempfile

        # A folder of its own, so two runs at once do not share one probe.py.
        with tempfile.TemporaryDirectory(dir=where) as d:
            script = Path(d) / "probe.py"
            script.write_text(self.SNIPPET, encoding="utf-8")
            return subprocess.run([sys.executable, "-I", str(script)], capture_output=True, text=True, timeout=30)

    def test_readme_holds_the_snippet(self):
        readme = (CHECKOUT / "tools/hartlib/README.md").read_text(encoding="utf-8")
        for line in self.SNIPPET.splitlines()[2:4]:
            self.assertIn(line, readme)

    def test_finds_this_checkout(self):
        # Inside the checkout, but in a folder git ignores (__pycache__/), so check.sh's other jobs
        # (the deploy test compares git status) never see an untracked probe.py.
        where = CHECKOUT / "tools/hartlib/tests/__pycache__"
        where.mkdir(exist_ok=True)
        done = self.run_script(where)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), str(CHECKOUT))

    def test_clear_message_outside_a_checkout(self):
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            done = self.run_script(d)
        self.assertEqual(done.returncode, 1)
        self.assertIn("no tools/hartlib/src above", done.stderr)
        self.assertNotIn("StopIteration", done.stderr)


class PinnedLayout(unittest.TestCase):
    def test_stale_jmri_layout_does_not_move_paths(self) -> None:
        import subprocess
        import sys as _sys

        src = str(Path(L.__file__).resolve().parents[2])
        out = subprocess.run(
            [
                _sys.executable,
                "-c",
                "import sys; sys.path.insert(0, sys.argv[1]); "
                "from hartlib.layout import paths; print(paths.LAYOUT, paths.TABLES_XML)",
                src,
            ],
            env={**os.environ, "JMRI_LAYOUT": "linear5"},
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertTrue(out.stdout.startswith("hart "), out.stdout)
        self.assertIn("jmri/layouts/hart/output/tables.xml", out.stdout)


class TablesOverrideTest(unittest.TestCase):
    """HART_TABLES points TABLES_XML at another file for checks (the LE cut-over candidate)."""

    def probe(self, value, home=None):
        import subprocess

        src = str(Path(L.__file__).resolve().parents[2])
        env = {k: v for k, v in os.environ.items() if k != "HART_TABLES"}
        if home is not None:
            env["HOME"] = str(home)
        if value is not None:
            env["HART_TABLES"] = value
        return subprocess.run(
            [
                sys.executable,
                "-c",
                "import sys; sys.path.insert(0, sys.argv[1]); from hartlib.layout import paths; "
                "print(paths.TABLES_XML); print(paths.REPO_TABLES_XML); print(paths.TABLES_OVERRIDDEN); "
                "print(paths.layout_paths()['authoritative'])",
                src,
            ],
            env=env,
            capture_output=True,
            text=True,
        )

    def test_unset_is_the_checkout_file(self):
        out = self.probe(None)
        self.assertEqual(0, out.returncode, out.stderr)
        tables_xml, repo, overridden, auth = out.stdout.split("\n")[:4]
        self.assertEqual(tables_xml, repo)
        self.assertEqual("False", overridden)
        self.assertEqual(auth, repo)

    def test_set_points_at_the_file_but_not_the_repo_path(self):
        import tempfile

        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "tables.xml"
            f.write_text("<layout-config/>")
            out = self.probe(str(f))
        self.assertEqual(0, out.returncode, out.stderr)
        tables_xml, repo, overridden, auth = out.stdout.split("\n")[:4]
        self.assertEqual(str(f.resolve()), tables_xml)
        self.assertEqual(str(CHECKOUT / "jmri/layouts/hart/output/tables.xml"), repo)
        self.assertEqual("True", overridden)
        self.assertEqual(tables_xml, auth)

    def test_missing_file_and_profile_are_refused(self):
        out = self.probe("/nowhere/tables.xml")
        self.assertNotEqual(0, out.returncode)
        self.assertIn("HART_TABLES=/nowhere/tables.xml: no such file", out.stderr)
        import tempfile

        with tempfile.TemporaryDirectory() as home:
            profile = Path(home) / "JMRI_UserFiles" / "tables.xml"
            profile.parent.mkdir()
            profile.write_text("<layout-config/>")
            out = self.probe(str(profile), home=home)
        self.assertNotEqual(0, out.returncode)
        self.assertIn("is in the JMRI profile", out.stderr)


class SharedFoldersTest(unittest.TestCase):
    """Caches and pulled Stores live in the main checkout, gitignored, shared by every worktree."""

    def ignored(self, path):
        """Whether this checkout's .gitignore ignores `path` (taken relative to the main checkout, which holds
        the same tracked .gitignore; the main checkout itself may be a bare repo's parent on a build host)."""
        rel = path.relative_to(C.main_checkout())
        return subprocess.run(["git", "-C", str(C.REPO_ROOT), "check-ignore", "-q", str(rel)]).returncode == 0

    def test_defaults_are_in_the_main_checkout_and_git_ignored(self):
        with mock.patch.dict(os.environ, {"HART_CACHE_DIR": ""}):
            cache = C.cache_dir("schematic")
        main = C.main_checkout()
        self.assertEqual(main / ".cache/hart/schematic", cache)
        self.assertTrue(self.ignored(cache))
        self.assertEqual(main / "media/pulled-stores", K.pulled_stores_dir())
        self.assertTrue(
            self.ignored(C.main_checkout() / "media")
        )  # media/ is a link in a worktree: ask about the folder itself

    def test_the_override_moves_the_cache_base(self):
        with mock.patch.dict(os.environ, {"HART_CACHE_DIR": "/x/c"}):
            self.assertEqual(Path("/x/c/web-jpeg"), C.cache_dir("web-jpeg"))

    def test_pulled_stores_dir_honours_the_override_and_refuses_a_worktree_or_unignored_folder(self):
        with tempfile.TemporaryDirectory() as tmp:
            with mock.patch.dict(os.environ, {"HART_PULLED_DIR": str(Path(tmp) / "kept")}):
                self.assertEqual(Path(tmp) / "kept", K.pulled_stores_dir())  # outside every checkout
            inside = C.REPO_ROOT / "jmri/layouts/hart/output/pulled-test/kept"  # not ignored
            with mock.patch.dict(os.environ, {"HART_PULLED_DIR": str(inside)}):
                with self.assertRaises(ValueError):
                    K.pulled_stores_dir()
            self.assertFalse(inside.parent.exists())
        with mock.patch.dict(os.environ, {"HART_PULLED_DIR": ""}):
            self.assertEqual(C.main_checkout() / "media/pulled-stores", K.pulled_stores_dir())

    def test_a_linked_worktree_folder_is_refused(self):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_GLOBAL="/dev/null", GIT_CONFIG_SYSTEM="/dev/null")

        def git(*args):
            subprocess.run(
                ["git", "-c", "commit.gpgsign=false", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                check=True,
                env=env,
                capture_output=True,
            )

        with tempfile.TemporaryDirectory() as tmp:
            main, work = Path(tmp).resolve() / "main", Path(tmp).resolve() / "work"
            git("init", "-q", str(main))
            git("-C", str(main), "commit", "-q", "--allow-empty", "-m", "x")
            git("-C", str(main), "worktree", "add", "-q", str(work), "-b", "t")
            self.assertEqual(main, C.main_checkout(work))
            with mock.patch.dict(os.environ, {"HART_PULLED_DIR": str(work / "media/stores")}):
                with self.assertRaises(ValueError) as stop:
                    K.pulled_stores_dir(work)
                self.assertIn("never in a worktree", str(stop.exception))

    def test_the_cache_base_is_trimmed_and_expanded(self):
        with mock.patch.dict(os.environ, {"HART_CACHE_DIR": "  ~/c  "}):
            self.assertEqual(Path.home() / "c/x", C.cache_dir("x"))

    def test_a_tree_git_cannot_read_answers_with_itself(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertEqual(Path(d), C.main_checkout(Path(d)))


class OldNameTest(unittest.TestCase):
    def test_each_name_comes_from_its_owner(self):
        from hartlib import paths as old

        owners = {"rel": C, "cache_dir": C, "TABLES_XML": L, "exit_if_overridden": L, "car_images_final": O}
        for name, owner in owners.items():
            with self.subTest(name=name):
                self.assertIs(getattr(old, name), getattr(owner, name))
        self.assertIs(old.lcos_bridge, K.lcos_bridge)
        self.assertIs(old.pulled_stores_dir, K.pulled_stores_dir)
        self.assertIn("TABLES_XML", dir(old))

    def test_an_unknown_name_is_an_attribute_error(self):
        from hartlib import paths as old

        with self.assertRaises(AttributeError):
            old.no_such_name  # noqa: B018

    def test_the_old_name_lists_every_public_name_of_the_four_modules(self):
        import types

        from hartlib import SPLIT

        listed = {name for names in SPLIT["hartlib.paths"].values() for name in names}
        public = set()
        for module in (C, L, K, O):
            public |= {
                n
                for n, v in vars(module).items()
                if not n.startswith("_") and n not in ("annotations", "Path") and not isinstance(v, types.ModuleType)
            }
        self.assertEqual(listed, public)
        from hartlib import paths as old

        self.assertEqual(sorted(old.__all__), sorted(listed))


if __name__ == "__main__":
    unittest.main()
