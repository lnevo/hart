"""The Makefile's domain files under factory/mk/: lane CM-5c of archive/history/wiki/projects/clean-merges.md."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
TOP = ROOT / "Makefile"
TARGET = re.compile(r"^([a-z][a-z-]*):", re.M)


def domain_files() -> list[Path]:
    return sorted((ROOT / "factory/mk").glob("*.mk"))


def included() -> list[str]:
    return re.findall(r"^include (\S+)$", TOP.read_text(encoding="utf-8"), re.M)


def help_names(text: str) -> list[str]:
    return [m.group(1) for m in re.finditer(r"^([a-z-]+):.*##", text, re.M)]


class Includes(unittest.TestCase):
    def test_the_makefile_includes_each_domain_file_once(self) -> None:
        names = included()
        self.assertEqual(sorted(names), [str(p.relative_to(ROOT)) for p in domain_files()])
        self.assertEqual(len(names), len(set(names)))

    def test_the_top_makefile_defines_only_help(self) -> None:
        self.assertEqual(TARGET.findall(TOP.read_text(encoding="utf-8")), ["help"])

    def test_each_target_is_defined_in_one_file(self) -> None:
        where: dict[str, list[str]] = {}
        for path in (TOP, *domain_files()):
            for name in TARGET.findall(path.read_text(encoding="utf-8")):
                where.setdefault(name, []).append(path.name)
        self.assertEqual({n: f for n, f in where.items() if len(f) > 1}, {})


@unittest.skipUnless(shutil.which("make"), "no make")
class Help(unittest.TestCase):
    def test_make_lists_every_target_with_a_help_line(self) -> None:
        done = subprocess.run(
            ["make", "-s", "--no-print-directory", "help"], cwd=ROOT, capture_output=True, text=True, timeout=60
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        listed = [line.split()[0] for line in done.stdout.splitlines() if line.strip()]
        files = (TOP, *(ROOT / name for name in included()))
        want = [n for path in files for n in help_names(path.read_text(encoding="utf-8"))]
        self.assertEqual(listed, want)
        self.assertIn("ready", listed)
        self.assertIn("deploy-site", listed)


if __name__ == "__main__":
    unittest.main()
