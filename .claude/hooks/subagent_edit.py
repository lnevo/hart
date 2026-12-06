"""Subagent guard edit rule, lane P-L43 of wiki/projects/process-reset.md: subagents leave project pages alone."""

from __future__ import annotations

import os
import re

from block_log import Rule

TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
PROJECT_PAGE = re.compile(r"(^|/)wiki/projects/[^/]+\.md$", re.I)
PAGE_WRITERS = {"docs-keeper"}  # why: its brief (.claude/agents/docs-keeper.md) is editing project pages
RULES = {
    "project-page": Rule(
        "A lane agent does not edit wiki/projects/*.md: the coordinator updates the lane's row when it lands the PR.",
        "put what was built in the PR body (it starts with the Lane line); the coordinator updates the row on landing",
    ),
}


def is_subagent(payload: object) -> bool:
    return isinstance(payload, dict) and bool(payload.get("agent_id"))


def edit_path(payload: dict) -> str:
    tool_input = payload.get("tool_input")
    tool_input = tool_input if isinstance(tool_input, dict) else {}
    path = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
    if not isinstance(path, str) or not path:
        raise ValueError("the edit names no file path")
    cwd = payload.get("cwd") or os.getcwd()
    return os.path.normpath(os.path.join(str(cwd), os.path.expanduser(path)))


def problem(payload: dict) -> tuple[str, str] | None:
    path = edit_path(payload)
    if payload.get("agent_type") in PAGE_WRITERS:
        return None
    for form in (path, os.path.realpath(path)):
        if PROJECT_PAGE.search(form.replace(os.sep, "/")):
            return "project-page", f"{path} is a project page."
    return None
