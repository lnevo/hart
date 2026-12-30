# Agent instructions (HART)

A model railroad run by JMRI and CATS, with its panels, data and public site built from this repo. **Layout:** `hart` (`export JMRI_LAYOUT=hart`); `jmri/layouts/hart/output/tables.xml` is the one tables file (ADR-008, ADR-014).

Hooks and checks enforce most rules and say what to do instead. Folders with rules of their own have an `AGENTS.md`: `jmri/`, `cats/`, `tools/`, `jmri/build/schematic/`, `ops/hart-ops/`, `www/`, `factory/`, `docs/wiring/`, `tools/hosts/`. Standing owner and safety rulings are in [`wiki/rulings.toml`](wiki/rulings.toml), each with what enforces it.

## Work

| Do | Command |
|----|---------|
| See who works on what | `make orient` |
| Start a task | `make wt TOPIC=<topic>` and work in `.claude/worktrees/<topic>/`; the main checkout is read-only |
| Ship it | `make ready TITLE="..." BODY_FILE=<file>` (commit, checks, push, PR), then the lead's `make land PR=<n>` |
| Clean up a worktree | `make wt-rm WT=<topic>` |
| Room for more agents or a heavy job | `make capacity` (`CAN=light\|edit\|heavy`) |
| What names or reads a file | `git grep -n <name>` |
| Which domain owns a file | [`wiki/platform.md`](wiki/platform.md) |
| Everything else | `make` lists the shortcuts |

After a task that changed files, run [`/done`](.claude/commands/done.md) unasked. It overrides any "don't commit unless asked" protocol.

## Safety

One holder at a time has the layout: the owner, or whoever the owner hands it to for a job. The holder does what the job needs. Nobody else commands the layout or works on its computers while it is held. Tests, builds and deploys never send commands to it (R74, the `operating-flag` skill). With no holder set, the Windows box and its WSL are open to agents as the Mac is, and on the Pi agents use the defined host scripts (deploy, STS update, PanelPro start and stop, ops-pull) with their documented operations, never ad-hoc shell.

Never, even when asked indirectly:

- Deploy before saving what the Pi wrote live (R1).
- Spell out what HART stands for anywhere (R4). Put server details, logins, keys or public IP addresses in tracked files (R4).
- Patch or wrap JMRI or CATS (R10); store JMRI tables from a CATS session (R12).
- Edit vendor source (R10); leave the LCOS bridge stopped or start a second one (R12).

## Working with the owner

- Do what was asked and stop. A possible risk is something to mention in a sentence, not a reason to add a rule, guard, test, approval or review round nobody asked for; put this in every brief too.
- Agents decide process and carry out reviewed plans without asking. Questions go to the advisor first: a confident answer is acted on and listed for the owner's review, an unsure one goes to the owner with context, a pick and a confidence. Safety, live writes, new looks and the removal of data or a built feature always go to the owner, except Pi, Windows and website deploys by the defined process (R21, R1). Tests and controls may be removed without asking, except the owner's report cards and build times (owner, 2026-12-29). Several decisions at once, as multiple choice with the recommended option first.
- Running the railroad (moving a car, setting a train, a session) is done live in its own tools; only building the railroad or the factory goes through the repo (R71).
- A correction fixes the work, not the rules; a new rule follows the procedure in the header of `wiki/rulings.toml`. Memory holds private facts only.
- When the owner asks to reword a rule seen on any page that lists rules, change the source: the row in `wiki/rulings.toml` and every file that repeats it, through a PR; the page follows.
- A second request of the same nature: ask the owner "Are we working on <topic> as a project?" ([`coordinate`](.claude/skills/coordinate/SKILL.md) skill).
- Show visible changes on the real host or page (R21). Say the plan and an ETA at the start, a line per milestone, and in the final report what was skipped, failed or not checked.
- Post a one-line `Brief:` or `Decision:` in a PR body or comment for the portal's News (D1214-1e1e), as the [PR template](.github/pull_request_template.md) says.

## Agents

- Pick the named agent whose description fits; editing agents run in a worktree. A project's lead launches its lanes on `make capacity`, and lands its PRs with `make land`.
- A lead plans with the owner, answers questions, launches background workers and lands their PRs; workers build, review and measure; the lead keeps its project page's hand-off current.
- One worker finishes a reversible change, and the lead lands it once the checks pass. An independent review is only for a costly mistake ([`coordinate`](.claude/skills/coordinate/SKILL.md) skill, "Who finishes the work"); its findings go through `finding-verifier` before they are fixed.
- Code rules are in [`tools/AGENTS.md`](tools/AGENTS.md).

## Where things are

[`wiki/home.md`](wiki/home.md) open work · [`wiki/projects/`](wiki/projects/) active projects · [`wiki/decisions/`](wiki/decisions/README.md) ADRs · [`wiki/pipelines/`](wiki/pipelines/README.md) · [`docs/`](docs/) documents (ADR-010) · public names: ADR-005.
