"""What one run's checks job (three shards before 2026-12-30) held: its wall time, its check.sh jobs, test files and tests, from the job logs."""

from __future__ import annotations

import ast
import json
import re
import subprocess
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

from build_times_util import SHARD, job_name, parse

SHARDS = 3
ONE_JOB = "checks"
FORMAT = 2  # a kept block of another shape is read again
TRIES = 3  # why: GitHub drops old logs; a run whose logs cannot be read gives way to the next, not to every run
ROOT = Path(__file__).resolve().parents[2]
STAMP = re.compile(r"^\d{4}-\d\d-\d\dT[\d:.]+Z ?")
GROUP = re.compile(r"##\[group\](.+) \((\d+)s, passed\)$")  # check.sh's fold title of a passed job
STOP = re.compile(r"^::stop-commands::(.+)$")  # why: a job's own output sits between this and ::<token>::
BATCH = re.compile(r"^unit batch: (test_\w+)$")  # a run before 2026-12-30: each file of a bundle
RAN = re.compile(r"^Ran (\d+) tests? in ([\d.]+)s$")  # unittest's own line
END = re.compile(r"^(?:OK|FAILED) \(.*\bskipped=(\d+)")  # unittest's verdict line, with its count of skips
ONE = re.compile(r"^(\d+\.\d+)s +(\w+) \((test\w*(?:\.\w+)+)\)$")  # a line of unittest's --durations list
NAMED = re.compile(r"^\w+ \((test\w*(?:\.\w+)+)\)")  # a test as unittest -v names it
SKIP = re.compile(r"(?:^| \.\.\. )skipped (['\"])(.*)\1$")  # its skip reason, on that line or a later one
SINGLE = re.compile(r"^unit-[\w-]+ (test_\w+(?:\.\w+)?)$")  # a job of one test file, or of one class of it


def parse_log(text: str) -> tuple[list[list], list[list]]:
    # why: jobs [name, seconds]; files [job, test file, tests, seconds, [[Class.method, seconds or None, skip reason?]],
    # skips the log counted but did not name]. A run without -v names only the tests its durations list holds
    jobs: list[list] = []
    files: list[list] = []
    job = name = token = last = None
    seen: dict[str, list] = {}  # the tests named since the last "Ran" line: id -> [seconds, skip reason]
    block: list[list] = []  # the files of the last "Ran" line, for the skip count under it
    for raw in text.splitlines():
        line = STAMP.sub("", raw.lstrip("\ufeff"))
        if token is None and (stop := STOP.match(line)):
            token = f"::{stop.group(1)}::"
        elif line == token:
            token = None
        elif token is None and (group := GROUP.search(line)):
            job, name, last, seen, block = group.group(1), None, None, {}, []
            jobs.append([job, int(group.group(2))])
        elif token is None and line.startswith("##[endgroup]"):
            job = None
        elif not job:
            continue
        elif batch := BATCH.match(line):
            name = batch.group(1)
        elif one := ONE.match(line):
            seen.setdefault(one.group(3), [None, None])[0] = float(one.group(1))
        elif ran := RAN.match(line):
            single = SINGLE.match(job)
            file = name or (single.group(1) if single else None)
            count, took = int(ran.group(1)), float(ran.group(2))
            block = _files(job, file, count, took, seen)
            files += block
            name, last, seen = None, None, {}
        elif end := END.match(line):
            # why: with the reasons read there is nothing to add; without them the count is all the log says
            if len(block) == 1 and not any(len(t) > 2 for t in block[0][4]):
                block[0][5] = int(end.group(1))
        else:
            if named := NAMED.match(line):
                last = named.group(1)
                seen.setdefault(last, [None, None])
            if last and (skip := SKIP.search(line)):
                seen[last][1] = skip.group(2)
    return (
        sorted(jobs, key=lambda j: (-j[1], j[0])),
        sorted(files, key=lambda f: (-f[3], f[1])),
    )


