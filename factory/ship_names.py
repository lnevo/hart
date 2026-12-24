# why: the old make variables and targets that make ready, make wt-rm, make land and make land-wait no longer take

from __future__ import annotations

import sys

GONE = {
    "ready": {
        "REMOTE": "run make remote on its own before make ready",
        "BG": "make ready runs in the foreground, there is no make ready-wait",
        "NEW_PR": "make wt TOPIC=<topic> for the next change, one PR per worktree",
        "ETA": "post it with make note ETA=",
        "BRANCH": "the branch is agent/claude/<worktree folder>",
        "TOPIC": "the topic is the worktree folder",
        "ONEOFF": "write the Lane line in BODY_FILE",
        "BODY": "write the text to a file and pass BODY_FILE=",
    },
    "wt-rm": {
        "FORCE_LOCK": "make wt-rm refuses a live lock; end that session first",
        "SAVE_PATCH": "unpushed commits are saved under refs/rescue/ first",
    },
}
RETIRED = {
    "land": "use make highball PR=N",
    "land-wait": "use make highball-wait PR=N",
    "ready-wait": "BG=1 is gone; make ready runs in the foreground",
    "dependabot-batch": "GitHub's auto-merge in check.yml merges the green Dependabot PRs; there is no batch to run",
}


COMMANDS = ("refuse", "retired")


def parsers(sub) -> None:
    sub.add_parser("retired", usage="make land").add_argument("target", choices=sorted(RETIRED))
    gone = sub.add_parser("refuse", usage="make ready|wt-rm")
    gone.add_argument("target", choices=sorted(GONE))
    gone.add_argument("given", nargs="*")


def command(args) -> int:
    if args.cmd == "retired":
        print(f"make {args.target}: {RETIRED[args.target]}", file=sys.stderr)
        return 2
    lines = [f"make {args.target}: {n}= is gone; {GONE[args.target][n]}" for n in args.given if n in GONE[args.target]]
    if lines:
        print("\n".join(lines), file=sys.stderr)
    return 2 if lines else 0
