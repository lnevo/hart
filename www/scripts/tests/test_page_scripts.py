"""The browser scripts' own tests, each a node program that prints a last line when it has run to its end."""

import shutil
import subprocess
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).parent
SCRIPTS = (
    "play_through_test.js",
    "exam_run_test.js",
    "achievements_status_test.js",
    "admin_alert_bell_test.js",
    "admin_board_window_test.js",
    "admin_crew_call_test.js",
    "admin_missing_keys_test.js",
    "admin_timetable_layout_test.js",
    "archive_view_test.js",
    "crew_pages_test.js",
    "filters_test.js",
    "gallery_view_test.js",
    "game_engine_test.js",
    "map_view_test.js",
    "one_theme_pref_test.js",
    "photo_viewer_test.js",
    "search_rank_test.js",
    "signals_keys_test.js",
    "warrant_compare_test.js",
    "wiring_view_test.js",
)


def run(name: str) -> subprocess.CompletedProcess:
    return subprocess.run(["node", str(HERE / name)], capture_output=True, text=True, timeout=300)


@unittest.skipUnless(shutil.which("node"), "node not installed")
class PageScripts(unittest.TestCase):
    def test_every_script_passes(self) -> None:
        with ThreadPoolExecutor(4) as pool:
            for name, r in zip(SCRIPTS, pool.map(run, SCRIPTS)):
                with self.subTest(name):
                    self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
                    self.assertTrue(r.stdout.strip(), "the script stopped before its last line")


if __name__ == "__main__":
    unittest.main()
