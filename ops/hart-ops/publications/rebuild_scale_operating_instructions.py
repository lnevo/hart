#!/usr/bin/env python3
"""Rebuild HART Railroad Scale Operating Instructions (Revision D).

The body text comes from the crew master, ops/hart-ops/data/crew.json ("scale"); this holds the layout. Preserves
masthead artwork from the canonical docx, then rewrites publication lines and everything from SECTION 1 onward.

The canonical docx is also the template: each run reads the last one written.

Usage (from ops/hart-ops):
  .venv/bin/python publications/rebuild_scale_operating_instructions.py

Writes:
  docs/ops/HART Railroad Scale Operating Instructions.docx
"""

from __future__ import annotations

import shutil
import sys
from collections.abc import Callable
from copy import deepcopy
from pathlib import Path
from typing import Literal, TypedDict, cast

from docx import Document
from docx.document import Document as DocxDocument
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.oxml.xmlchemy import BaseOxmlElement
from docx.text.paragraph import Paragraph

sys.path[:0] = [str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents
                if (p / "tools/hartlib/src").is_dir()][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.root import REPO_ROOT, use  # noqa: E402

ROOT = REPO_ROOT / "ops/hart-ops"
DOCS = REPO_ROOT / "docs/ops"
CANONICAL = DOCS / "HART Railroad Scale Operating Instructions.docx"
# Masthead and artwork baseline (Revision D layout): the canonical docx, else the Revision D copy.
TEMPLATE_CANDIDATES = [
    CANONICAL,
    DOCS / "HART Railroad Scale Operating Instructions_RevD.docx",
]

use("ops/hart-ops/publications")
import crew_master  # noqa: E402

# The title, publication line and body come from the crew master (ops/hart-ops/data/crew.json, "scale", ADR-039).
_SCALE = crew_master.load()["scale"]
REVISION = _SCALE["revision"]
PUBLICATION = {
    "title_line": f"{_SCALE['title']}  ·  Revision {REVISION}",
    "ops": "Neville Island Operations",
    "authority": "Issuing Authority: Office of the Superintendent",
    "eq": f"Publication {_SCALE['pub']}",
    "effective": f"Effective {_SCALE['effective']}",
    "revision": f"Revision {REVISION}",
    "official": "Official Publication",
}

BlockKind = Literal["h1", "h2", "intro", "steps", "spacer"]


class ScaleInstructionsError(Exception):
    """EQ-01 cannot be rebuilt: no template, a template without its masthead or numbering, or an unknown block."""


class Block(TypedDict, total=False):
    """One body block after Official Publication; h1 blocks carry their section's layout."""

    kind: BlockKind
    text: str
    items: list[str]
    space_before: str
    column_break_before: bool
    heading_color: str


class SectionLayout(TypedDict, total=False):
    space_before: str
    column_break_before: bool
    heading_color: str
    spacer_before: bool  # an empty Heading 1 before the section keeps the column rhythm


# Layout of each section's heading, by section number (the Revision D layout).
SECTION_LAYOUT: dict[int, SectionLayout] = {
    1: {"space_before": "0"},
    2: {"column_break_before": True, "space_before": "0", "heading_color": "0F4761"},
    3: {"spacer_before": True},
}


def _content() -> list[Block]:
    """The crew master's EQ-01 blocks with each section's heading layout applied."""
    out: list[Block] = []
    n = 0
    for raw in crew_master.scale_blocks({"scale": _SCALE}):
        block = cast(Block, raw)
        if block["kind"] == "h1":
            n += 1
            layout = dict(SECTION_LAYOUT.get(n, {}))
            if layout.pop("spacer_before", False):
                out.append({"kind": "spacer"})
            block = cast(Block, {**block, **layout})
        out.append(block)
    return out


CONTENT: list[Block] = _content()


def _ensure_pPr(p_el: BaseOxmlElement) -> BaseOxmlElement:
    pPr = p_el.find(qn("w:pPr"))
    if pPr is None:
        pPr = OxmlElement("w:pPr")
        p_el.insert(0, pPr)
    return pPr


def _set_p_style(p_el: BaseOxmlElement, style_id: str) -> None:
    pPr = _ensure_pPr(p_el)
    pStyle = pPr.find(qn("w:pStyle"))
    if pStyle is None:
        pStyle = OxmlElement("w:pStyle")
        pPr.insert(0, pStyle)
    pStyle.set(qn("w:val"), style_id)


def _set_spacing_before(p_el: BaseOxmlElement, before: str) -> None:
    pPr = _ensure_pPr(p_el)
    sp = pPr.find(qn("w:spacing"))
    if sp is None:
        sp = OxmlElement("w:spacing")
        pPr.append(sp)
    sp.set(qn("w:before"), before)


def _set_ind_left(p_el: BaseOxmlElement, left: str = "540") -> None:
    pPr = _ensure_pPr(p_el)
    ind = pPr.find(qn("w:ind"))
    if ind is None:
        ind = OxmlElement("w:ind")
        numPr = pPr.find(qn("w:numPr"))
        if numPr is not None:
            numPr.addnext(ind)
        else:
            pPr.append(ind)
    ind.set(qn("w:left"), left)


def _add_text_run(
    p_el: BaseOxmlElement,
    text: str,
    *,
    sz: str | None = None,
    color: str | None = None,
) -> None:
    r = OxmlElement("w:r")
    rPr = OxmlElement("w:rPr")
    if sz is not None:
        for tag in ("w:sz", "w:szCs"):
            el = OxmlElement(tag)
            el.set(qn("w:val"), sz)
            rPr.append(el)
    if color is not None:
        c = OxmlElement("w:color")
        c.set(qn("w:val"), color)
        c.set(qn("w:themeColor"), "accent1")
        c.set(qn("w:themeShade"), "BF")
        rPr.append(c)
    if len(rPr):
        r.append(rPr)
    t = OxmlElement("w:t")
    t.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    t.text = text
    r.append(t)
    p_el.append(r)


def _add_break_run(p_el: BaseOxmlElement, break_type: str, at_start: bool = False) -> None:
    r = OxmlElement("w:r")
    br = OxmlElement("w:br")
    br.set(qn("w:type"), break_type)
    r.append(br)
    pPr = p_el.find(qn("w:pPr"))
    if at_start and pPr is not None:
        pPr.addnext(r)
    else:
        p_el.append(r)


def _set_numPr(p_el: BaseOxmlElement, num_id: str) -> None:
    """Number the paragraph in list num_id at level 0, with the 8 pt list mark of the Compact lists."""
    pPr = _ensure_pPr(p_el)
    old = pPr.find(qn("w:numPr"))
    if old is not None:
        pPr.remove(old)
    numPr = OxmlElement("w:numPr")
    ilvl = OxmlElement("w:ilvl")
    ilvl.set(qn("w:val"), "0")
    numId = OxmlElement("w:numId")
    numId.set(qn("w:val"), num_id)
    numPr.append(ilvl)
    numPr.append(numId)
    pStyle = pPr.find(qn("w:pStyle"))
    if pStyle is not None:
        pStyle.addnext(numPr)
    else:
        pPr.insert(0, numPr)
    # Match Compact list mark size used elsewhere in this doc.
    rPr = pPr.find(qn("w:rPr"))
    if rPr is None:
        rPr = OxmlElement("w:rPr")
        pPr.append(rPr)
    for child in list(rPr):
        rPr.remove(child)
    for tag, val in (("w:sz", "16"), ("w:szCs", "16")):
        el = OxmlElement(tag)
        el.set(qn("w:val"), val)
        rPr.append(el)


def _abstract_num(numbering: BaseOxmlElement, abstract_id: str) -> BaseOxmlElement:
    for an in numbering.findall(qn("w:abstractNum")):
        if an.get(qn("w:abstractNumId")) == abstract_id:
            return an
    raise ScaleInstructionsError(f"abstractNum {abstract_id} not found")


def _max_id(numbering: BaseOxmlElement, tag: str, attr: str) -> int:
    """The highest numeric id among the numbering's tag elements (0 when it has none)."""
    return max((int(el.get(qn(attr))) for el in numbering.findall(qn(tag))), default=0)


def _new_list_num(numbering: BaseOxmlElement, abstract_src: str = "2") -> str:
    """Clone abstract + num with startOverride so each subsection restarts at 1."""
    src = _abstract_num(numbering, abstract_src)
    new_abs_id = _max_id(numbering, "w:abstractNum", "w:abstractNumId") + 1
    new_num_id = _max_id(numbering, "w:num", "w:numId") + 1

    new_abs = deepcopy(src)
    new_abs.set(qn("w:abstractNumId"), str(new_abs_id))
    nsid = new_abs.find(qn("w:nsid"))
    if nsid is not None:
        nsid.set(qn("w:val"), f"{new_abs_id:08X}")
    for lvl in new_abs.findall(qn("w:lvl")):
        if lvl.get(qn("w:ilvl")) == "0":
            start = lvl.find(qn("w:start"))
            if start is None:
                start = OxmlElement("w:start")
                lvl.insert(0, start)
            start.set(qn("w:val"), "1")

    first_num = numbering.find(qn("w:num"))
    if first_num is not None:
        first_num.addprevious(new_abs)
    else:
        numbering.append(new_abs)

    num = OxmlElement("w:num")
    num.set(qn("w:numId"), str(new_num_id))
    abs_ref = OxmlElement("w:abstractNumId")
    abs_ref.set(qn("w:val"), str(new_abs_id))
    num.append(abs_ref)
    override = OxmlElement("w:lvlOverride")
    override.set(qn("w:ilvl"), "0")
    start_override = OxmlElement("w:startOverride")
    start_override.set(qn("w:val"), "1")
    override.append(start_override)
    num.append(override)
    numbering.append(num)
    return str(new_num_id)


def _set_text_preserve_runs(p: Paragraph, text: str) -> None:
    texts = p._p.findall(".//" + qn("w:t"))
    if texts:
        texts[0].text = text
        for t in texts[1:]:
            t.text = ""
    else:
        _add_text_run(p._p, text)


def _find_template() -> Path:
    for p in TEMPLATE_CANDIDATES:
        if p.is_file():
            return p
    raise ScaleInstructionsError(
        "No masthead template found. Expected one of:\n  "
        + "\n  ".join(str(p) for p in TEMPLATE_CANDIDATES)
    )


def _masthead_replacements() -> dict[str, str]:
    """Masthead line prefix -> the line it becomes, tried in this order."""
    return {
        "Scale Operating Instructions": PUBLICATION["title_line"],
        "Neville Island Operations": PUBLICATION["ops"],
        "Issuing Authority:": PUBLICATION["authority"],
        "Publication EQ-": PUBLICATION["eq"],
        "Effective ": PUBLICATION["effective"],
        "Revision ": PUBLICATION["revision"],
        "Official Publication": PUBLICATION["official"],
    }


def _update_masthead(doc: DocxDocument) -> None:
    """Refresh the publication lines of the masthead; the drawings stay as they are.

    A line is replaced by the first prefix it starts with (or the line it would become). A line
    that names the title and a revision anywhere becomes the title line.
    """
    replacements = _masthead_replacements()
    for p in doc.paragraphs:
        t = (p.text or "").strip()
        if not t:
            continue
        for prefix, new in replacements.items():
            if t.startswith(prefix) or t == new:
                _set_text_preserve_runs(p, new)
                break
        if "Scale Operating Instructions" in t and "Revision" in t:
            _set_text_preserve_runs(p, PUBLICATION["title_line"])


def _official_paragraph(doc: DocxDocument) -> Paragraph:
    for p in doc.paragraphs:
        if (p.text or "").strip() == "Official Publication":
            return p
    raise ScaleInstructionsError("Official Publication paragraph not found in template")


def _remove_body_after(body: BaseOxmlElement, anchor: BaseOxmlElement) -> None:
    """Remove every body element after anchor up to the final w:sectPr."""
    children = list(body)
    for child in children[children.index(anchor) + 1:]:
        if child.tag == qn("w:sectPr"):
            break
        body.remove(child)


def _is_empty_run(r: BaseOxmlElement) -> bool:
    """A run with no text, break, drawing or tab (only its w:rPr is left)."""
    return all(r.find(qn(tag)) is None for tag in ("w:t", "w:br", "w:drawing", "w:tab"))


def _move_page_break_to_end(p_el: BaseOxmlElement) -> None:
    """The page break goes on the paragraph itself, last, not on a following empty paragraph."""
    for r in list(p_el.findall(qn("w:r"))):
        for br in list(r.findall(qn("w:br"))):
            if br.get(qn("w:type")) == "page":
                r.remove(br)
        if _is_empty_run(r):
            p_el.remove(r)
    _add_break_run(p_el, "page", at_start=False)


def _strip_body_after_official(doc: DocxDocument) -> Paragraph:
    """Remove all paragraphs after Official Publication; return that paragraph."""
    official = _official_paragraph(doc)
    _remove_body_after(doc.element.body, official._p)
    _move_page_break_to_end(official._p)
    return official


def _ensure_two_columns(doc: DocxDocument) -> None:
    body = doc.element.body
    sect = None
    for child in body:
        if child.tag == qn("w:sectPr"):
            sect = child
    if sect is None:
        raise ScaleInstructionsError("Document has no body sectPr")
    stype = sect.find(qn("w:type"))
    if stype is not None:
        sect.remove(stype)
    cols = sect.find(qn("w:cols"))
    if cols is None:
        cols = OxmlElement("w:cols")
        sect.append(cols)
    cols.set(qn("w:num"), "2")
    if cols.get(qn("w:space")) is None:
        cols.set(qn("w:space"), "400")
    cols.set(qn("w:equalWidth"), "1")


def _new_paragraph(style_id: str) -> BaseOxmlElement:
    p = OxmlElement("w:p")
    _set_p_style(p, style_id)
    return p


def _heading1(block: Block, numbering: BaseOxmlElement) -> list[BaseOxmlElement]:
    p = _new_paragraph("Heading1")
    if block.get("space_before") is not None:
        _set_spacing_before(p, block["space_before"])
    if block.get("column_break_before"):
        _add_break_run(p, "column", at_start=True)
    _add_text_run(p, block["text"], sz="26", color=block.get("heading_color"))
    return [p]


def _heading2(block: Block, numbering: BaseOxmlElement) -> list[BaseOxmlElement]:
    p = _new_paragraph("Heading2")
    ind = OxmlElement("w:ind")  # the Heading 2 outdent of this publication
    ind.set(qn("w:left"), "-180")
    _ensure_pPr(p).append(ind)
    _add_text_run(p, block["text"], sz="23")
    return [p]


def _intro(block: Block, numbering: BaseOxmlElement) -> list[BaseOxmlElement]:
    p = _new_paragraph("FirstParagraph")
    _add_text_run(p, block["text"], sz="22")
    return [p]


def _steps(block: Block, numbering: BaseOxmlElement) -> list[BaseOxmlElement]:
    """One Compact paragraph per item, in a new list that starts at 1."""
    num_id = _new_list_num(numbering, "2")
    out = []
    for item in block["items"]:
        p = _new_paragraph("Compact")
        _set_numPr(p, num_id)
        _set_ind_left(p, "540")
        _add_text_run(p, item, sz="22")
        out.append(p)
    return out


def _spacer(block: Block, numbering: BaseOxmlElement) -> list[BaseOxmlElement]:
    return [_new_paragraph("Heading1")]


BLOCK_WRITERS: dict[str, Callable[[Block, BaseOxmlElement], list[BaseOxmlElement]]] = {
    "spacer": _spacer,
    "h1": _heading1,
    "h2": _heading2,
    "intro": _intro,
    "steps": _steps,
}


def _block_paragraphs(block: Block, numbering: BaseOxmlElement) -> list[BaseOxmlElement]:
    """The paragraphs of one body block, in order."""
    kind = block["kind"]
    writer = BLOCK_WRITERS.get(kind)
    if writer is None:
        raise ScaleInstructionsError(f"Unknown block kind: {kind}")
    return writer(block, numbering)


def rebuild(out: Path = CANONICAL) -> Path:
    """Rewrite the masthead lines and the body of the template into ``out``."""
    template = _find_template()
    # Work on a copy so the template can be the canonical docx itself.
    work = out if template.resolve() != out.resolve() else out.with_suffix(".rebuild.docx")
    shutil.copy2(template, work)
    try:
        doc = Document(str(work))
        numbering = doc.part.numbering_part._element
        _update_masthead(doc)
        insert_after = _strip_body_after_official(doc)._p
        for block in CONTENT:
            for p in _block_paragraphs(block, numbering):
                insert_after.addnext(p)
                insert_after = p
        _ensure_two_columns(doc)
        doc.save(str(out))
    finally:
        if work != out:
            work.unlink(missing_ok=True)
    return out


def main() -> int:
    try:
        path = rebuild()
    except ScaleInstructionsError as exc:
        print(f"rebuild_scale_operating_instructions: {exc}", file=sys.stderr)
        return 1
    print(f"Wrote {path} (Revision {REVISION})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
