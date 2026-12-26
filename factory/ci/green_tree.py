#!/usr/bin/env hart-python
"""The passed-tree record: ADR-042, amendment of 2026-12-22 (lane L3 of wiki/projects/ci-trim.md)."""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import NamedTuple

SCHEMA = 1
PREFIX = f"green-tree-v{SCHEMA}-"
FILE = "green-tree.json"
WORKFLOW = ".github/workflows/check.yml"
KINDS = ("full", "gated", "narrowed", "docs", "light")
LOOKED_AT = 5
CHAIN = 20
SHARD_JOB = re.compile(r"check shard ([1-9][0-9]*)/([1-9][0-9]*)(?:: \S.*)?")
CHECK_PATHS = (
    "factory/ci/",
    ".github/",
    "factory/check.sh",
    "factory/pipeline/manifest.py",
    "factory/audit/test_classes.py",
    "tools/hartlib/",
)


class Facts(NamedTuple):
    path_kind: str
    gate_skip: str
    tree: str
    base_tree: str
    head_sha: str
    run_id: str
    event: str
    run_attempt: str
    pr_number: str
    ran: tuple[str, ...] = ()


class Push(NamedTuple):
    repo: str
    tree: str
    parent_tree: str
    pr_run: int | None = None
    pr_head: str = ""
    pr_number: int = 0
    needed: frozenset[str] = frozenset()
    parent_sha: str = ""


def trusted_writer(run: dict, push: Push) -> str | None:
    # why: a pull_request run runs its branch's own check.yml, so only the merged PR's run or main's push run is trusted
    if run.get("event") == "push" and run.get("head_branch") == "main":
        return None
    if push.pr_run is not None and run.get("id") == push.pr_run and run.get("event") == "pull_request":
        if push.pr_head and run.get("head_sha") == push.pr_head:
            return None
        return f"run {run.get('id')} ran head {run.get('head_sha')}, not the merged pull request's head {push.pr_head}"
    return f"run {run.get('id')} ({run.get('event')} on {run.get('head_branch')}) is neither the merged pull request's run {push.pr_run} nor a push to main"


class LookupFailed(Exception):
    pass


def artifact_name(tree: str) -> str:
    return PREFIX + tree


def is_tree(value: object) -> bool:
    return isinstance(value, str) and len(value) == 40 and all(c in "0123456789abcdef" for c in value)


def record_kind(path_kind: str, gate_skip: str) -> str:
    if path_kind == "full":
        return "gated" if gate_skip.split() else "full"
    if path_kind in ("docs", "light", "narrowed"):
        return path_kind
    raise ValueError(f"no record for the {path_kind!r} path")


def make_record(f: Facts) -> dict:
    if not (is_tree(f.tree) and is_tree(f.base_tree)):
        raise ValueError(f"not a tree hash: {f.tree!r} or {f.base_tree!r}")
    if (f.path_kind == "narrowed") != bool(f.ran):
        raise ValueError(f"a {f.path_kind} record with {len(f.ran)} checks that ran: only a narrowed one lists them")
    rec = {
        "schema": SCHEMA,
        "tree": f.tree,
        "base_tree": f.base_tree,
        "kind": record_kind(f.path_kind, f.gate_skip),
        "skipped": sorted(f.gate_skip.split()),
        "head_sha": f.head_sha,
        "run_id": int(f.run_id),
        "event": f.event,
        "run_attempt": int(f.run_attempt),
        "pr_number": int(f.pr_number),
    }
    return {**rec, "ran": sorted(f.ran)} if f.ran else rec


def passed_names(results: Path) -> tuple[str, ...]:
    lines = [line.rpartition("\t") for line in results.read_text(encoding="utf-8").splitlines()]
    if bad := [name for name, _, status in lines if not name or status != "passed"]:
        raise ValueError(f"{results}: no pass for {bad}")
    return tuple(name for name, _, _ in lines)


