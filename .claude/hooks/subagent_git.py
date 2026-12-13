from __future__ import annotations

import re
from dataclasses import replace
from typing import Literal

import shell_parse
from shell_parse import SimpleCommand, base
from subagent_interp import expands

BLOCKED_GIT = {
    "commit",
    "push",
    "pull",
    "merge",
    "rebase",
    "reset",
    "stash",
    "switch",
    "checkout",
    "restore",
    "clean",
    "cherry-pick",
    "revert",
    "am",
    "apply",
    "rm",
    "mv",
    "add",
}
GIT_WRITING = {
    "branch": {"-d", "-D", "-m", "-M", "-c", "-C", "--delete", "--move", "--copy", "-f", "--force"},
    "worktree": {"add", "remove", "move", "prune"},
    "tag": {"-d", "--delete", "-a", "-s", "-f"},
    "submodule": {"update", "add", "deinit", "sync"},
}
GH_WRITING = {
    "merge",
    "create",
    "close",
    "edit",
    "comment",
    "delete",
    "review",
    "reopen",
    "ready",
    "lock",
    "unlock",
    "rerun",
    "cancel",
    "upload",
    "transfer",
    "archive",
    "fork",
    "sync",
}
GH_WORKFLOW_WRITING = {"run", "enable", "disable"}
GIT_SAFE_KEY = re.compile(
    r"user\.[a-z]+|color\..+|advice\..+|core\.(quotepath|autocrlf)|init\.defaultbranch"
    r"|safe\.directory|commit\.gpgsign",
    re.S,
)
GIT_VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--config-env"}
GH_VALUE_OPTIONS = {"-R", "--repo"}
FETCH_FLAGS = {"-q", "--quiet", "--prune", "-p", "--tags", "-t", "--no-tags"}
GIT_READING = {"show", "grep", "log", "diff", "rev-parse"}
GIT_STASH_READING = {"list", "show"}
GIT_RUNNING_LONG = ("output", "open-files-in-pager", "ext-diff", "textconv", "exec-path")
GIT_LONG_ALLOWED = {"text"}
GH_API_FILTERS = {"-q", "--jq", "-t", "--template"}
GH_API_FIELDS = {"-f", "-F", "--field", "--raw-field"}
GH_API_SENDS = {"-X", "--method", "--input"}
GH_API_VALUES = {"-H", "--header", "-p", "--preview", "--hostname", "--cache"} | GH_API_FILTERS
GRAPHQL_WRITE = re.compile(r"(?<![\w$])(mutation|subscription)(?!\w)", re.I)
APPLY_READS = {"--check", "--stat", "--numstat", "--summary"}  # why: with one of these git apply only reports
APPLY_WRITES = ("apply", "build-fake-ancestor")  # why: --apply applies anyway; the other writes the named file
APPLY_FLAGS = {"-R", "--reverse", "-v", "--verbose", "-q", "--quiet", "--index", "--cached", "-z", "--recount", "-3"}
APPLY_ATTACHED = re.compile(r"--[a-z-]+=.*|-p\d+|-C\d+")  # why: a value given in the same word takes no other word
Problem = Literal["", "gh-write", "git-runs-program", "git-fetch-form", "git-write"]
GIT_WRITE_HINTS = {
    "put-back": "To put back a file tracked in HEAD: git show HEAD:./<path> > <scratchpad>/x && cat <scratchpad>/x"
    " > <path> (git cat-file -e HEAD:./<path> first says whether HEAD has it; origin/main in place of HEAD only when"
    " you want main's version). To set your change aside first: cp <path> <scratchpad>/, and cp it back after.",
    "put-back-ref": "To take a file as <ref> has it: git show <ref>:./<path> > <scratchpad>/x && cat <scratchpad>/x"
    " > <path> (git cat-file -e <ref>:./<path> first says whether <ref> has it).",
    "clean": "Remove untracked files with plain rm <path>.",
    "unstage": "Nothing to unstage: make ready stages only the files you name in FILES; leave the index alone.",
    "files": "make ready stages its FILES by name, new and deleted files too, then runs manifest.py check and"
    " build_pipeline_map.py --check; delete or move with plain rm or mv.",
    "ship": "make ready commits the FILES you name and pushes the branch.",
    "merge": "make sync-main merges origin/main into your branch; to read another branch or commit:"
    " git show <ref>:<path>, or git fetch -q origin pull/N/head then git show FETCH_HEAD:<path>.",
    "switch": "Your worktree stays on its own branch (make wt made it; make ready names it). To read another branch"
    " or commit: git show <ref>:<path>, git log <ref> or git diff HEAD <ref>; a PR: git fetch -q origin pull/N/head"
    " then git show FETCH_HEAD:<path>; to take in origin/main: make sync-main.",
    "untrack": "To stop tracking a file and keep it: add its line to .gitignore, mv <path> <scratchpad>/, run make"
    " ready with FILES naming <path> and .gitignore (it commits the deletion), then mv the file back.",
    "branch": "Your branch comes with your worktree (make wt) and make ready names it; report any other branch"
    " need to the main session.",
    "tag": "Tags are the lead's; report the need to the session that launched you.",
    "apply": "A subagent does not apply patches: make the change with the Edit tool, then make ready.",
    "submodule": "To check out the submodules the checks need in your own worktree: make wt-submodules."
    " git submodule update --init passes only for an isolated agent in its own agent-<id> worktree,"
    " with no cd in the line (wiki/AGENTS_GIT.md); elsewhere report the check that needs it to the main session.",
    "worktree": "Worktrees are made with make wt and removed by the sweep; report the need to the main session.",
    "other": "Report it to the main session.",
}
# why: without `--`, git checkout <word> may name a file, so the checkout hint also gives the put-back form
CHECKOUT_PATH = (
    " If the word after git checkout is a file path, put the file back with: git show HEAD:./<path> >"
    " <scratchpad>/x && cat <scratchpad>/x > <path>."
)
GIT_WRITE_GROUP = {
    "checkout": "put-back",
    "restore": "put-back",
    "stash": "put-back",
    "reset": "put-back",
    "clean": "clean",
    "add": "files",
    "rm": "files",
    "mv": "files",
    "commit": "ship",
    "push": "ship",
    "merge": "merge",
    "pull": "merge",
    "rebase": "merge",
    "cherry-pick": "merge",
    "switch": "switch",
    "am": "merge",
    "branch": "branch",
    "tag": "tag",
    "submodule": "submodule",
    "worktree": "worktree",
}
NEW_BRANCH = {"-b", "-B", "--orphan", "-c", "-C", "--create", "--force-create"}
REVERSE = {"-R", "--reverse"}


