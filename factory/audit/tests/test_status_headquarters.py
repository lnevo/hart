"""The portal's headquarters data never reads a failed or missing source as saved, nor repeats a failed read's words."""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import types
import unittest
import unittest.mock
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from unittest.mock import patch

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import build  # noqa: E402
import headquarters  # noqa: E402

NOW = datetime(2026, 12, 16, 20, 30, tzinfo=UTC)
FILES = {
    headquarters.RULINGS: '[[ruling]]\nid = "R1"\nenforcer = ["judgment"]\n',
    headquarters.CHECKS: '[[step]]\nname = "valid"\ncmd = ["python3", "factory/valid.py"]\n',
}


def recent(*_args: str) -> str:
    return str(int(NOW.timestamp()) - 5)


def built(
    git: Callable[..., str] = recent, exists: Callable[[str], bool] = lambda _p: True
) -> tuple[dict[str, Any], list[str]]:
    return headquarters.build(NOW, "HEAD", git, FILES.__getitem__, exists)


class LocalData(unittest.TestCase):
    def test_only_completed_pi_stores_supply_an_age(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(headquarters.pi_tables(root, NOW), {"none": True})
            for prefix, sidecar, minutes in (("pi", True, 20), ("pi", False, 10), ("mac", True, 5)):
                path = root / f"{prefix}-20261216-20{30 - minutes:02}00.xml"
                path.write_text("<layout/>")
                when = NOW.timestamp() - minutes * 60
                os.utime(path, (when, when))
                if sidecar:
                    path.with_suffix(".xml.base").write_text("none")
            self.assertEqual(
                headquarters.pi_tables(root, NOW), {"saved_at": "2026-12-16T20:10:00+00:00", "age_seconds": 1200}
            )

    def test_a_deleted_backup_shows_no_save_time(self):
        asked = []

        def git(*args):
            asked.append(args)
            return recent()

        data, _warns = built(git, lambda p: p != headquarters.BACKUPS["sts"])
        self.assertIsNone(data["backup_ages"]["sts"])
        self.assertEqual(data["backup_ages"]["roster"]["age_seconds"], 5)
        self.assertFalse(any(headquarters.BACKUPS["sts"] in a for a in asked))

    def test_a_missing_pulled_folder_is_a_failed_read_not_none_pulled(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {"HART_PULLED_DIR": f"{tmp}/gone"}):
            data, warns = built()
        self.assertIsNone(data["backup_ages"]["pi_tables"])
        self.assertIn("headquarters.json: Pi tables backup age unavailable", warns)

    def test_a_failed_pulled_folder_read_keeps_the_warning_not_the_none_pulled_state(self):
        def git(*args):
            if args[0] == "rev-parse":
                raise subprocess.CalledProcessError(1, "git")
            return recent()

        with patch.dict(os.environ, {"HART_PULLED_DIR": ""}):
            data, warns = built(git)
        self.assertIsNone(data["backup_ages"]["pi_tables"])
        self.assertIn("headquarters.json: Pi tables backup age unavailable", warns)

    def test_a_late_or_broken_pool_step_gives_no_reading_and_one_warning(self):
        held = threading.Event()
        self.addCleanup(held.set)
        secret = "box.example at 192.0.2.7 in /Users/someone"
        cases = (
            ("over 0.05 s", types.SimpleNamespace(rows=lambda *_a: held.wait(20) and [])),
            ("ModuleNotFoundError", None),
            ("RuntimeError", types.SimpleNamespace(rows=unittest.mock.Mock(side_effect=RuntimeError(secret)))),
        )
        for why, module in cases:
            err = io.StringIO()
            with (
                self.subTest(why=why),
                patch.dict(sys.modules, {"capacity": unittest.mock.MagicMock(), "pool_lines": module}),
                patch.object(build, "POOLS_WAIT", 0.05 if why.startswith("over") else 10),
                contextlib.redirect_stderr(err),
            ):
                rows = build.timed_pools(build.step_timer.Steps("t"))
                self.assertEqual([r["name"] for r in rows], list(build.POOLS))
                self.assertEqual({(r["state"], r["age_min"]) for r in rows}, {("no reading", None)})
                missing = ", ".join(build.POOLS)
                self.assertEqual(err.getvalue().splitlines()[1:], [f"status build: no pool read for {missing}: {why}"])
                self.assertNotIn(secret, json.dumps(rows))


if __name__ == "__main__":
    unittest.main()