def needed_names(selection: Path | None) -> frozenset[str]:
    if selection is None:
        return frozenset()
    try:
        lines = selection.read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError) as e:
        print(f"no selection for this push: {e}", file=sys.stderr)
        return frozenset()
    said = {key: value for key, _, value in (line.partition("=") for line in lines)}
    if len(said) != len(lines) or said.get("shards") != "1" or not said.get("only") or not said.get("names"):
        return frozenset()
    return frozenset(said["names"].split("\t"))


def edits_the_checks() -> bool:
    paths = git("diff", "-z", "--no-renames", "--name-only", "HEAD^1", "HEAD").split("\0")
    return any(path.startswith(CHECK_PATHS) for path in paths)


def judge_run(run: dict, artifact: dict, push: Push) -> str | None:
    if artifact.get("expired"):
        return "the artifact expired"
    if artifact.get("name") != artifact_name(push.tree):
        return f"the artifact is named {artifact.get('name')!r}"
    head = (run.get("head_repository") or {}).get("full_name")
    if run.get("path") != WORKFLOW or head != push.repo or (run.get("repository") or {}).get("full_name") != push.repo:
        return f"run {run.get('id')} is not {WORKFLOW} of {push.repo} (head {head})"
    if run.get("status") != "completed" or run.get("conclusion") != "success":
        return f"run {run.get('id')} is {run.get('status')}/{run.get('conclusion')}, not a completed success"
    return trusted_writer(run, push)


def judge(record: object, run: dict, artifact: dict, push: Push) -> str | None:
    if (why := judge_run(run, artifact, push)) is not None:
        return why
    if not isinstance(record, dict) or record.get("schema") != SCHEMA:
        return f"the record is not a schema {SCHEMA} record"
    if record.get("tree") != push.tree or record.get("run_id") != run.get("id"):
        return f"the record names tree {record.get('tree')} of run {record.get('run_id')}"
    if record.get("run_attempt") != run.get("run_attempt"):
        return f"the record is of attempt {record.get('run_attempt')}, the run is on attempt {run.get('run_attempt')}"
    pr_number = push.pr_number if run.get("event") == "pull_request" else 0
    if record.get("pr_number") != pr_number:
        return f"the record names pull request {record.get('pr_number')}, not {pr_number}"
    kind = record.get("kind")
    if kind not in KINDS:
        return f"the record's kind is {kind!r}"
    # why: path choice, selection and ratchets all judge the diff from base_tree, so the push's parent must match
    if record.get("base_tree") != push.parent_tree:
        return f"the record's base {record.get('base_tree')} is not this push's parent tree {push.parent_tree}"
    # why: a gated record does not say what ran; a narrowed one does, and main holds it to its own selection
    if kind == "gated":
        return f"a gated record (skipped {' '.join(record.get('skipped') or [])}); gated records never count"
    return judge_narrowed(record, run, push) if kind == "narrowed" else None


def judge_narrowed(record: dict, run: dict, push: Push) -> str | None:
    if run.get("event") != "pull_request":
        return f"a narrowed record from a {run.get('event')} run"
    ran = record.get("ran")
    if not isinstance(ran, list) or not ran or not all(isinstance(name, str) and name for name in ran):
        return "a narrowed record with no list of the checks that ran"
    if not push.needed:
        return "a narrowed record, and this push changes the checks, or its own selection failed or needs every check"
    if missing := sorted(push.needed.difference(ran)):
        return f"a narrowed record without {len(missing)} check(s) this push needs: {', '.join(missing)}"
    return None


def git(*args: str) -> str:
    try:
        return subprocess.run(["git", *args], check=True, capture_output=True, text=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError) as e:
        raise LookupFailed(f"git {' '.join(args)}: {e}") from e


def gh_json(path: str) -> dict:
    try:
        out = subprocess.run(["gh", "api", path], check=True, capture_output=True, text=True, timeout=60).stdout
        return json.loads(out)
    except (OSError, subprocess.SubprocessError, ValueError) as e:
        raise LookupFailed(f"gh api {path}: {e}") from e


