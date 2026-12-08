"""Checks for the session 4 design generators. Run: /Users/lnevo/hart/.venv/bin/python -W ignore docs/ops/session4/test_session4.py (pytest also collects it)"""

import sys
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("docs/ops/session4")
import facts
import make_signs


def test_every_interlocking_has_a_name_and_switches():
    cps = facts.control_points()
    assert len(cps) >= 11
    assert all(cp["name"] and cp["switches"] and cp["level"] in ("Staging", "Main", "Upper") for cp in cps)


def test_board_jobs_come_from_the_primer_with_colours_where_known():
    jobs = facts.board_jobs()
    assert [j["code"] for j in jobs][:3] == ["D749", "NVL", "CK1"]
    assert next(j for j in jobs if j["code"] == "NVL")["colors"]


def test_every_sign_sheet_holds_all_signs():
    cps = facts.control_points()
    pages = make_signs.sheets(cps, make_signs.sign_a, make_signs.SIGN_GRID[0], "t", *make_signs.SIGN_GRID[1:])
    assert len(pages) == 1 and all(">" + cp["name"] + "<" in pages[0] for cp in cps)


def test_text_and_rect_defaults_and_style_keywords():
    assert make_signs.t(1, 2, "A&B", 3) == (
        '<text x="1.00" y="2.00" font-family="Helvetica, Arial, sans-serif" font-size="3" font-weight="bold" '
        'fill="#000" text-anchor="middle">A&amp;B</text>'
    )
    assert 'text-anchor="start"' in make_signs.t(1, 2, "s", 3, anchor="start")
    assert 'transform="rotate(90 1 2)"' in make_signs.t(1, 2, "s", 3, rot=90)
    assert make_signs.rect(1, 2, 3, 4) == (
        '<rect x="1.00" y="2.00" width="3.00" height="4.00" fill="none" stroke="#000" stroke-width="0.3"/>'
    )
    assert make_signs.rect(1, 2, 3, 4, "#fff", stroke="#888", sw=0.2, dash="1,1").endswith(
        'stroke="#888" stroke-width="0.2" stroke-dasharray="1,1"/>'
    )


def test_chips_wrap_four_to_a_row():
    got = make_signs.chips(0, 0, [{"hex": "#111"}] * 5, 7, 1)
    assert len(got) == 5 and 'x="0.00" y="8.00"' in got[4]


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
