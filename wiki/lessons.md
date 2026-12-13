# Lessons

The one log of lessons and things to improve that are not a missed definition of done, an incident or an owner ask (owner D1213-8412). A lesson here is not a loose end, an Open work line or a new project.

How it works:

- **Adding.** One line per lesson under "Log": the date, the project or lane, and what went wrong or could be better, in a sentence. A project close that asks no retro (`make close-project` without `RETRO=`) puts its lessons here.
- **Retros.** A retro is asked only on a missed definition of done, an incident or an owner ask (`make close-project PROJECT=<slug> RETRO=miss|incident|owner`), with at most 3 fixes, each a lane, a PR or none.
- **Review.** Monthly, on the report cards' rescore day (owner D1213-6e87). Count the month's friction with `python3 factory/agent/friction.py --since <the last review's date> --json` and set the counts beside the log. Pick at most 3 lessons to fix, each a lane or a PR. Every other line is dropped (deleted) or marked `watching` with the review date. Write the review's date, the counts and the picks under "Reviews".

## Log

## Reviews
