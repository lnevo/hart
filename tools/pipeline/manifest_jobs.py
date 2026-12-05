"""manifest_jobs.py

What tools/ci/changed_kind.py reads of checks.toml per job, without the checks against git and the map: each job's
declared reads (declarations) and whether a declared path covers a file (covers). The panels step stands for one job
per step of panels.toml, panels-<step> (ADR-037 stage 6; manifest_panels.panel_check_lines).
tools/pipeline/manifest.py is the entry point and re-exports every name here.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from manifest_base import MANIFEST, ManifestError, _entries, glob_regex, is_glob, path_problem, read
from manifest_checks import _script, _split_env
from manifest_panels import PANEL_JOB_PREFIX, PANELS, PanelStep, panel_steps, runs_panels


def panel_jobs(runner: dict, path: Path, taken) -> dict[str, tuple[dict, PanelStep]]:
    """check.sh's panels jobs, panels-<step> -> (the step's panels.toml entry, its PanelStep), in file order, for the
    checks.toml step `runner` that runs build_panels.sh. panels.toml is read as build_panels.sh reads it (every field
    and the order; ManifestError otherwise). A job name that is also a step of checks.toml (`taken`) is an error."""
    data, shown = read(path)
    raw = {e.get("name"): e for e in _entries(data, shown)}
    out = {}
    for step in panel_steps(path):
        job = PANEL_JOB_PREFIX + step.name
        if job in taken:
            raise ManifestError(f"{shown}: step {step.name!r}: its check.sh job {job!r} is also a step of checks.toml")
        out[job] = (raw[step.name], step)
    return out


def _jobs(data: dict, shown: str) -> dict[str, dict]:
    """check.sh's job name -> the manifest entry it runs, in file order: every step is a job of its own, under its
    name. An entry with no name, a name that is not text, or two steps of one name is a ManifestError."""
    jobs: dict[str, dict] = {}
    for i, entry in enumerate(_entries(data, shown), 1):
        name = entry.get("name")
        if not isinstance(name, str) or not name:
            raise ManifestError(f"{shown}: step {i}: no name, or a name that is not text "
                                f"(manifest.py check names every problem)")
        if name in jobs:
            raise ManifestError(f"{shown}: step {i}: two steps named {name!r} (manifest.py check names every problem)")
        jobs[name] = entry
    return jobs


@dataclass(frozen=True)
class Declared:
    """One step's script and every path or glob it declares it reads: inputs, quiet_inputs, outputs (a --check reads
    what it would write) and the programs' paths."""
    name: str
    script: str
    patterns: tuple[str, ...]


def declarations(path: Path = MANIFEST, panels: Path | None = None) -> dict[str, tuple[Declared, ...]]:
    """check.sh's job name -> its step's declarations (Declared), as a tuple of one: every step is a job of its own
    (ADR-037 stage 4b). Read without the checks against git and the map (check.sh ran `jobs` before any job started),
    but each field read here must have its type: otherwise a ManifestError, never a declaration that quietly covers
    less. An entry with no name, a name that is not text, or two steps of one name is a ManifestError too. The panels
    step's jobs (panel_jobs) declare their panels.toml step's inputs, outputs and programs."""
    data, shown = read(path)
    out: dict[str, tuple[Declared, ...]] = {}
    jobs = _jobs(data, shown)
    for job, entry in jobs.items():
        who = f"{shown}: step {job!r}"
        cmd = entry.get("cmd")
        if not isinstance(cmd, list) or not cmd or not all(isinstance(w, str) and w for w in cmd):
            raise ManifestError(f"{who}: cmd: not a list of words (manifest.py check names every problem)")
        if runs_panels(cmd):
            for name, (_raw, step) in panel_jobs(entry, panels or path.with_name(PANELS.name), jobs).items():
                pats = (*(e.path for e in (*step.inputs, *step.outputs)), *(g for _, gs in step.programs for g in gs))
                out[name] = (Declared(name, step.script, tuple(dict.fromkeys(pats))),)
            continue
        _env, words = _split_env(cmd)
        if len(words) < 2:
            raise ManifestError(f"{who}: cmd: runs nothing (manifest.py check names every problem)")
        patterns: list[str] = []
        for key in ("inputs", "outputs", "quiet_inputs"):
            items = entry.get(key, [])
            if not isinstance(items, list):
                raise ManifestError(f"{who}: {key}: not a list (manifest.py check names every problem)")
            for item in items:
                p = item.get("path") if isinstance(item, dict) else item
                if path_problem(p):
                    raise ManifestError(f"{who}: {key}: {path_problem(p)} (manifest.py check names every problem)")
                patterns.append(p)
        programs = entry.get("programs", {})
        if not isinstance(programs, dict) or not all(isinstance(g, list) for g in programs.values()):
            raise ManifestError(f"{who}: programs: not a table of path lists (manifest.py check names every problem)")
        for globs in programs.values():
            for p in globs:
                if path_problem(p):
                    raise ManifestError(f"{who}: programs: {path_problem(p)} (manifest.py check names every problem)")
                patterns.append(p)
        out[job] = (Declared(job, _script(tuple(cmd)), tuple(dict.fromkeys(patterns))),)
    return out


def covers(pattern: str, path: str) -> bool:
    """Whether a declared path or glob covers a repo file: the file itself, a folder above it, or a glob match."""
    if is_glob(pattern):
        return bool(glob_regex(pattern).fullmatch(path))
    return path == pattern or path.startswith(pattern + "/")