def git_subcommand_at(args: list[str]) -> int:
    i = 0
    while i < len(args) and args[i].startswith("-"):
        i += 2 if args[i] in GIT_VALUE_OPTIONS else 1
    return min(i, len(args))


def git_subcommand(args: list[str]) -> str:
    at = git_subcommand_at(args)
    return args[at] if at < len(args) else ""


def stash_reads(args: list[str]) -> bool:
    at = git_subcommand_at(args)
    return args[at : at + 1] == ["stash"] and args[at + 1 : at + 2] != [] and args[at + 1] in GIT_STASH_READING


def git_runs(args: list[str]) -> str:
    sub = git_subcommand(args)
    # why: stash list and show take the log and diff options that write a file or run a program
    if sub not in GIT_READING and not stash_reads(args):
        return ""
    for word in args:
        if word == "--":
            break
        if word.startswith("--"):
            name = word[2:].split("=", 1)[0]
            if any(
                name.startswith(opt) or (len(name) >= 4 and name not in GIT_LONG_ALLOWED and opt.startswith(name))
                for opt in GIT_RUNNING_LONG
            ):
                return word
        # why: git grep bundles short options (-iOsh), so any O in one opens a pager program
        elif word.startswith("-O") or (sub == "grep" and word.startswith("-") and "O" in word):
            return word
    return ""