def _files(job: str, file: str | None, count: int, took: float, seen: dict[str, list]) -> list[list]:
    # why: one test file's run, or a whole folder's split by the module each test's id names; ids name module.Class.method
    grouped: dict[str, list] = {}
    for ident, (secs, reason) in seen.items():
        parts = ident.split(".")
        module = file.split(".")[0] if file else ".".join(parts[:-2])
        row = [".".join(parts[-2:]), secs] + ([reason] if reason is not None else [])
        grouped.setdefault(module, []).append(row)
    for tests in grouped.values():
        tests.sort(key=lambda t: (-(t[1] or 0), t[0]))
    if file:
        return [[job, file, count, took, grouped.get(file.split(".")[0], []), 0]]
    return [
        [job, module, len(tests), round(sum(t[1] or 0 for t in tests), 3), tests, 0]
        for module, tests in grouped.items()
    ]


def first_line(path: Path) -> str:
    # why: a script's or test file's own first sentence: its docstring, else its leading comment
    try:
        text = path.read_text(encoding="utf-8")
        doc = (ast.get_docstring(ast.parse(text)) or "") if path.suffix == ".py" else ""
    except (OSError, SyntaxError, UnicodeDecodeError):
        return ""
    paras = [" ".join(p.split()) for p in doc.strip().split("\n\n") if p.strip()]
    # why: a docstring that opens with the file's name and its arguments says what it does in the next paragraph
    if paras and paras[0].startswith(path.name + " ") or paras == [path.name]:
        paras = paras[1:]
    if not paras:
        head = [x for x in text.splitlines()[:12] if not x.startswith("#!")]
        start = next((i for i, x in enumerate(head) if x.startswith("#")), None)
        lines = head[start:] if start is not None else []
        end = next((i for i, x in enumerate(lines) if not x.startswith("#")), len(lines))
        paras = [" ".join(x.lstrip("# ").removeprefix("why: ") for x in lines[:end]).strip()]
    para = re.sub(rf"^{re.escape(path.name)}:\s*", "", paras[0])
    sentence = re.split(r"(?<=\.) (?=[A-Z])", para)[0]
    return sentence if len(sentence) <= 220 else sentence[:217].rsplit(" ", 1)[0] + "..."


def _script_of(cmd: list[str], root: Path) -> Path | None:
    under = next((w.split("=", 1)[1] for w in cmd if w.startswith("PYTHONPATH=")), "")
    for i, word in enumerate(cmd):
        if word == "-m" and i + 1 < len(cmd):
            return root / under / (cmd[i + 1].replace(".", "/") + ".py")
        if word.endswith((".py", ".sh")):
            return root / word
    return None


