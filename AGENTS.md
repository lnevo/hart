# Agent instructions (HART)

A model railroad run by JMRI and CATS, with its panels, data and public site built from this repo. **Layout:** `hart` (`export JMRI_LAYOUT=hart`); `jmri/layouts/hart/output/tables.xml` is the one tables file (ADR-008, ADR-014).

Hooks and checks enforce most rules and say what to do instead. Folders with rules of their own have an `AGENTS.md`: `jmri/`, `cats/`, `tools/`, `jmri/build/schematic/`, `ops/hart-ops/`. Standing owner and safety rulings are in [`wiki/rulings.toml`](wiki/rulings.toml), each with what enforces it.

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

- Command the layout unless you are the Yardmaster for that task; act on the layout computers unless you are that Yardmaster (subject to the deploy stop of R78) or no holder is set and you use a defined host script (deploy, STS update, PanelPro start and stop, ops-pull) on the Pi with its documented operations, never ad-hoc shell, directly or through a script (R74, R78); do anything on the Windows box or its WSL while any holder is set, though with none set it is open to agents as the Mac is (R74); never publish to command topics, and never from a test, CI, check, build, deploy script or no-holder host operation (R74, the `operating-flag` skill).
- Deploy before saving what the Pi wrote live (R1).
- Spell out what HART stands for anywhere (R4). Put server details, logins, keys or public IP addresses in tracked files (R26).
- Patch or wrap JMRI or CATS (R10); store JMRI tables from a CATS session (R12).
- Edit vendor source (R17); leave the LCOS bridge stopped or start a second one (R16).

## Working with the owner

- Agents decide process and carry out reviewed plans without asking. Questions go to the advisor first: a confident answer is acted on and listed for the owner's review, an unsure one goes to the owner with context, a pick and a confidence. Safety, live writes, new looks and deletions always go to the owner, except Pi, Windows and website deploys by the defined process (R21, R78). Several decisions at once, as multiple choice with the recommended option first.
- Running the railroad (moving a car, setting a train, a session) is done live in its own tools; only building the railroad or the factory goes through the repo (R71).
- A correction fixes the work, not the rules. Only a ruling the owner says stands ("always", "from now on", "never") becomes a row in `wiki/rulings.toml`, with its enforcer (R42). Memory holds private facts only.
- When the owner asks to reword a rule seen on any page that lists rules, change the source: the row in `wiki/rulings.toml` and every file that repeats it, through a PR (`rulings.toml` is a risky path: `/code-review high` and a `Reviewed:` line); the page follows.
- A second request of the same nature: ask the owner "Are we working on <topic> as a project?" ([`one-off.md`](.claude/skills/coordinate/one-off.md)).
- Show visible changes on the real host or page (R22). Say the plan and an ETA at the start, a line per milestone, and in the final report what was skipped, failed or not checked.
- Post a one-line `Brief:` or `Decision:` at the start of a PR body or comment; the portal's News feed copies it (D1214-1e1e).

## Agents

- Pick the named agent whose description fits; editing agents run in a worktree. A project's lead launches its lanes on `make capacity` (R23) and a go from Dispatch when one runs (R61), and lands its PRs with `make land` (R52).
- A lead plans with the owner, answers questions, launches background workers and lands their PRs; workers build, review and measure; the lead keeps its project page's hand-off current.
- A `/code-review` finding goes through `finding-verifier` before it is fixed.
- Code rules are in [`tools/AGENTS.md`](tools/AGENTS.md).

## Where things are

[`wiki/home.md`](wiki/home.md) open work · [`wiki/projects/`](wiki/projects/) active projects · [`wiki/decisions/`](wiki/decisions/README.md) ADRs · [`wiki/pipelines/`](wiki/pipelines/README.md) · [`docs/`](docs/) documents (ADR-010) · public names: ADR-005.