def git_config_runs(args: list[str]) -> str:
    i = 0
    while i < len(args) and args[i].startswith("-"):
        opt = args[i]
        if opt in ("-c", "--config-env"):
            setting = args[i + 1] if i + 1 < len(args) else ""
            if not GIT_SAFE_KEY.fullmatch(setting.split("=", 1)[0].strip().lower()):
                return f"{opt} {setting}".strip()
        elif opt.startswith("--config-env=") and not GIT_SAFE_KEY.fullmatch(opt.split("=", 2)[1].strip().lower()):
            return opt
        i += 2 if opt in GIT_VALUE_OPTIONS else 1
    return ""


def plain_fetch(args: list[str]) -> bool:
    i = 0
    while i < len(args):
        word = args[i]
        if word == "--depth" and i + 1 < len(args) and args[i + 1].isdigit():
            i += 2
            continue
        if word.startswith("-") and word not in FETCH_FLAGS and not re.fullmatch(r"--depth=\d+", word):
            return False
        if not word.startswith("-") and (":" in word or word.startswith("+")):
            return False
        i += 1
    return True


def gh_words(args: list[str], count: int = 2) -> list[str]:
    words: list[str] = []
    i = 0
    while i < len(args) and len(words) < count:
        if args[i] in GH_VALUE_OPTIONS:
            i += 2
            continue
        if not args[i].startswith("-"):
            words.append(args[i])
        i += 1
    return words


def gh_api_parts(args: list[str]) -> tuple[str, list[tuple[str, str]]] | None:
    endpoint, fields, i = "", [], 0
    while i < len(args):
        word = args[i]
        if word in GH_API_SENDS or word.startswith(("--method=", "--input=")) or short_sends(word):
            return None
        if word in GH_API_FIELDS:
            fields.append((word, args[i + 1] if i + 1 < len(args) else ""))
            i += 2
            continue
        field = attached_field(word)
        if field:
            fields.append(field)
        elif word in GH_API_VALUES:
            i += 1
        elif not word.startswith("-") and not endpoint:
            endpoint = word
        i += 1
    return endpoint, fields


def short_options(word: str) -> bool:
    return word.startswith("-") and not word.startswith("--")


def short_sends(word: str) -> bool:
    return short_options(word) and word[1:2] not in ("f", "F") and bool(set(word[1:]) & {"X", "f", "F"})


def attached_field(word: str) -> tuple[str, str] | None:
    if word.startswith(("--field=", "--raw-field=")):
        return word.split("=", 1)[0], word.split("=", 1)[1]
    if short_options(word) and word[1:2] in ("f", "F"):
        return word[:2], word[2:]
    return None


def gh_api_writes(args: list[str]) -> bool:
    parts = gh_api_parts(args)
    if parts is None:
        return True
    endpoint, fields = parts
    if not fields:
        return False
    queries = [value[len("query=") :] for _option, value in fields if value.startswith("query=")]
    reads_file = any(opt in ("-F", "--field") and value.partition("=")[2].startswith("@") for opt, value in fields)
    return endpoint != "graphql" or len(queries) != 1 or reads_file or bool(GRAPHQL_WRITE.search(queries[0]))


def quoted_use(word: str, values: dict[str, str]) -> str | None:
    found = re.fullmatch(shell_parse.QUOTED_DOLLAR + r"(?:([A-Za-z_]\w*)|\{([A-Za-z_]\w*)\})", word)
    name = found and (found[1] or found[2])
    return values.get(name) if name else None


def gh_api_spelled(cmd: SimpleCommand, values: dict[str, str]) -> SimpleCommand:
    words = list(cmd.words)
    plain = [w.translate(shell_parse.UNMARK) for w in words]
    if not words or base(plain[0]) != "gh" or gh_words(plain[1:], 1) != ["api"]:
        return cmd
    if any(m.startswith("-") for m in cmd.scope):
        return cmd
    mark = str.maketrans({"$": shell_parse.LITERAL_DOLLAR, "`": shell_parse.LITERAL_TICK})
    for i in range(2, len(words)):
        before, word = plain[i - 1], words[i]
        head, _, tail = word.partition("=")
        if before in GH_API_FILTERS and (value := quoted_use(word, values)) is not None:
            words[i] = value.translate(mark)
        elif head in ("--jq", "--template") and (value := quoted_use(tail, values)) is not None:
            words[i] = f"{head}={value.translate(mark)}"
        elif before in GH_API_FIELDS and head == "query" and (value := quoted_use(tail, values)) is not None:
            words[i] = f"query={value.translate(mark)}"
    return replace(cmd, words=tuple(words))


