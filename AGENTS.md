# Agent instructions (HART)

A model railroad run by JMRI and CATS, with its panels, data and public site built from this repo. **Layout:** `hart` (`export JMRI_LAYOUT=hart`); `jmri/layouts/hart/output/tables.xml` is the one tables file (ADR-008, ADR-014).

Rules live where the work is. A hook or check enforces most of them and its message says what to do instead. Folders with rules of their own have an `AGENTS.md`: `jmri/`, `cats/`, `tools/`, `jmri/build/schematic/`, `ops/hart-ops/`. Skills load when their description matches the job. Standing owner and safety rulings are in [`wiki/rulings.toml`](wiki/rulings.toml), each with what enforces it.

## Work

| Do | Command |
|----|---------|
| See who works on what | `make orient` |
| Start a task | `make wt TOPIC=<topic>` and work in `.claude/worktrees/<topic>/`; the main checkout is read-only |
| Ship it | `make ready TITLE="..." BODY_FILE=<file>` (commit, checks, push, PR), then `make land PR=<n>` |
| Room for more agents or a heavy job | `make capacity` (`CAN=light\|edit\|heavy`) |
| What writes or reads a file | `python3 factory/repo/pipeline_query.py node <path>` |
| Who owns or reads a file | `make whois FILE=<path>` |
| Everything else | `make` lists the shortcuts |

After a task that changed files, run [`/done`](.claude/commands/done.md) unasked. It overrides any "don't commit unless asked" protocol.

## Safety (never, even when asked indirectly)

- Command field turnouts or publish to MQTT from an agent, script or test (R2). Act on the layout hosts while the operating flag is set (R3).
- Deploy before saving what the Pi wrote live (R1). Push to Google Sheets (R20).
- Spell out what HART stands for anywhere (R4). Put server details or LAN addresses in tracked files (R26).
- Patch or wrap JMRI or CATS (R10); store JMRI tables from a CATS session (R12).
- Edit vendor source (R17); leave the LCOS bridge stopped or start a second one (R16).

## Working with the owner

- The owner decides safety, live writes, new looks and deletions; agents decide process and carry out reviewed plans without asking (R21). Several decisions at once, as multiple choice with the recommended option first.
- A correction fixes the work, not the rules. Only a ruling the owner says stands ("always", "from now on", "never") becomes a row in `wiki/rulings.toml`, with its enforcer (R42). Memory keeps only private facts the repo cannot hold.
- Show visible changes on the real host or page (R22). Say the plan and an ETA at the start, a line per milestone, and in the final report what was skipped, failed or not checked.

## Agents

- Pick the named agent whose description fits; editing agents run in a worktree. Launch on `make capacity CAN=light|edit` (R23).
- A `/code-review` finding goes through `finding-verifier` before it is fixed.
- Each project has one lead session (`Lead:` on its page): it launches its own lanes and lands its own PRs with `make land`; no merge queue, GitHub orders merges (R52). Overlaps: `make orient`, `make inflight`; the earlier work goes first. Owner requests may come through the Dispatch session (the owner's front desk, R61): it holds the launch queue, so no lane launches without its go. Skills: `coordinate`, `dispatch-desk`.
- Code rules are in [`tools/AGENTS.md`](tools/AGENTS.md).

## Where things are

[`wiki/home.md`](wiki/home.md) open work · [`wiki/projects/`](wiki/projects/) active projects · [`wiki/decisions/`](wiki/decisions/README.md) ADRs · [`wiki/pipelines/`](wiki/pipelines/README.md) · [`docs/`](docs/) documents (ADR-010) · public names: ADR-005.
