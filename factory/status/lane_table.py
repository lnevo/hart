"""Lane F13b of archive/history/wiki/projects/process-followups.md: the Lanes table reader split out of work.py."""

from __future__ import annotations

import re

LANES_HEAD = re.compile(r"\|\s*(?:Lane|Id)\s*\|")  # why: api-offload and clear-session head the column Id
# why: scores-uplift's Lanes table names the column Work, platform-modularity's "Work and files"
WHAT_COLUMNS = ("what", "work", "work and files")
STARTS_COLUMNS = ("starts after",)
STATE_COLUMNS = ("state",)
# why: a State cell that starts with one of these marks the row finished or gone; Later, Planned and the like do not
FINISHED_STATES = ("done", "merged")
GONE_STATES = ("moved", "dropped", "closed", "superseded", "replaced")
ID_TOKEN = r"[A-Za-z]+-?[A-Za-z]*\d+\w*"
ID_RANGE = re.compile(rf"\A{ID_TOKEN}\s*[\u2013\u2014-]\s*{ID_TOKEN}\Z")
ID_LIST = re.compile(rf"\A{ID_TOKEN}(?:\s*(?:,|/|&|\band\b)\s*{ID_TOKEN})+\Z")
CELL = re.compile(r"(?<!\\)\|")
WHAT_CHARS = 140
LANE_SUFFIX = re.compile(r"\A(.*?\d+)[a-z][\w-]*\Z")  # why: P-L3b-docs, a part with a name, has no row


def plain(md: str) -> str:
    md = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", md)
    return re.sub(r"\s+", " ", md.replace("`", "").replace("**", "").replace("\\|", "|")).strip()


def first_sentence(text: str, limit: int = WHAT_CHARS) -> str:
    m = re.match(r".+?(?<!\be\.g)(?<!\bi\.e)[.!?](?=\s|\Z)", text)
    out = (m.group(0) if m else text).strip()
    if len(out) <= limit:
        return out
    cut = out[:limit] if out[limit] == " " else out[:limit].rsplit(" ", 1)[0]
    return cut.rstrip(",;:-( ") + "…"


def column_of(head: str, names: tuple[str, ...]) -> int:
    cols = [plain(c).lower().strip() for c in CELL.split(head.strip("|"))]
    return next((cols.index(n) for n in names if n in cols), 0)


def lane_cells(text: str, names: tuple[str, ...]) -> dict[str, str]:
    out: dict[str, str] = {}
    col = 0
    for line in (raw.strip() for raw in text.splitlines()):
        if LANES_HEAD.match(line):
            col = column_of(line, names)
            continue
        if not col:
            continue
        if not line.startswith("|"):
            col = 0
            continue
        cells = CELL.split(line.strip("|"))
        if len(cells) <= col or set(cells[0].strip()) <= set("-: "):
            continue
        lid = plain(cells[0])
        if lid and lid not in out:
            out[lid] = plain(cells[col])
    return out


def lane_whats(text: str) -> dict[str, str]:
    return {lid: first_sentence(cell) for lid, cell in lane_cells(text, WHAT_COLUMNS).items()}


def lane_what(whats: dict[str, str], lid: str) -> str:
    if lid in whats:
        return whats[lid]
    m = LANE_SUFFIX.match(lid)
    return whats.get(m.group(1), "") if m else ""


def lane_states(text: str) -> dict[str, str]:
    return lane_cells(text, STATE_COLUMNS)


def state_kind(state: str) -> str:
    word = re.match(r"[a-z]+", state.lower())
    w = word.group(0) if word else ""
    return "finished" if w in FINISHED_STATES else "gone" if w in GONE_STATES else "open"


def multi_id(lid: str) -> bool:
    return bool(ID_RANGE.match(lid) or ID_LIST.match(lid))