def download(repo: str, run_id: int, name: str) -> object:
    with tempfile.TemporaryDirectory() as d:
        cmd = ["gh", "run", "download", str(run_id), "-R", repo, "-n", name, "-D", d]
        try:
            subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=120)
            return json.loads((Path(d) / FILE).read_text(encoding="utf-8"))
        except (OSError, subprocess.SubprocessError, ValueError) as e:
            raise LookupFailed(f"run {run_id}'s {name}: {e}") from e


def listed(path: str, key: str) -> list[dict]:
    data = gh_json(path)
    rows, total = data.get(key), data.get("total_count")
    if not isinstance(rows, list) or not isinstance(total, int) or total > len(rows):
        raise LookupFailed(f"gh api {path}: not the whole list of {key} (total_count {total})")
    return rows


def main_run(repo: str, sha: str) -> dict:
    query = f"head_sha={sha}&event=push&branch=main&per_page=100"
    runs = listed(f"repos/{repo}/actions/workflows/check.yml/runs?{query}", "workflow_runs")
    asked = (sha, "push", "main", WORKFLOW)
    mine = [r for r in runs if (r.get("head_sha"), r.get("event"), r.get("head_branch"), r.get("path")) == asked]
    return max(mine, key=lambda r: r["run_number"], default={})


def ran_every_shard(repo: str, run_id: int, sha: str) -> bool:
    jobs = listed(f"repos/{repo}/actions/runs/{run_id}/jobs?filter=latest&per_page=100", "jobs")
    shards = [(m, job) for job in jobs if (m := SHARD_JOB.fullmatch(str(job.get("name"))))]
    passed = (run_id, sha, "completed", "success")
    for _, job in shards:
        if (job.get("run_id"), job.get("head_sha"), job.get("status"), job.get("conclusion")) != passed:
            raise LookupFailed(f"run {run_id}'s job {job.get('name')!r} is no pass of {sha}")
    at = sorted((int(m[1]), int(m[2])) for m, _ in shards)
    if at != [(i, len(at)) for i in range(1, len(at) + 1)]:
        raise LookupFailed(f"run {run_id} holds the shards {at}")
    return bool(at)


def first_parent(repo: str, sha: str) -> str:
    commit = gh_json(f"repos/{repo}/commits/{sha}")
    parents = [parent["sha"] for parent in commit.get("parents") or []]
    if commit.get("sha") != sha or not parents or not is_tree(parents[0]):
        raise LookupFailed(f"no first parent of {sha}")
    return parents[0]


def judge_chain(push: Push) -> str | None:
    # why: a narrowed run shows only what its diff can break, and so may the runs before it, back to a full one
    sha = push.parent_sha
    for behind in range(CHAIN):
        if behind:
            sha = first_parent(push.repo, sha)
        run = main_run(push.repo, sha)
        if (run.get("status"), run.get("conclusion")) != ("completed", "success"):
            state = f"{run.get('status')}/{run.get('conclusion')}" if run else "missing"
            return f"a narrowed record, and main's own run for {sha} is {state}"
        if ran_every_shard(push.repo, run["id"], sha):
            return None
    return f"a narrowed record, and no full run on main in the {CHAIN} commits before this push"


def lookup(push: Push) -> tuple[dict | None, list[str]]:
    name = artifact_name(push.tree)
    found = gh_json(f"repos/{push.repo}/actions/artifacts?name={name}&per_page=100").get("artifacts") or []
    found = sorted(found, key=lambda a: a.get("id") or 0, reverse=True)[:LOOKED_AT]
    why: list[str] = []
    for artifact in found:
        try:
            run_id = int((artifact.get("workflow_run") or {}).get("id"))
            run = gh_json(f"repos/{push.repo}/actions/runs/{run_id}")
            reason = judge_run(run, artifact, push)
            record = download(push.repo, run_id, name) if reason is None else None
            reason = reason or judge(record, run, artifact, push)
            if reason is None and isinstance(record, dict) and record["kind"] == "narrowed":
                reason = judge_chain(push)
        except (LookupFailed, AttributeError, KeyError, TypeError, ValueError) as e:
            why.append(f"artifact {artifact.get('id')}: {e}")
            continue
        if reason is None and isinstance(record, dict):
            return record, why
        why.append(f"artifact {artifact.get('id')}: {reason}")
    if not found:
        why.append(f"no {name} artifact")
    return None, why


