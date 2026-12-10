from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass
class DeployNote:
    text: str
    paths: int = 0


DeployBlock = tuple[str, dict[str, str], list[DeployNote]]


def first_line(text: str) -> str:
    return next((l.strip() for l in text.splitlines() if l.strip()), "no message")


def summarize_deploy(out: str, code: int, err: str) -> list[str]:
    lines = [line for block in deploy_blocks(out) for line in deploy_block_lines(*block)]
    if not lines:
        return [f"deploy status printed nothing (exit {code}: {first_line(err)})"]
    if code not in (0, 1):  # why: exit 1 is a host without a stamp, already in its own line
        lines.append(f"deploy_status.sh exit {code}: {first_line(err)}")
    return lines


def deploy_blocks(out: str) -> list[DeployBlock]:
    blocks: list[DeployBlock] = []
    for raw in out.splitlines():
        if raw.startswith("== "):
            blocks.append((raw[3:].strip(), {}, []))
        elif not blocks or not raw.strip():
            continue
        elif raw.startswith("    "):
            notes = blocks[-1][2]
            if notes and notes[-1].text.endswith(":"):
                notes[-1].paths += 1
            else:
                notes.append(DeployNote(raw.strip()))
        elif re.match(r"^  [a-z_0-9]+=", raw):
            key, _, value = raw.strip().partition("=")
            blocks[-1][1][key] = value
        else:
            blocks[-1][2].append(DeployNote(raw.strip()))
    return blocks


def deploy_block_lines(host: str, fields: dict[str, str], notes: list[DeployNote]) -> list[str]:
    commit = fields.get("commit")
    head = f"{host}: {commit[:8]} at {fields.get('date', '?')} ({fields.get('source', '?')})" if commit else f"{host}:"
    lines = [head]
    for note in notes:
        text, count = note.text, note.paths
        if count:
            text = f"{text[:-1]} {count} path{'s' if count > 1 else ''} (make deploy-status lists them)"
        lines.append("  " + text)
    return lines