def describe(jobs: set[str], modules: set[str], root: Path = ROOT) -> tuple[dict[str, str], dict[str, str]]:
    # why: what each job checks and each test file tests, from the checkout's own manifests, check.sh and docstrings
    found = {p.stem: p for p in sorted(root.glob("**/tests/test*.py")) if ".claude" not in p.relative_to(root).parts}
    about = {m: first_line(found[m.split(".")[-1]]) for m in modules if m.split(".")[-1] in found}
    steps: dict[str, Path] = {}
    for name, prefix in (("checks.toml", ""), ("panels.toml", "panels-")):
        try:
            table = tomllib.loads((root / "factory/pipeline" / name).read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            continue
        for step in table.get("step", []):
            if script := _script_of(step.get("cmd", []), root):
                steps[prefix + step["name"]] = script
    try:
        check_sh = (root / "factory/check.sh").read_text(encoding="utf-8")
    except OSError:
        check_sh = ""
    folders = {
        m.group(1) or m.group(2): m.group(3)
        for m in re.finditer(
            r'^\s*unit(?:_folder)? (?:"([^"]+)"|([\w-]+)) (?:.* -s )?([\w./-]+/tests)$', check_sh, re.M
        )
    }
    what: dict[str, str] = {}
    for job in jobs:
        kind, _, rest = job.partition(" ")
        if job in steps:
            what[job] = first_line(steps[job])
        elif job in folders:
            what[job] = f"Every test in {folders[job]}."
        elif rest == "tiny":
            what[job] = f"The short {kind.removeprefix('unit-')} test files, run together in one job."
        elif rest.startswith("layout-editor"):
            what[job] = "The Layout Editor build tests, which share one solve of the sheet."
        elif SINGLE.match(job):
            module, _, cls = rest.partition(".")
            what[job] = (about.get(module) or (first_line(found[module]) if module in found else "")) + (
                f" (class {cls} only)" if cls else ""
            )
    return {k: v for k, v in what.items() if v}, {k: v for k, v in about.items() if v}


def clean(node: Any) -> Any:
    # why: the published tree may not name local hosts or a home folder, and a skip reason or a test name might
    if isinstance(node, str):
        return re.sub(r"/(?:Users|home)/[^/\s]+", "~", node).replace("localhost", "local host").replace("../", "")
    if isinstance(node, list):
        return [clean(x) for x in node]
    if isinstance(node, dict):
        return {clean(k): clean(v) for k, v in node.items()}
    return node


def job_log(repo: str, job_id: int) -> str:
    # why: a newer gh refuses a log with colour codes without the flag, an older one does not know the flag
    args = ["gh", "api", f"repos/{repo}/actions/jobs/{job_id}/logs"]
    for extra in (["--allow-escape-sequences"], []):
        done = subprocess.run(args + extra, capture_output=True, check=False, timeout=60)
        if not done.returncode:
            return done.stdout.decode("utf-8", "replace")
        if b"unknown flag" not in done.stderr:
            break
    raise RuntimeError(done.stderr.decode("utf-8", "replace").strip() or "gh api failed")


def whole(names: list[str]) -> bool:
    return names == [ONE_JOB] or len(names) == SHARDS


def full_runs(read: list[tuple]) -> list[dict]:
    # why: newest first, only a run of main whose checks job, or all three shards, passed; a main push that reused a pass has none
    found = [
        run
        for run, jobs, *_ in read
        if run.get("conclusion", "success") == "success"
        and run.get("head_branch") == "main"
        and whole([j[0] for j in jobs if SHARD.match(j[0]) and j[3] == "success"])
    ]
    return sorted(found, key=lambda r: r["updated_at"], reverse=True)


def read_run(run: dict, repo: str, gh: Callable, log: Callable) -> dict[str, Any] | None:
    got = gh([f"repos/{repo}/actions/runs/{run['id']}/jobs?per_page=100"])
    shards, names = [], []
    for job in got.get("jobs", []):
        name = job_name(job)
        match = SHARD.match(name)
        if not match or job.get("conclusion") != "success":
            continue
        jobs, files = parse_log(log(repo, job["id"]))
        if not jobs:
            return None  # why: no fold titles read, so the run tells nothing about its jobs
        check = [
            round((parse(s["completed_at"]) - parse(s["started_at"])).total_seconds())
            for s in job.get("steps", [])
            if s["name"].endswith("check.sh") and s.get("started_at") and s.get("completed_at")
        ]
        names.append(name)
        shards.append(
            {
                "shard": int(match.group(1) or 1),
                "wall_s": round((parse(job["completed_at"]) - parse(job["started_at"])).total_seconds()),
                "check_s": check[0] if check else None,
                "jobs": jobs,
                "files": files,
            }
        )
    if not whole(names):
        return None
    what, about = describe({j[0] for s in shards for j in s["jobs"]}, {f[1] for s in shards for f in s["files"]})
    prs = run.get("pull_requests") or [{}]
    return clean(
        {
            "format": FORMAT,
            "run": run["id"],
            "t": run["updated_at"],
            "event": run.get("event"),
            "pr": prs[0].get("number"),
            "branch": run.get("head_branch"),
            "shards": sorted(shards, key=lambda s: s["shard"]),
            "what": what,
            "about": about,
        }
    )


def latest(read: list[tuple], out: Path, repo: str, gh: Callable, log: Callable = job_log) -> dict[str, Any] | None:
    # why: the newest full run's jobs; with none readable, the earlier feed's, which carry their own run's date
    try:
        previous = json.loads(out.read_text(encoding="utf-8")).get("test_shards")
    except (OSError, ValueError, AttributeError):
        previous = None
    if previous and previous.get("format") != FORMAT:
        previous = None
    for run in full_runs(read)[:TRIES]:
        if previous and previous.get("run") == run["id"]:
            return previous
        try:
            if found := read_run(run, repo, gh, log):
                return found
        except (RuntimeError, subprocess.TimeoutExpired, KeyError, ValueError) as err:
            print(f"warning: shard logs of run {run['id']} not read: {err}")
    return previous
