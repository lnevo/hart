# Briefs, and what every agent follows

## Brief template

```
Repo: <path>. Read AGENTS.md first and follow it.
Goal: <one or two sentences>. Already ruled out: <...>.
Do what was asked and stop. A possible risk is a sentence in your report, not a
  reason to add a rule, guard, test, approval or review round nobody asked for.
Scope: <paths you may change>. Do not touch: <paths other agents own>.
In flight: when the edit guard says other work is changing a file, leave it alone
  unless this brief names them.
Decisions and rulings that apply: <...>.
Checks you cannot run yourself: <steps and who runs them, or none>.
Scratch: <scratchpad>/<topic>/ only.
Ship: make ready TITLE="..." BODY_FILE=<file>. Do not land it.
  Review: <none, or why this one gets a review>.
Report: PR number, head SHA, what changed, what you checked, and what was
  skipped, failed or left. At most 12 lines.
```

A read-only job drops the Scope, In flight and Ship lines.

**Size.** An agent stops at the `maxTurns` in its `.claude/agents/` file. Split a job likely to use over 70% of that. Ship builder code first and regenerate its outputs in a second job.

**What the worker cannot reach.** When only the lead can reproduce a failure (a host, a deploy), put the command and its exact output in the brief. Name who runs a step the worker may not, such as `make twin` for a mast change. Files the worker's own builders rewrite are in scope.

## Every agent

**Editing agents:**

- Edit with the Edit or Write tool, never a `python3 -` or `-c` script.
- `make ready` runs the tests of what you changed and of what imports it; do not run them all first. Run the tests of a caller that runs your script by its path with `make test TESTS="<folder or file>"`. CI does not run the rest.
- Ship with `make ready` and nothing in front of it. It is your only checkpoint, so run it after each stage of a long job. The body follows the [PR template](../../../.github/pull_request_template.md). Run it again from the same worktree to push a fix. A new PR is a new job.
- Never merge, deploy or act on a host. Do not edit `wiki/projects/`; the lead does.
- Do not start a review of your own PR.
- Run each command once. Wait on a background command's own notice, with no polling loop.
- When a guard refuses a command or a permission prompt appears, stop that step and report the command and the reason. Never wrap it or loosen the guard.
- When the job is bigger than the brief, stop at a clean point and say what is left.

**Read-only agents** change no tracked file and act on no host. For something on the Pi, give the exact command in the report. Report what you found and what you did not check.

## Code

Code rules are in [`tools/AGENTS.md`](../../../tools/AGENTS.md). Read your diff once for the faults seen most here: a silent fallback, a git or subprocess failure shown as a traceback, a path that breaks in a worktree or another folder, and a check that compares more than it claims.

Traps:

- A test that reads the private AnyRail plan must skip without it, as on GitHub. Run it once with `ANYRAIL_PLAN` set to a missing path.
- Changes to `external/model-railroad-skills` are made in the lead's worktree.

## Outside crew

Outside crew (Grok, Codex, Neon) run one-shot jobs from a job folder: `brief.txt` in, then the result and `run.log`. The first line of the brief says what the crew may read. They never touch `~/hart`, git, hosts or MQTT. The lead that launched the job checks the result.
