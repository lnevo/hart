from __future__ import annotations

import re

from hartlib.layout.names import jmri_comment

# Slash: "Node 4 / OU-1 / Ports 1,2 / DCC 100"
# Mid:   "Node: 4 | OU-1: Port: 1,2 | DCC: 100"
# Live:  "Node: 4 Turnout: 0 | DCC: 100 | OU: 1 Ports: 1,2"
_OBJECT_RE = re.compile(
    r"^Node:\s*(\d+)\s+(Turnout|Signal|Sensor|Block):\s*(\d+)\s*(?:\|(.*))?$",
    re.I | re.S,
)
_NODE_PIPE_RE = re.compile(r"^Node:\s*(\d+)\s*(?:\|(.*))?$", re.I | re.S)
_OLD_NODE_RE = re.compile(r"^Node\s+(\d+)\s*/(.*)$", re.I | re.S)
_BLOCK_NN_RE = re.compile(r"^Block\s+(\d+)-(\d+)$")
_DCC_RE = re.compile(r"(?:\|\s*)?DCC:\s*(\d+)|(?:/\s*)DCC\s+(\d+)", re.I)
_UNIT_RE = (
    re.compile(r"(OU|IN):\s*(\d+)\s+Ports:\s*([\d,]+)", re.I),
    re.compile(r"(OU|IN)-(\d+):\s*Port:\s*([\d,]+)", re.I),
    re.compile(r"(OU|IN)-(\d+)\s*/\s*Ports?\s*([\d,]+)", re.I),
)
_MAST_NUM_RE = re.compile(r"^Mast\s+(\d+)[LR]", re.I)
_PORT_ID_RE = re.compile(r"^C(\d+)-(OU|IN)(\d+)-(\d+)$", re.I)


def _units_from(body: str) -> list[tuple[str, str, str]]:
    for unit_re in _UNIT_RE:
        units = [(kind.upper(), num, ports.replace(" ", "")) for kind, num, ports in unit_re.findall(body or "")]
        if units:
            return units
    return []


def format_lcos_parts(
    node: str,
    units: list[tuple[str, str, str]],
    *,
    label: str | None = None,
    index: str | int | None = None,
    dcc: str | None = None,
) -> str:
    """`Node: 4 Turnout: 0 | DCC: 100 | OU: 1 Ports: 1,2` — `|` splits groups, not Ports."""
    head = f"Node: {node}"
    if label is not None and index is not None and str(index) != "":
        head += f" {label}: {index}"
    parts = [head]
    parts.extend(f"{kind}: {num} Ports: {ports}" for kind, num, ports in units)
    return jmri_comment(" | ".join(parts), dcc or "")


def format_lcos_comment(comment: str) -> str:
    """Rewrite Node/OU|IN/Ports[/DCC] comments to the live pipe grammar."""
    text = (comment or "").strip()
    if not text:
        return text
    match = _BLOCK_NN_RE.fullmatch(text)
    if match:
        return f"Node: {match.group(1)} Block: {int(match.group(2))}"

    label: str | None = None
    index: str | None = None
    body = ""
    match = _OBJECT_RE.fullmatch(text)
    if match:
        node, label, index, body = (
            match.group(1),
            match.group(2).title(),
            match.group(3),
            match.group(4) or "",
        )
        if label == "Block":
            return f"Node: {node} Block: {int(index)}"
    else:
        match = _NODE_PIPE_RE.fullmatch(text) or _OLD_NODE_RE.fullmatch(text)
        if not match:
            return text
        node, body = match.group(1), match.group(2) or ""

    dcc = None
    dcc_match = _DCC_RE.search(body)
    if dcc_match:
        dcc = dcc_match.group(1) or dcc_match.group(2)
        body = body[: dcc_match.start()] + body[dcc_match.end() :]
    units = _units_from(body)
    if not units:
        if label:
            return format_lcos_parts(node, [], label=label, index=index, dcc=dcc)
        return text
    return format_lcos_parts(node, units, label=label, index=index, dcc=dcc)


def comment_from_port_ids(
    port_ids: list[str],
    dcc: str | None = None,
    *,
    label: str | None = None,
    index: str | int | None = None,
) -> str:
    """Build `Node: 4 Signal: 0 | OU: 2 Ports: 1,2,3` from C4-OU2-1 style port ids.

    Consecutive ports on the same OU stay comma-separated (G/Y/R order).
    A disc whose pins spill onto another OU gets an extra `| OU: n` group.
    """
    groups: list[tuple[str, str, str, list[str]]] = []
    for pid in port_ids:
        match = _PORT_ID_RE.match((pid or "").strip())
        if not match:
            continue
        node, kind, num, port = (
            match.group(1),
            match.group(2).upper(),
            match.group(3),
            match.group(4),
        )
        if groups and groups[-1][0] == node and groups[-1][1] == kind and groups[-1][2] == num:
            groups[-1][3].append(port)
        else:
            groups.append((node, kind, num, [port]))
    if not groups:
        return ""
    units = [(kind, num, ",".join(ports)) for _, kind, num, ports in groups]
    return format_lcos_parts(groups[0][0], units, label=label, index=index, dcc=dcc)


def jmri_head_user_name(mast_user_name: str, disc_role: str) -> str:
    """Wiring `Head 6LB T G` → JMRI `Head 6LB Top`."""
    base = (mast_user_name or "").replace("Mast ", "Head ", 1).strip()
    role = (disc_role or "").strip().upper()
    if role == "T":
        return f"{base} Top"
    if role == "B":
        return f"{base} Bottom"
    return base


def child_text(body: str, tag: str) -> str:
    match = re.search(rf"<{tag}>(.*?)</{tag}>", body, re.S)
    return match.group(1).strip() if match else ""


def set_comment(body: str, comment: str) -> str:
    escaped = comment.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    if re.search(r"<comment>.*?</comment>", body, re.S):
        return re.sub(
            r"<comment>.*?</comment>",
            f"<comment>{escaped}</comment>",
            body,
            count=1,
            flags=re.S,
        )
    # JMRI block schema: comment must precede path/permissive, not follow them.
    insert = f"\n      <comment>{escaped}</comment>"
    for tag in ("userName", "systemName"):
        match = re.search(rf"</{tag}>", body)
        if match:
            return body[: match.end()] + insert + body[match.end() :]
    return body.rstrip() + insert + "\n    "


def set_user_name(body: str, user_name: str, *, replace: bool = False) -> str:
    escaped = user_name.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    if re.search(r"<userName>.*?</userName>", body, re.S):
        if not replace:
            return body
        return re.sub(
            r"<userName>.*?</userName>",
            f"<userName>{escaped}</userName>",
            body,
            count=1,
            flags=re.S,
        )
    insert = f"\n      <userName>{escaped}</userName>"
    match = re.search(r"</systemName>", body)
    if match:
        return body[: match.end()] + insert + body[match.end() :]
    return insert + body
