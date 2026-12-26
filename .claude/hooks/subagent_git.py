from __future__ import annotations

import re
from typing import Literal

# why: owner Q1, 2026-12-20: merges, approvals, repo and release changes publish; other gh writes pass
GH_PUBLISH = {("pr", "merge")} | {("repo", v) for v in ("create", "edit", "delete", "archive", "rename", "transfer")}
GH_PUBLISH |= {("release", v) for v in ("create", "edit", "delete", "delete-asset", "upload")}
GH_PUBLISH |= {(kind, v) for kind in ("secret", "variable") for v in ("set", "delete", "remove")}
GH_PUBLISH |= {("repo", "unarchive")} | {("repo", k, v) for k in ("deploy-key", "autolink") for v in ("add", "delete")}
GH_PUBLISH |= {("repo", "autolink", "create")}
GH_APPROVE = {"--approve", "-a"}
GH_VALUE_OPTIONS = {"-R", "--repo"}
GH_API_FILTERS = {"-q", "--jq", "-t", "--template"}
GH_API_FIELDS = {"-f", "-F", "--field", "--raw-field"}
GH_API_SENDS = {"-X", "--method", "--input"}
GH_API_VALUES = {"-H", "--header", "-p", "--preview", "--hostname", "--cache"} | GH_API_FILTERS
GRAPHQL_WRITE = re.compile(r"(?<![\w$])(mutation|subscription)(?!\w)", re.I)
Problem = Literal["", "gh-write"]


def asks_help(args: list[str]) -> bool:
    # why: --help prints a script's usage and runs nothing; after `--` or in a comment it is no option
    end = next((i for i, a in enumerate(args) if a == "--" or a.startswith("#")), len(args))
    return bool({"-h", "--help"} & set(args[:end]))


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


def gh_problem(args: list[str]) -> Problem:
    words = gh_words(args, 1)
    if words == ["api"]:
        return "gh-write" if gh_api_writes(args[args.index("api") + 1 :]) else ""
    verbs = tuple(gh_words(args, 3))
    # why: a short-flag cluster with a (-ab) approves too
    approve = any(a in GH_APPROVE or re.fullmatch(r"-[A-Za-z]*a[A-Za-z]*", a) for a in args)
    forced = verbs[:2] == ("repo", "sync") and "--force" in args
    public = verbs[:2] == ("gist", "create") and any(a in ("--public", "-p") for a in args)
    publish = verbs[:2] in GH_PUBLISH or verbs in GH_PUBLISH or forced or public
    return "gh-write" if publish or (verbs[:2] == ("pr", "review") and approve) else ""