def cmd_record(a: argparse.Namespace) -> int:
    rec = make_record(
        Facts(
            path_kind=a.kind,
            gate_skip=a.skip,
            tree=a.tree or git("rev-parse", "HEAD^{tree}"),
            base_tree=a.base_tree or git("rev-parse", "HEAD^1^{tree}"),
            head_sha=a.head_sha or git("rev-parse", "HEAD"),
            run_id=a.run_id,
            event=a.event,
            run_attempt=a.run_attempt,
            pr_number=a.pr_number,
            ran=passed_names(a.ran) if a.ran else (),
        )
    )
    a.out.write_text(json.dumps(rec, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"recorded tree {rec['tree']} ({rec['kind']}, base {rec['base_tree']}) as {artifact_name(rec['tree'])}")
    if a.github_output:
        with a.github_output.open("a", encoding="utf-8") as f:
            f.write(f"name={artifact_name(rec['tree'])}\n")
    return 0


def cmd_lookup(a: argparse.Namespace) -> int:
    try:
        tree = a.tree or git("rev-parse", "HEAD^{tree}")
        parent = a.parent_tree or git("rev-parse", "HEAD^1^{tree}")
        parent_sha = a.parent_sha or git("rev-parse", "HEAD^1")
        pr_run = int(a.pr_run) if a.pr_run else None
        merged = Push(a.repo, tree, parent, pr_run, a.pr_head, int(a.pr_number or 0))
        needed = frozenset() if a.needed and edits_the_checks() else needed_names(a.needed)
        rec, why = lookup(merged._replace(needed=needed, parent_sha=parent_sha))
    except LookupFailed as e:
        print(f"::warning::the passed-tree lookup failed, the push takes its path: {e}", file=sys.stderr)
        return 0
    for line in why:
        print(f"record not used: {line}", file=sys.stderr)
    if rec is None:
        return 0
    if a.github_output:
        with a.github_output.open("a", encoding="utf-8") as f:
            f.write(f"green_run={rec['run_id']}\n")
    print(f"passed: run {rec['run_id']} ({rec['event']}, {rec['kind']} path) passed tree {tree} on this base")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="record a passing run's tree, or look a push's tree up")
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("record", help="write this run's record")
    r.add_argument("--kind", required=True, help="plan's path kind: full, docs or light, or narrowed")
    r.add_argument("--skip", default="", help="the job kinds a run left out: a gated record, which never counts")
    r.add_argument("--ran", type=Path, help="a narrowed run's merged results (shards.py): the checks that ran")
    r.add_argument("--run-id", required=True)
    r.add_argument("--event", required=True)
    r.add_argument("--run-attempt", required=True)
    r.add_argument("--pr-number", default="0", help="the pull request run's number; 0 for a push")
    r.add_argument("--out", type=Path, required=True)
    r.add_argument("--tree", default="")
    r.add_argument("--base-tree", default="")
    r.add_argument("--head-sha", default="")
    r.add_argument("--github-output", type=Path)
    k = sub.add_parser("lookup", help="print `passed: ...` when a passing run recorded this tree on this base")
    k.add_argument("--repo", required=True)
    k.add_argument("--tree", default="")
    k.add_argument("--parent-tree", default="")
    k.add_argument("--parent-sha", default="")
    k.add_argument("--needed", type=Path, help="select_checks.py's --github-output file for this push's own diff")
    k.add_argument("--pr-run", default="", help="the merged pull request's passing run (plan's merged step)")
    k.add_argument("--pr-head", default="", help="the merged pull request's head SHA")
    k.add_argument("--pr-number", default="", help="the merged pull request's number")
    k.add_argument("--github-output", type=Path)
    a = ap.parse_args(argv)
    return cmd_record(a) if a.cmd == "record" else cmd_lookup(a)


if __name__ == "__main__":
    sys.exit(main())
