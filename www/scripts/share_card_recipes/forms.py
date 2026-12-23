"""Share cards drawn as railroad paperwork: the train order, clearance and switching order of the exam and play pages.

Each form is a page of its own in paperwork/<card>.html: its <style> block, then the body that draws the paper.
`{site}` in a body is the address of the site this run serves, for a picture the form shows.

A recipe module of make_share_cards.py, which lists the cards (CARDS) and runs them."""

from __future__ import annotations

import re
from pathlib import Path
from typing import TYPE_CHECKING

import make_share_cards as kit

if TYPE_CHECKING:
    from PIL import Image

PAPERWORK = Path(__file__).resolve().parent / "paperwork"
SITE = "{site}"
_PAGE = re.compile(r"<style>\n(.*?\n)</style>\n(.*)\n", re.S)


def _drawn(name: str) -> Image.Image:
    """The card of paperwork/NAME.html, drawn with the address of the site this run serves."""
    style, body = _PAGE.fullmatch((PAPERWORK / f"{name}.html").read_text(encoding="utf-8")).groups()
    return kit.card(kit.draw(name, body.replace(SITE, kit._site), style))


# ---- Achievement Program, exam and play: drawn paperwork ---------------------------------------


def ap_exam() -> Image.Image:
    """ap-exam: a Form 19 train order on its green flimsy, running Engs C and E extra from the Study Guide to the Exam.

    The order follows Standard Code Form G ("Eng 99 run extra A to F") and a Form S-C wait, the rules the deck teaches."""
    return _drawn("ap-exam")


def ap_exam_run() -> Image.Image:
    """ap-exam-run: a Clearance Form A on the Kestrel Valley, clearing Extra 812 East at Ashby with two orders, stamped Extra East.

    The form follows Standard Code Rule 211: the number of orders and the number of each, then OK, the time and the dispatcher's initials."""
    return _drawn("ap-exam-run")


def play_neville() -> Image.Image:
    """play-neville: the game's switching orders for #105 on the P&OV, with the game's logo, stamped Extra East, on a desk lit like the coke works at dusk.

    Drawn in the manner of ap-exam-run; the P&OV's own form is not known, so the layout is the game's switch list on paper."""
    return _drawn("play-neville")


# ---- Library: LCOS mast sheets ------------------------------------------------------------------


def lcos_sheets() -> Image.Image:
    """library-lcos-sheets: a row of five masts as they stand on the layout, each showing one aspect."""
    return _drawn("lcos-sheets")
