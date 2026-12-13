# Lessons

The one log of lessons and things to improve that are not a missed definition of done, an incident or an owner ask (owner D1213-8412). A lesson here is not a loose end, an Open work line or a new project.

How it works:

- **Adding.** One line per lesson under "Log": the date, the project or lane, and what went wrong or could be better, in a sentence. A project close that asks no retro (`make close-project` without `RETRO=`) puts its lessons here.
- **Retros.** A retro is asked only on a missed definition of done, an incident or an owner ask (`make close-project PROJECT=<slug> RETRO=miss|incident|owner`), with at most 3 fixes, each a lane, a PR or none.
- **Review.** Monthly, on the report cards' rescore day (owner D1213-6e87). Count the month's friction with `python3 factory/agent/friction.py --since <the last review's date> --json` and set the counts beside the log. Pick at most 3 lessons to fix, each a lane or a PR. Every other line is dropped (deleted) or marked `watching` with the review date. Write the review's date, the counts and the picks under "Reviews".

## Log

- 2026-12-13, repo-trim P1 (#2550): the high review left 7 nits on the progress lines, none fixed: a skipped or timed-out suite counts its guessed tests as run (random_order.py); run_tests.py --here records timings on CI while the other writers skip CI; the ETA median never ages old rows and mixes sequential and parallel 'unit' runs (run_progress.py); a run slower than its past prints "~0s left" until it ends; ready.py's step finish runs only on OSError and ReadyError, not in a finally; an unlisted step name is taken as the last step; ready.py's cwd test switch turns logging off when make ready runs from a subfolder.
## Reviews
