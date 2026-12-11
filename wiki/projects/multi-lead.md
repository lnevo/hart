# Multi-lead: one lead per project (2026-12-11)

Status: active
Coordinator: Coordinator agent model across projects, since 2026-12-11 01:30

Goal: Several projects run at once, each led by its own session. No session holds a merge queue or approves another's merges. The shared parts (merge order, main red, deploys, shared files, capacity) are run by tools, not by a person.

## Why

- Today one session, the coordinator, both leads its own project and gates everyone: the `ready #N` / `go #N` handshake, the plan check before any lane starts, the shared-file owner, every deploy. Its `Coordinator:` line sits on one project's page, so the other projects' leads all have to go through it.
- GitHub already puts merges in order (main must be up to date and `check` must pass, R52), and `make land` already refuses while main is red. The handshake adds a wait and does no checking of its own.
- The owner is starting several projects at once (2026-12-11). Interim rules went to every session the same day: each lead lands its own PRs, overlaps are settled through `make orient` and `make inflight`, shared files and website deploys are announced, and layout deploys go through the owner.

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| ML-L1 | `Lead:` line instead of `Coordinator:`: orient prints `Leads:` per project (old lines still read), takeover writes `Lead:`, `check_coordinator_lines.py` follows; "the coordinator" reworded in hooks, `ready.py`, `land.py`, `lane.js` and the Makefile help ([detail](#ml-l1)) | process-engineer, high review | | | |
| ML-L2 | Locks instead of a person: one deploy lock for the website and layout deploys, shared-file claims, and an "Up for grabs" list in orient for cross-project work nobody owns ([detail](#ml-l2)) | process-engineer, high review | ML-L1 | | |
| ML-L3 | Docs: coordinate skill, `handoff-notes.md`, `merging.md`, session-lifecycle, `wiki/AGENTS_GIT.md`, `AGENTS.md` for several leads ([detail](#ml-l3)) | docs-keeper | ML-L1 | | |

## Lane detail

### ML-L1

- The page line becomes `Lead: <session name>, since YYYY-MM-DD HH:MM`. Readers take both `Lead:` and `Coordinator:` until no active page carries the old one; writers write `Lead:`.
- `make orient` prints one `Leads:` line per active project and no `Queue:` line. No lead on an active page is a warning for that page, not "ask every session before merging".
- `make takeover PROJECT=` sets that page's `Lead:` line only. `make close-project` removes either line.
- Reword messages and docstrings that send work to "the coordinator" (subagent guard hints, `eta_nudge.py`, `ready.py`'s attribution message, `land.py`, `lane.js`, the Makefile help) to "the lead" or "the session that launched you". No guard allows or refuses anything new.
- Tests: two active pages with two leads; a page with an old `Coordinator:` line; takeover writing `Lead:`.

### ML-L2

- **Deploy lock:** the website deploy and the layout-host deploy each take one lock (`~/.cache/hart/`, holder session and pid, released on exit, a dead holder's lock taken over with a line saying so). A second deploy while it is held stops and names the holder. Layout deploys still go through the owner (R1, R3 unchanged).
- **Shared-file claims:** `make claim FILE=<path>` / `make unclaim FILE=` for the files every lane shares (`factory/pipeline/checks.toml`, `factory/check.sh`, `factory/ci/unit_decls.py`). `make inflight` and the edit guard name the holder. Warn, don't block (as the edit guard does today).
- **Up for grabs:** orient lists the cross-project work nobody owns (main red with no `Fixes main red` PR, unlanded unowned PRs from `pr_unlanded.py`, report-card drops from the session-start hook, worktrees the sweep says need a look), each with the command to claim it.
- Tests for each, the error paths included (a stale lock, a dead pid, two claims on one file).

### ML-L3

Rewrite for several leads, keeping each page's other rules: no merge queue and no `ready`/`go`; a lead lands its own PRs; overlaps go through `make orient` and `make inflight` and the earlier work goes first; shared files and deploys through ML-L2's claims and lock; owner decisions asked by each lead with the project's name first; the Up-for-grabs list. Files: `.claude/skills/coordinate/SKILL.md` and its `handoff-notes.md`, `merging.md`, `brief-reference.md`; `.claude/skills/session-lifecycle/SKILL.md`; `.claude/skills/dashboard/SKILL.md` where it names the coordinator; `wiki/AGENTS_GIT.md`; `AGENTS.md` (still one screen). Skill descriptions keep their triggers.

## Next

- ML-L1, then ML-L2 and ML-L3 (one edit slot was free at the start).
- Before closing: every active page carries `Lead:`, and the readers of the old line go.
