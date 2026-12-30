from __future__ import annotations

import re

from hartlib.layout.names import jmri_comment

_PORT_ID_RE = re.compile(r"^C(\d+)-(OU|IN)(\d+)-(\d+)$", re.I)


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
