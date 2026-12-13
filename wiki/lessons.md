# Lessons

The one log of lessons and things to improve that are not a missed definition of done, an incident or an owner ask (owner D1213-8412). A lesson here is not a loose end, an Open work line or a new project.

How it works:

- **Adding.** One line per lesson under "Log": the date, the project or lane, and what went wrong or could be better, in a sentence. A project close that asks no retro (`make close-project` without `RETRO=`) puts its lessons here.
- **Retros.** A retro is asked only on a missed definition of done, an incident or an owner ask (`make close-project PROJECT=<slug> RETRO=miss|incident|owner`), with at most 3 fixes, each a lane, a PR or none.
- **Review.** Monthly, on the report cards' rescore day (owner D1213-6e87). Count the month's friction with `python3 factory/agent/friction.py --since <the last review's date> --json` and set the counts beside the log. Pick at most 3 lessons to fix, each a lane or a PR. Every other line is dropped (deleted) or marked `watching` with the review date. Write the review's date, the counts and the picks under "Reviews".

## Log

- 2026-12-13, loose-ends (lead tenure page, D1213-fd94): a tenure page worktree needs a marker the worktree sweep honours. A page Claimed line is not one, and a branch name an earlier PR used (`agent/claude/loose-ends-page`, LE-0 #2496) reads as `reused` and up for grabs. A fresh branch name with uncommitted edits reads as `no-pr-dirty`, which the sweep keeps as live work.
- 2026-12-13, loose-ends (LE-11 + LE-22 batched in #2554, D1213-fd94): a PR body's Lane line names one lane id, so the batched lane (LE-22) kept an ETA that passed. No command marks a lane merged or clears its ETA; the lead moved the ETA to the close. Batching under D1213-fd94 needs a Lane line for several ids, or a way to end a lane's ETA.

## Reviews
