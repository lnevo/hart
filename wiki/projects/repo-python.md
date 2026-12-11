# Repo Python: one interpreter, not whatever Homebrew links (2026-12-11)

Status: done (2026-12-11)

Goal: Every make target, script and hook in the repo runs on the repo's own Python, at the version named in one file (`.python-version`), with the pinned packages. Whatever Homebrew links as `python3` makes no difference. If that Python is missing or out of date, the command stops with one line that says to run `make venv`. After that, the move to 3.15 is a one-line PR proved by CI.

## Why

- At 02:19 on 2026-12-11 an ollama install through Homebrew pulled in python@3.15, which took over `python3`. Every `make ready` broke: the packages are in `~/Library/Python/3.13`, and the Makefile calls a bare `python3` (64 times).
- CI pins 3.13 in six places (`check.yml` 4, `nightly.yml` 2). The Mac pins nothing.
- A `.venv` built with 3.13 on 2026-10-31 already exists in the main checkout, but nothing uses it. Worktrees under `.claude/worktrees/` have no `.venv` of their own. The main checkout is read-only by rule, so the new venv lives outside the repo.
- The owner wants the latest Python (3.15) once the venv work is done (2026-12-11).

## Lanes

| Lane | Work | Agent | Starts after | PR | State |
|---|---|---|---|---|---|
| RP-L1 | `.python-version` (3.13) as the one source; `make venv`; `$(PY)` in the Makefile; a guard at the start of `make ready`, `land` and `check`; `run_hook.sh` prefers the repo's Python; workflows read `.python-version`; a test; a line in `tools/AGENTS.md` ([detail](#rp-l1)) | process-engineer, high review | #2164 (PMR-L4), ML-L2, then the queued T0b, UC-L5, PMR-L5 and PMR-L6; go from the lead | | |
| RP-L2 | Trial on 3.15, a measurement only: a throwaway venv outside the repo, which packages fail to install, then the tests and `make check` in it, with failures sorted by cause. Commits nothing ([detail](#rp-l2)) | general-purpose, light slot | RP-L1's `make venv` merged; go from the lead | none | |
| RP-L3 | Move to 3.15: `.python-version` to 3.15, plus the pin bumps RP-L2 found, with CI as the proof ([detail](#rp-l3)) | process-engineer | RP-L2 clean, or its blockers fixed | | |
| RP-L4 | Scripts that start Python themselves: `subprocess` calls to `"python3"` become `sys.executable`; `.sh` scripts use `${PY:-python3.13}` ([detail](#rp-l4)) | tool-fixer | RP-L1 | | |
| RP-L5 | Shebangs: one launcher `factory/bin/hart-python`; repo-side scripts' `#!/usr/bin/env python3` become `#!/usr/bin/env hart-python`, host-side scripts keep `python3`; a check against new bare `python3` shebangs ([detail](#rp-l5)) | process-engineer, high review | RP-L1 merged | | |

## Lane detail

### RP-L1

- **One source:** a tracked `.python-version` holds `3.13`. `make venv`, the guard and `run_hook.sh` read it. Nothing else names the minor version.
- **`make venv`** builds `~/.cache/hart/venv-3.15`, named by `.python-version` (outside the repo: the main checkout is read-only, and every worktree shares the one venv; `HART_VENV` overrides) with `python<version> -m venv`, then installs `requirements.txt` plus the ruff and mypy pins that `check_ruff.py --pin` and `check_mypy.pinned_version` give. Running it again brings an old venv up to date. When `python<version>` cannot be found, it refuses in one line naming the version.
- **`PY`** comes near the top of the Makefile: `PY ?=` `~/.cache/hart/venv-<version>/bin/python` (version from `.python-version`, so a bump points at a new venv and the old one stays for going back), else `python<version>`. Every `python3` in a recipe becomes `$(PY)`, and so does `factory/check.sh` (`PY` passed in the environment). No recipe runs a bare `python3`. CI passes `PY=python3`, which setup-python provides.
- **Guard:** a small script (e.g. `factory/agent/python_guard.py`) runs first in `make ready`, `make land` and `make check`. It checks two things: `$(PY)` is the version in `.python-version`, and every pin in `requirements.txt` is installed at the pinned version (`importlib.metadata`, no network). On failure it prints exactly one line, then exits non-zero: `repo python is <path> <version>, want <version> / missing <pkg>==<pin>: run make venv`. It takes under a second.
- **Workflows:** all six `python-version: "3.13"` entries in `.github/workflows/` become `python-version-file: .python-version`.
- **Hooks:** `.claude/hooks/run_hook.sh` first tries `~/.cache/hart/venv-<version>/bin/python`, then `python<version>`, then its present order. It keeps its 3.11 floor, and a guard still blocks (exit 2) when no Python is found. The hooks import only the standard library and `hartlib`.
- **Test:** the guard with a wrong version, a missing package, a wrong pin and a good venv. `run_hook.sh` choosing the venv over `python3` on PATH (its tests already fake `HART_HOOK_BREW_PYTHON`).
- **Docs:** one line in `tools/AGENTS.md` (the repo's Python is `~/.cache/hart/venv-3.15`, named by `.python-version` from `make venv`, at the version in `.python-version`; scripts use `$(PY)` or `sys.executable`, never a bare `python3`). The comment at the top of `requirements.txt` says to install with `make venv`.
- Out of scope, on the owner's list (2026-12-11): the `Bash(python3 …)` permission entries in `.claude/settings.json` (5), which are the owner's permission settings, and the `#!/usr/bin/env python3` shebangs (about 140), which don't matter while every caller names the interpreter.

### RP-L2

- Interpreter: `/opt/homebrew/opt/python@3.15/bin/python3.15` (3.15.3, not on PATH as `python3.15`). Build the venv with `HART_VENV` set to a folder in the scratchpad, never in the repo or at `~/.cache/hart/venv-3.15`.
- Install `requirements.txt` package by package and record each one that fails, with its reason: no 3.15 wheel and the source build fails, or a pin too old for 3.15 together with the first version that installs. Likely to lag: manifold3d, mapbox_earcut, rtree, PyMuPDF, scipy, shapely.
- With what installs, run the unit tests (`make test LOCAL=1` with `PY` set to the trial venv) and `make check`. Sort the failures by cause: missing package, removed standard-library module, deprecation, or other. Name a file and a test for each cause.
- The report goes to the lead. It changes no tracked file and opens no PR.

### RP-L3

- `.python-version` becomes `3.15`. Pins move to the first versions RP-L2 found that install on 3.15. `make venv` rebuilds. CI must pass on 3.15.
- If RP-L2 found code to change (a removed module, a deprecation now an error), that change goes in this PR or a lane before it.
- The owner updates the 5 `venv-3.13` permission lines in `.claude/settings.json` to the new version.

### RP-L4

- About 105 Python files under `factory/`, `tools/hosts/` and `.claude/hooks/` name `"python3"` or `sys.executable`. Change the subprocess calls that start a repo script with `"python3"` to `sys.executable`. Leave calls that run Python on another host (the Pi, Windows, WSL) alone.
- About 20 `.sh` scripts under `factory/` and `tools/` call `python3`: use `"${PY:-python3.13}"`, with the version read from `.python-version` where the script can.
- No change in behaviour: the existing tests must pass, plus one test that fails if a bare `"python3"` reaches `subprocess` in `factory/agent/`.

### RP-L5

- **Launcher:** `factory/bin/hart-python`, a few lines of POSIX sh. It reads `.python-version` from the repo the script sits in, runs `~/.cache/hart/venv-<version>/bin/python` if present, else `python<version>`, and passes every argument through (`exec`). `make venv` links it into a folder on PATH (`~/.local/bin` if it is on PATH; otherwise it says which folder to add). RP-L1's guard reports a missing launcher.
- **Shebangs:** the roughly 140 `#!/usr/bin/env python3` lines become `#!/usr/bin/env hart-python`, except scripts that run on the Pi or Windows hosts (`tools/hosts/`, anything `sync_hart_package.sh` ships, the Jython under `jmri/`). Those keep `python3`, since the hosts have no launcher. Find them with `python3 factory/repo/pipeline_query.py node <path>` or the deploy manifest, and list them in the PR.
- **CI:** the workflows put `factory/bin` on PATH, so a script run by its shebang works there too.
- **Check:** a check fails when a repo-side script gets a bare `python3` shebang, with the host-side folders exempt.
- Many files: run `make inflight` first and land fast, or split by folder if anything overlaps.

## Open after close

The owner approves these, and the desk routes them; this project does not do them.

- The win_run.sh change: it still syncs requirements into WSL's `~/hart/.venv` (3.13). It should stop, and then the 3.13 venvs (`~/.cache/hart/venv-3.13` on the Mac, `~/hart/.venv` in WSL) can be removed after a passing Windows run on main.
- The 5 `venv-3.13` permission lines in `.claude/settings.json` can be removed once today's lanes have synced to 3.15.
- The main checkout's `.venv`, a symlink to the shared venv that Dispatch added after RP-L1, should be removed.

## Retro

Agent outcomes: 98 lane PRs closed: 98 merged (0 re-landed, 8 lanes in a series), 0 closed unmerged; first-time share 1.0; 126 guard blocks (subagent_guard: interpreter-code 35, subagent_guard: git-write 33, subagent_guard: make-ready-options 12): 120 real, 6 false; 21 review findings, 15 confirmed by finding-verifier (share 0.71); 0 turn-limit stops. These count the whole repo that day, not only this project.

What worked:

- The repo now runs on 3.15. It took RP-L1 (the shared venv at `~/.cache/hart/venv-3.15`, named by `.python-version`), RP-L1b (Makefile quoting), RP-L4 and RP-L4h (`sys.executable` and `$PY`), RP-L5 (the `hart-python` launcher and shebangs), RP-L3w (WSL on 3.15) and RP-L3 (`.python-version` 3.15), with #2204, #2239, #2238, #2246, #2248, #2263 and #2259.
- RP-L2's throwaway trial scoped RP-L3 before it started: PyMuPDF with `--no-deps`, one fix to traced.py, and nothing else.
- Splitting RP-L4 by folder let two lanes build in parallel without touching the same files.

What to fix, each a lane, a PR or none:

- #2242: tests that copy a block of check.sh into a script miss the variables set above that block. Since RP-L1 that is `PY`, and main went red twice (#2242, #2265). Copied blocks now set `PY` themselves; a test that copies a block should also set what the block reads.
- none: RP-L1's bare-`python3` check covered only Makefile recipes, not the Python scripts that recipes start. Deleting the old `.venv` then broke `make ready`'s mypy and ruff steps for everyone until #2233 and the symlink. RP-L4 and RP-L4h closed it.
- RP-L3w: moving the repo's Python version also has to move the Windows box (WSL), since `make ready` sends work there when the Mac is busy. RP-L3 found this only on its second make ready. The next version bump runs `tools/hosts/remote/setup_wsl_python.sh` first.