def gh_problem(args: list[str]) -> Problem:
    words = gh_words(args, 1)
    if words == ["api"]:
        return "gh-write" if gh_api_writes(args[args.index("api") + 1 :]) else ""
    verbs = gh_words(args, 3)
    return (
        "gh-write"
        if any(a in GH_WRITING for a in verbs)
        or (verbs[:1] == ["workflow"] and verbs[1:2] and verbs[1] in GH_WORKFLOW_WRITING)
        else ""
    )


GH_TALK = re.compile(r"(^|/)(comments|reviews)(/|\?|$)")
GH_TALK_HINT = (
    "To read a PR's comments and reviews: gh pr view N --json comments,reviews (or gh pr view N --comments); its"
    " inline review comments: gh api repos/<owner>/<repo>/pulls/N/comments with no -f, -F or -X (with a field gh"
    " sends a POST), paging in the URL: '...?per_page=100'."
)


def gh_write_hint(args: list[str]) -> str:
    words = gh_words(args, 2)
    if words[:1] == ["api"]:
        endpoint = gh_api_endpoint(args[args.index("api") + 1 :])
        return GH_TALK_HINT if GH_TALK.search(endpoint.split("?", 1)[0]) else ""
    # why: only the subcommand word counts; a --title or --body value is not a subcommand
    return GH_TALK_HINT if words[1:] and words[1] in ("comment", "review") else ""


def gh_api_endpoint(args: list[str]) -> str:
    at = gh_api_endpoint_at(args)
    return args[at] if at >= 0 else ""


def gh_api_endpoint_at(args: list[str]) -> int:
    i = 0
    while i < len(args):
        word = args[i]
        if word in GH_API_VALUES or word in GH_API_FIELDS or word in GH_API_SENDS:
            i += 2
            continue
        if not word.startswith("-"):
            return i
        i += 1
    return -1


SPLIT_OR_UNSEEN = ("$", "`", shell_parse.ANSI_C)
ANY_EXPANSION = (*SPLIT_OR_UNSEEN, shell_parse.QUOTED_DOLLAR)


def gh_api_query_only(marked: list[str]) -> bool:
    # why: a double-quoted value in the query string starts no option, and gh reads no method or field from it
    plain = [w.translate(shell_parse.UNMARK) for w in marked]
    at = gh_word_at(plain) + 1
    found = gh_api_endpoint_at(plain[at:]) if at and plain[at - 1] == "api" else -1
    endpoint = marked[at + found] if found >= 0 else ""
    path, mark, query = endpoint.partition("?")
    if not mark or any(c in path for c in ANY_EXPANSION):
        return False
    others = marked[: at + found] + marked[at + found + 1 :]
    # why: a backtick blocks on purpose; shell_parse keeps no quoted mark for one inside double quotes
    return not any(c in query for c in SPLIT_OR_UNSEEN) and not any(c in w for w in others for c in ANY_EXPANSION)


def gh_word_at(args: list[str]) -> int:
    i = 0
    while i < len(args):
        if args[i] in GH_VALUE_OPTIONS:
            i += 2
            continue
        if not args[i].startswith("-"):
            return i
        i += 1
    return -1


GH_API_EXPANSION = (
    "An expansion stands in a gh api argument; the guard never resolves $(...), a glob or a read. A loop over plain"
    ' words passes: for f in a.py b.py; do gh api "r/o/contents/$f?ref=<sha>"; done. Without gh api:'
    " a PR's files: git fetch -q origin pull/N/head, then git show FETCH_HEAD:<path> (a loop over paths passes);"
    " CI logs: gh run view <run-id> --log-failed, or gh run view --job <id> --log (a loop over ids passes)."
)


def gh_expansion(args: list[str], plain_args: list[str]) -> tuple[str, str] | None:
    if gh_words(plain_args, 1) == ["api"]:
        unseen = any(map(expands, args)) and not gh_api_query_only(args)
        return ("expansion-subcommand", GH_API_EXPANSION) if unseen else None
    return ("expansion-subcommand", "") if any(expands(w) for w in gh_words(args)) else None


