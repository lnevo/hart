"""The Claude to Cursor hook table, for cursor_adapter.py and cursor_mirror.py: wiki/decisions/ADR-043-cursor-mirror.md."""

from __future__ import annotations

import csv
import json
import os
import shlex
from dataclasses import dataclass, field

HOOKS = ".claude/hooks"
ADAPTER = f"{HOOKS}/cursor_adapter.py"
LAUNCHER = f"{HOOKS}/run_hook.sh"
SETTINGS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "settings.json")
SHELL_EVENT = "beforeShellExecution"
EVENTS = {"PreToolUse": "preToolUse", "PostToolUse": "postToolUse", "SessionStart": "sessionStart"}
CLAUDE_EVENTS = {SHELL_EVENT: "PreToolUse", **{cursor: claude for claude, cursor in EVENTS.items()}}
PERMISSION_EVENTS = (SHELL_EVENT, "preToolUse")
TOOLS = {"Bash": "Shell", "Edit": "Write", "Write": "Write", "MultiEdit": "Write"}
CLAUDE_TOOLS = {"Shell": "Bash", "Write": "Write"}
NO_TOOL = dict.fromkeys(("NotebookEdit", "Read", "Grep", "Glob"), "no Cursor tool to match")
PATH_KEYS = ("file_path", "path", "target_file")
GUARDS = ("main_guard.py", "edit_guard.py")
DEFAULT_TIMEOUT = 60
MARGIN = 5
REAP = 5
UNMAPPED = {
    ("SubagentStop", "subagent_guard.py"): "it asks a named agent of `.claude/agents/` for its progress file, by "
    "Claude Code's `agent_type` and transcript; Cursor's subagents are not "
    "those agents",
    ("PreToolUse", "brief_check.py"): "it reads a launch's `subagent_type` against the named agents of "
    "`.claude/agents/`; Cursor's subagents are not those agents",
    ("UserPromptSubmit", "eta_nudge.py"): "it finds the session's name through Claude Code's CLAUDE_PID and "
    "~/.claude/sessions, and a Lead line names a Claude Code session; a Cursor chat has neither",
    ("UserPromptSubmit", "owner_questions.py"): "it tells the session to ask with AskUserQuestion, a Claude Code "
    "tool; the owner's questions reach them in the Claude session (decision 4 of housekeeping-rest)",
    ("Stop", "pr_owner_stop.py"): "make ready records a PR's owner by Claude Code's session id and CLAUDE_PID; a "
    "Cursor chat has neither, so its PRs reach the session-start Unlanded PRs list instead",
    ("SessionEnd", "session_end.py"): "it logs a Claude Code session's end with its statusline context reading "
    "(D1214-8f89); a Cursor chat has neither",
}


def csv_unmapped(path: str = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cursor_unmapped.csv")) -> dict:
    # why: a table in code may not grow (check_hand_tables); later entries are rows of this file
    with open(path, encoding="utf-8", newline="") as handle:
        return {(row["event"], row["script"]): row["reason"] for row in csv.DictReader(handle)}


UNMAPPED.update(csv_unmapped())


class MappingError(Exception):
    pass


@dataclass
class Mapped:
    script: str
    claude: str
    event: str
    matcher: str
    timeout: int

    def entry(self) -> dict[str, object]:
        out: dict[str, object] = {"command": f"python3 {ADAPTER} {self.script}"}
        if self.matcher:
            out["matcher"] = self.matcher
        out["timeout"] = self.timeout
        if self.event in PERMISSION_EVENTS:
            out["failClosed"] = True
        return out


@dataclass
class HookMap:
    mapped: list[Mapped] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)

    def hooks(self) -> dict[str, list[dict[str, object]]]:
        out: dict[str, list[dict[str, object]]] = {}
        for m in self.mapped:
            out.setdefault(m.event, []).append(m.entry())
        return out

    def find(self, script: str, event: str) -> Mapped:
        for m in self.mapped:
            if (m.script, m.event) == (script, event):
                return m
        raise MappingError(f"{script} is not mapped to Cursor's {event!r}")


def hook_script(command: str) -> str:
    try:
        words = shlex.split(command)
    except ValueError:
        words = []
    script = words[1] if len(words) == 2 else ""
    if words[:1] != [f"$CLAUDE_PROJECT_DIR/{LAUNCHER}"] or not script.endswith(".py") or "/" in script:
        raise MappingError(f"hook command {command!r} does not run a script in {HOOKS}/ through {LAUNCHER}")
    return script


def cursor_matcher(matcher: str) -> str:
    names: list[str] = []
    for tool in matcher.split("|"):
        if tool in NO_TOOL:
            continue
        if tool not in TOOLS:
            raise MappingError(f"no Cursor tool for Claude's {tool!r}; add it to TOOLS or NO_TOOL")
        if TOOLS[tool] not in names:
            names.append(TOOLS[tool])
    return "|".join(names)


def cursor_event(event: str, matcher: str, script: str) -> tuple[str, str]:
    if event == "PreToolUse" and matcher == "Bash":
        return SHELL_EVENT, ""
    if "Bash" in matcher.split("|") and matcher != "Bash":
        raise MappingError(
            f"{event} {script}: matcher {matcher!r} mixes Bash with other tools; give Bash its own "
            "group so it runs on beforeShellExecution"
        )
    if event in EVENTS:
        return EVENTS[event], cursor_matcher(matcher) if matcher else ""
    raise MappingError(f"no Cursor event for {event} {script}; map it in EVENTS or list it in UNMAPPED")


def mapping(settings: dict) -> HookMap:
    out = HookMap()
    for event, groups in settings.get("hooks", {}).items():
        for group in groups:
            matcher = group.get("matcher", "")
            for hook in group.get("hooks", []):
                script = hook_script(hook["command"])
                if (event, script) in UNMAPPED:
                    out.skipped.append((f"`{script}` ({event})", UNMAPPED[(event, script)]))
                    continue
                target, match = cursor_event(event, matcher, script)
                if script in GUARDS and target not in PERMISSION_EVENTS:
                    raise MappingError(f"guard {script} maps to {target}, which cannot deny")
                timeout = int(hook.get("timeout", DEFAULT_TIMEOUT))
                if timeout <= MARGIN:
                    raise MappingError(f"{script}: timeout {timeout} s leaves the adapter no time")
                out.mapped.append(Mapped(script, f"{event} {matcher}".strip(), target, match, timeout))
    return out


def load(path: str = SETTINGS) -> HookMap:
    with open(path, encoding="utf-8") as f:
        return mapping(json.load(f))
