import importlib.util
import os
import shutil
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

HERE = Path(__file__).resolve()


class RepoRootTest(unittest.TestCase):
    def test_root_is_the_checkout_holding_this_test(self):
        self.assertEqual(root.REPO_ROOT, root.find_root(HERE))
        self.assertTrue((root.REPO_ROOT / "tools/hartlib/src/hartlib/root.py").is_file())
        self.assertEqual(HERE.relative_to(root.REPO_ROOT).as_posix(), "tools/hartlib/tests/test_root.py")

    def test_import_reads_no_environment(self):
        env = dict(os.environ, HART_TABLES="/no/such/tables.xml", HART_REPO_ROOT="/elsewhere")
        done = subprocess.run(
            [sys.executable, "-c", "import hartlib.root as r; print(r.REPO_ROOT)"],
            env=dict(env, PYTHONPATH=str(root.REPO_ROOT / root.MARKER)),
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), str(root.REPO_ROOT))


class FindRootTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp)

    def test_walks_up_from_a_file_to_the_marker(self):
        (self.tmp / root.MARKER).mkdir(parents=True)
        script = self.tmp / "ops" / "deep" / "er" / "x.py"
        script.parent.mkdir(parents=True)
        script.write_text("")
        self.assertEqual(root.find_root(script), self.tmp)
        self.assertEqual(root.find_root(script.parent), self.tmp)

    def test_the_nearest_checkout_wins(self):
        (self.tmp / root.MARKER).mkdir(parents=True)
        inner = self.tmp / "copy"
        (inner / root.MARKER).mkdir(parents=True)
        self.assertEqual(root.find_root(inner / "tools" / "a.py"), inner)

    def test_no_marker_is_a_lookup_error(self):
        with self.assertRaisesRegex(LookupError, "no tools/hartlib/src above"):
            root.find_root(self.tmp / "x.py")

    def test_a_copy_outside_a_checkout_will_not_import(self):
        copy = self.tmp / "root.py"
        shutil.copy(root.__file__, copy)
        spec = importlib.util.spec_from_file_location("root_copy", copy)
        module = importlib.util.module_from_spec(spec)
        with self.assertRaisesRegex(ImportError, "not inside a repo checkout"):
            spec.loader.exec_module(module)

    def _import_copy_at(self, package: Path) -> subprocess.CompletedProcess:
        package.mkdir(parents=True)
        for name in ("__init__.py", "root.py"):
            shutil.copy(Path(root.__file__).parent / name, package / name)
        code = "import sys; sys.path.insert(0, sys.argv[1]); import hartlib.root as r; print(r.REPO_ROOT)"
        return subprocess.run(
            [sys.executable, "-I", "-c", code, str(package.parent)], capture_output=True, text=True, timeout=60
        )

    def test_a_copy_installed_in_a_venv_inside_a_checkout_will_not_import(self):
        (self.tmp / root.MARKER).mkdir(parents=True)
        done = self._import_copy_at(self.tmp / ".venv/lib/site-packages/hartlib")
        self.assertNotEqual(done.returncode, 0, done.stdout)
        self.assertIn("ImportError", done.stderr)
        self.assertIn("not inside a repo checkout", done.stderr)

    def test_the_copy_in_a_checkouts_src_imports(self):
        done = self._import_copy_at(self.tmp / root.MARKER / "hartlib")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), str(self.tmp))


class UseTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(sys, "path", ["/a", "/b"])
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_puts_repo_folders_first_in_order(self):
        root.use("factory/audit", "factory/ci")
        self.assertEqual(
            sys.path, [str(root.REPO_ROOT / "factory/audit"), str(root.REPO_ROOT / "factory/ci"), "/a", "/b"]
        )

    def test_a_second_call_moves_rather_than_repeats(self):
        root.use("factory/audit")
        root.use("factory/ci", "factory/audit")
        self.assertEqual(
            sys.path, [str(root.REPO_ROOT / "factory/ci"), str(root.REPO_ROOT / "factory/audit"), "/a", "/b"]
        )

    def test_a_missing_folder_stops_before_any_change(self):
        with self.assertRaisesRegex(FileNotFoundError, "no folder"):
            root.use("factory/audit", "tools/no_such_folder")
        self.assertEqual(sys.path, ["/a", "/b"])

    def test_another_root(self):
        tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, tmp)
        (tmp / "lib").mkdir()
        root.use("lib", root=tmp)
        self.assertEqual(sys.path[0], str(tmp / "lib"))


if __name__ == "__main__":
    unittest.main()
