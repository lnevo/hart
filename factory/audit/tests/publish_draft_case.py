"""publish_draft.py loaded as PD, sheet fixtures and the stamp patch, no tests (wiki/projects/code-sweep.md)."""

from __future__ import annotations

import datetime
import importlib.util
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
SPEC = importlib.util.spec_from_file_location("publish_draft", ROOT / "jmri/build/schematic/publish_draft.py")
PD = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(PD)

TODAY = datetime.date(2026, 12, 1)
REAL_STAMP_FILE = PD.stamp_file
REAL_HARTLIB = PD.HARTLIB


def setUpModule() -> None:
    # The --check stamp lives in the real cache folder: a test that mocks the drawing must never read or write it
    # (CheckStamp points it at a temp file).
    patcher = mock.patch.object(PD, "stamp_file", lambda: None)
    patcher.start()
    unittest.addModuleCleanup(patcher.stop)


def sheet(track="M0,0", box_w=330, rev=1, col_w=104):
    """A sheet shaped like the plugin's: drawing, then the title box and the field column last."""
    return (
        f'<svg>\n<path d="{track}"/>\n'
        f'<rect x="24" y="728" width="{box_w}" height="64" fill="#fff" stroke="#000" stroke-width="1.5"/>\n'
        f'<text x="34" y="748" font-size="14">SYSTEM SCHEMATIC</text>\n'
        f'<rect x="{24 + box_w}" y="728" width="{col_w}" height="64"/>\n'
        f'<text x="362" y="763.8" font-size="9.5" letter-spacing="1">REV {rev}</text>\n</svg>\n'
    )


def page_prefs(data, section):
    """A preferences.json in `data` whose main_upper section (the page's) is `section`, as PD.page_prefs names it."""
    (data / "preferences.json").write_text(json.dumps({"_sections": True, "staging": {"s": 1}, "main_upper": section}))
    return PD.layer_files.Section("preferences", PD.INPUTS[-1][1], data)
