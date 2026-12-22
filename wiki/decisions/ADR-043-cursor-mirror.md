# ADR-043 — Cursor's files are generated from the Claude Code files

- **Status:** Retired 2026-12-22 (audit Q1, owner): the Cursor mirror, its check and ruling R53 are gone. It was accepted 2026-12-05 (ruling R53), confirming the 2026-11-10 decision to keep `.cursor/` and adapt it
- **Date:** 2026-12-05
- **Deciders:** lnevo
- **Related:** lane P-L15 of [process-reset](../projects/process-reset.md); [ADR-037](ADR-037-one-step-manifest.md) (the check step)

## Context

Claude Code is the main tool. Cursor also works in the repo and reads `AGENTS.md` itself. Until now `.cursor/` held hand-kept copies: a rule, two commands and a guard hook that loaded `.claude/hooks/main_guard.py`. Only the shell guard ran under Cursor. The edit guard, the after-edit checks and the worktree sweep did not, and the copied commands fell behind the Claude ones.

## Decision

1. **`.cursor/` is generated.** `tools/agent/cursor_mirror.py` writes `.cursor/hooks.json`, `.cursor/rules/close-out.mdc` and `.cursor/commands/*.md` from `.claude/settings.json`, `.claude/commands/`, the skills in its `COMMAND_SKILLS` (`whats-left`) and `.claude/agents/`. Each generated Markdown file starts with a "generated, do not edit" line. A command holds its source's description and a link to the source file, which the Cursor agent reads and follows; the steps are not copied. `.cursor/environment.json` stays hand-kept: nothing on the Claude side matches it.
2. **Cursor runs the Claude hooks themselves.** Each hook in `hooks.json` is `python3 .claude/hooks/cursor_adapter.py <hook>.py`. The adapter turns Cursor's hook JSON into the payload Claude Code sends, runs the hook unchanged, and turns its exit code and output into Cursor's reply: exit 2 is `deny` with the hook's message, a `permissionDecision` of `ask` or `deny` carries over, and `additionalContext` becomes `additional_context`. One table, `.claude/hooks/cursor_map.py`, holds the events, tools and mapping; the generator writes `hooks.json` from it and the adapter runs only the hooks it maps, each under the timeout written for it less 5 s (the hook's process group is stopped past it). Claude's timeout carries over, and a hook without one gets 60 s.
   **A guard fails closed.** On a permission event (`beforeShellExecution`, `preToolUse`), and for the guard hooks `main_guard.py` and `edit_guard.py` whatever the payload says, any exit other than 0 or 2, a timeout, a payload the adapter cannot read, an unknown event or hook, and a `Write` call with no file path are a `deny`, with the end of the hook's stderr. `hooks.json` also sets `failClosed` on those hooks. `edit_guard.py` itself refuses an edit with no path and blocks when it fails, as `main_guard.py` does.
3. **The mapping** (Cursor's hooks reference, https://cursor.com/docs/hooks, which redirects to https://docs.grok.com/build/agents-window/hooks, and the third-party hooks page, https://cursor.com/docs/reference/third-party-hooks; read 2026-12-05). A Claude matcher that mixes `Bash` with other tools stops the generator, so a shell guard never lands on `preToolUse` by accident:

   | Claude Code | Cursor |
   |-------------|--------|
   | PreToolUse `Bash` (`main_guard.py`) | `beforeShellExecution` (supports `ask`) |
   | PreToolUse `Edit\|Write\|MultiEdit\|NotebookEdit` (`edit_guard.py`) | `preToolUse` matcher `Write` |
   | PostToolUse `Edit\|Write\|MultiEdit` (`check_after_edit.py`) | `postToolUse` matcher `Write` |
   | PostToolUse `Bash` (`worktree_sweep.py`) | `postToolUse` matcher `Shell` |
   | SessionStart (`worktree_sweep.py`) | `sessionStart` |

4. **What Cursor cannot run.** `subagent_guard.py` on SubagentStop asks a named agent of `.claude/agents/` for its progress file, by Claude Code's agent type and transcript; Cursor's subagents are not those agents. The hooks in a named agent's frontmatter (`subagent_guard.py` on each agent's shell commands) have no Cursor counterpart: Cursor runs no hooks per subagent. Cursor has no notebook edit tool, so `NotebookEdit` is dropped from the matcher. **Known risk:** Cursor's hooks reference gives no `tool_input` example for its `Write` tool; its only file-edit payloads (`beforeReadFile`, `afterFileEdit`) carry `file_path`, which is also Claude Code's key. The adapter reads `PATH_KEYS` in `.claude/hooks/cursor_map.py` (`file_path` first, then `path`, `target_file`), unverified against a live Cursor payload. A `Write` call with none of them is denied with the keys it did carry and where to add the right one, so a wrong guess blocks edits rather than letting them past the guard.
5. **A check keeps them equal.** The `cursor-mirror` step of `tools/pipeline/checks.toml` runs `cursor_mirror.py --check`, on the full and the docs-only path. The generator owns only the files it writes (`hooks.json`, `rules/close-out.mdc`, and one `commands/<name>.md` per Claude command and per skill in `COMMAND_SKILLS`) and the old `hooks/main_guard.py`, which it removes. It never touches another file under `.cursor/` (`mcp.json`, `plans/`, a user's own command, rule or hook). The check fails on an owned file that differs, is missing, or is the old hook, and names the command to regenerate: `python3 tools/agent/cursor_mirror.py`. A new Claude hook event or tool name with no mapping stops the generator until it is mapped or listed as unmapped.

## Consequences

- A change to a Claude hook, command or the whats-left skill reaches Cursor when the generator is rerun, and the check fails until it is.
- No guard code is copied: both tools run the same files.
- Cursor's own import of Claude Code hooks (Settings, Agents, Third-Party Imports; on by default) also reads `.claude/settings.json`. With both on, a hook can run twice under Cursor. Turning that import off in Cursor leaves `.cursor/hooks.json` as the one source; the project hooks file is the one Cursor's docs and forum reports show loading reliably.
