"""hartlib's paths modules: the HART_TABLES override and the folders every worktree shares."""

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
from hartlib.control import paths as K  # noqa: E402
from hartlib.core import paths as C  # noqa: E402
from hartlib.layout import paths as L  # noqa: E402

CHECKOUT = hartlib.root.find_root(__file__)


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


if __name__ == "__main__":
    unittest.main()