def git_problem(args: list[str]) -> Problem:
    if git_config_runs(args) or git_runs(args):
        return "git-runs-program"
    at = git_subcommand_at(args)
    sub, rest = git_subcommand(args), args[at + 1 :]
    if sub == "fetch" and not plain_fetch(rest):
        return "git-fetch-form"
    if stash_reads(args) or (sub == "apply" and apply_reads(rest)):
        return ""
    return "git-write" if sub in BLOCKED_GIT or set(rest) & GIT_WRITING.get(sub, set()) else ""


def apply_reads(rest: list[str]) -> bool:
    options = [w for w in (rest[: rest.index("--")] if "--" in rest else rest) if w.startswith("-")]
    # why: a value option without `=` (--directory, -p, -C) takes the next word, so `-p --check` is no check
    plain = all(w in APPLY_READS or w in APPLY_FLAGS or APPLY_ATTACHED.fullmatch(w) for w in options)
    # why: git takes a unique prefix of a long option, so --app=x is --apply
    names = [w[2:].split("=", 1)[0] for w in options if w.startswith("--")]
    writes = any(any(full.startswith(name) for full in APPLY_WRITES) for name in names)
    return plain and bool(APPLY_READS & set(options)) and not writes


def git_write_hint(args: list[str]) -> str:
    sub, rest = git_subcommand(args), args[git_subcommand_at(args) + 1 :]
    if sub in ("checkout", "switch") and new_branch(rest):
        group = "branch"
    elif sub == "checkout" and names_branch(rest):
        return GIT_WRITE_HINTS["switch"] + CHECKOUT_PATH
    elif sub == "rm" and "--cached" in rest:
        group = "untrack"
    elif sub == "apply":
        group = "put-back" if REVERSE & set(rest) else "apply"
    elif sub == "reset":
        group = "put-back" if "--hard" in rest else "unstage"
    elif sub == "restore" and unstages(rest):
        group = "unstage"
    else:
        group = GIT_WRITE_GROUP.get(sub, "other")
    ref = source_ref(sub, rest) if group == "put-back" else ""
    if ref and ref != "HEAD":
        return GIT_WRITE_HINTS["put-back-ref"].replace("<ref>", ref)
    return GIT_WRITE_HINTS[group]


def new_branch(rest: list[str]) -> bool:
    words = rest[: rest.index("--")] if "--" in rest else rest
    return any(
        w in NEW_BRANCH
        or w.startswith(("--orphan=", "--create=", "--force-create="))
        or (short_options(w) and bool(set(w[1:]) & set("bBcC")))
        for w in words
    )


def names_branch(rest: list[str]) -> bool:
    # why: hint only; without `--` git decides ref or path by what exists, so a dot in the last part reads as a file
    operands = [w for w in rest if not w.startswith("-")]
    return "--" not in rest and bool(operands) and all("." not in w.rsplit("/", 1)[-1] for w in operands)


def unstages(rest: list[str]) -> bool:
    clusters = [w[1:] for w in rest if w.startswith("-") and not w.startswith("--")]
    staged = "--staged" in rest or any("S" in c for c in clusters)
    return staged and "--worktree" not in rest and not any("W" in c for c in clusters)


def source_ref(sub: str, rest: list[str]) -> str:
    if sub == "reset":
        revs = [w for w in (rest[: rest.index("--")] if "--" in rest else rest) if not w.startswith("-")]
        return revs[0] if revs else ""
    if sub == "checkout" and "--" in rest:
        revs = [w for w in rest[: rest.index("--")] if not w.startswith("-")]
        return revs[0] if len(revs) == 1 else ""
    if sub == "restore":
        for i, word in enumerate(rest):
            if word in ("-s", "--source") and i + 1 < len(rest):
                return rest[i + 1]
            if word.startswith("--source="):
                return word.split("=", 1)[1]
            if word.startswith("-s") and len(word) > 2 and not word.startswith("--"):
                return word[2:]
    return ""
