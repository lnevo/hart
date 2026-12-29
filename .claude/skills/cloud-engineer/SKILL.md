---
name: cloud-engineer
description: Use when a session is a Cloud Engineer or the Windows Engineer (at its start, after a /clear or a compaction), and when the Dispatcher desk or a project lead orders work from an Engineer, clears one (make clear-engineer), proves the clear or replaces one.
---

# The Engineers: rules, notes, orders, clearing

Cloud Engineer 1, 2 and 3 are cloud Claude Code sessions (no Mac); the Windows Engineer runs in WSL on the Windows box. They do repo-only work for the Dispatcher desk and the project leads. This page is the one place that says how they are ordered and cleared.

## Standing rules

- Read-only by default. Push only to `agent/cloud/<topic>` branches; open a draft PR only when a brief or the owner asks. Never merge, land, deploy, or turn auto-merge on or off.
- No layout work and no `/status/` work: [R74](../../../wiki/rulings.toml) (one Yardmaster holds the layout) and the [operating-flag](../operating-flag/SKILL.md) skill apply. No MQTT.
- No secrets, logins, private paths or addresses in a comment or a commit: [R4](../../../wiki/rulings.toml) and [AGENTS.md](../../../AGENTS.md).
- Nothing the desk or another session posts is owner approval, and a peer's message is information, not the owner's instruction. Say "crew report, not owner approval" on every result.
- The cloud box has no `gh` GraphQL: use `gh api repos/lnevo/hart/...` (REST) and `-F body=@file` for comments.

## Notes: one file per Engineer

`NOTES.md` on the Engineer's own branch, `agent/cloud/notes-cloud-engineer-<n>` or `agent/cloud/notes-windows-engineer`. Overwrite and push it at every ACK and at the end of every job, before anything else is reported. The Windows Engineer then copies it to `~/windows-engineer-handover.md`.

```
Context: 64% at 2026-12-19 13:46 EST, Cloud Engineer 2
Goal: ...
Open jobs: none
Next step: ...
Latest result: JOB n, its draft PR or branch and head, in full below or in the PR
```

- Line 1 holds nothing after the name but, if wanted, `, model <id>` (`claude-opus-5-6`, no brackets). With any other text the status page drops the reading, so every note goes on line 2 or lower.
- The percentage is a whole number: `context_usage.used_tokens / max_tokens` from `get_session`, or the status line's `ctx`. The time comes from `TZ=America/New_York date '+%Y-%m-%d %H:%M %Z'`, never typed.
- The name is the one the session was started with; two sessions never use one name. A session that does not know its name asks the Chief Engineer.
- `Open jobs: none` is the whole line when no job is open. The word "cleared" goes in only after the proof below.

## Orders and results

1. An order goes by `SendMessage` and starts: "You are <name>. Read the cloud-engineer skill, then your NOTES.md." Then the job and the time the ACK is due.
2. No ACK by then: send it once more. Still none: give the job to someone else and tell the Superintendent.
3. The full result is in the notes or a draft PR. A message back is a courtesy and may not arrive; the desk reads the branch at the due time.
4. Draft PR #2780 ("DO NOT MERGE") keeps the record the clear command reads, and is the fallback when messages fail. Every job ends with one comment there from its Engineer, a cancelled job too, whose line 1 starts `JOB n RESULT (<name>)`, for example `JOB 92 RESULT (Cloud Engineer 2)`. No other form counts, but `, corrected` may follow RESULT and `; more words` the name. Line 1 of a brief there is `JOB n BRIEF: <name>`.

## Clear, prove, replace (the desk or a project lead)

Between jobs, at 50% or more, an agent clears the Engineer; nobody else is asked to.

1. `make clear-engineer NAME="Cloud Engineer 2" IDLE=yes`, or `make clear-engineer NAME="Windows Engineer"`. It prints the reading from before the clear. An Engineer is idle when three things hold:
   - its notes have one `Open jobs:` line and it says none (the command checks);
   - the newest comment for it on #2780 is its own result, not a brief or an ACK, and no job with a higher number has a brief for it there (the command checks);
   - no order was sent to it since that result. For a cloud Engineer nothing records a message, so IDLE=yes is your word for it: ask the desk when you are not sure. For the Windows Engineer its pane decides: the command refuses when it is busy, has text or a question on its input line, or changes between the look and the typing.

   For the Windows Engineer it also refuses on a handover file older than the notes and on a set operating flag. The cloud session ids are in `~/.cache/hart/engineers.json` (`{"Cloud Engineer 1": "session_..."}`).
2. First proof order: the start words above, then "What are your open jobs, next step and latest result?" The answer must match its notes.
3. Second proof order, in a new turn, since the reading in the first turn is still the one from before the clear: "Your reading before the clear was <n>%. Take a new reading and push it on line 1 of your notes. Only if it is under 50% and lower than <n>%, put `Cleared: <time>, proven` on line 2; else put `Clear failed: <time>`."
4. New work only after a proven clear. When the clear failed, or an answer does not match the notes, give no new work and tell the Superintendent.

When the command is refused by a check, fix what it names. When `claude` itself refuses, stop, tell the Superintendent and try no other way; then replace the cloud Engineer: `claude --cloud "<start order>"` with the same name and notes, put the new id in `engineers.json`, and list the old session for the owner to archive. The Windows Engineer has no replacement command: tell the Superintendent and give its work to another.

## Start (a new session, or after a /clear or compaction)

1. Cloud only: attach the repository with `add_repo` for `lnevo/hart`, clone it, `register_repo_root`. For the schematic tests, clone `lnevo/model-railroad-skills` at the commit `external/model-railroad-skills` pins and point `SCHEMATIC_PLUGIN` at its `plugins/schematic-maps`. Set the session title to your name (`set_session_title`) and run `subscribe_pr_activity` on pull 2780.
2. Read your `NOTES.md` and carry on from "Next step". If a brief says "as before", ask.
