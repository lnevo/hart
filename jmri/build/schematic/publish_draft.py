"""publish_draft.py [--check | --preview DIR]

Draw the system schematic with the schematic-maps plugin and publish it in docs/ops:
schematic-system-draft.svg (the file keeps its name; the DRAFT mark came off when the owner approved the helix-join
release, 2026-11-17) and a Letter landscape PDF printed by
Chrome, and one SVG per station detail sheet (the `detail_sheets` preference) in docs/ops/stations/. Inputs: the layer files in jmri/layouts/hart/data/schematic/ and the plan graphs in its inputs/ folder
(track only, regenerated from the owner's AnyRail export as its README says). The plugin is this checkout's submodule
external/model-railroad-skills at its pinned commit (`git submodule update --init external/model-railroad-skills`
in a new worktree), or SCHEMATIC_PLUGIN=<plugin folder> for a trial of other plugin code.

--check draws and compares with the published SVG and the station sheets without writing anything (exit 1 if
any differ). Car counts and mileposts use the plan's lengths on every level (the layer files hold no measured
lengths since 2026-11-20: block_lengths.csv is the one record).
A publish writes schematic-system-draft.fingerprint.json beside the SVG (fingerprint: the pinned plugin commit,
the graphs, the merged view's layer files the plugin reads, the published SVG and station sheets, one sha256 each).
While the fingerprint taken now equals it, --check skips the drawing; otherwise it draws, compares, and on a
difference names the inputs that changed, the first differing lines of each sheet, and the commands to republish
or preview. A publish while it equals it (and the PDF is there) takes the published sheets as the drawing and
draws only if it moves the title block. The station sheets draw once, in parallel (station_jobs). The station map
pages are checked every time.
--preview DIR draws the SVG and its PDF into DIR for the owner to look at; docs/ops, the layer files and the
title block's date and revision are left alone.
When the drawing itself (everything but the title block), or a station sheet's, differs from main's, publishing sets `date` to today and
`revision` to main's revision plus one in the page's preferences file, then draws again. Counting from main, not
from the last publish, keeps a branch that publishes several times at one revision. A revision that is not a
whole number is left alone. If anything fails after that, the preferences file is put back.
Main is where this branch left origin/main (`git merge-base HEAD origin/main`). If git cannot find that commit
(no origin/main, a shallow clone), publishing stops before it writes anything and names the git command that
brings it in; it also stops if git fails to read a file there. --check and --preview never need it.
The station map pages are drawn from this sheet, so publishing then copies the title block's revision and date to
them through jmri/build/site/site_package.py (hartops.map_revision rebuilds www/data/crew.json), and --check fails while any differs.
After a commit that changes the drawing, run jmri/build/schematic/evolution.py to keep its picture.

The plugin's solved-sheet cache (SCHEMATIC_CACHE, default <main checkout>/.cache/hart/schematic, shared by every worktree; HART_CACHE_DIR moves the base; a folder only this user can open)
is on for the plugin commands this runs and for solved_sheet(), the one way build_layout_le.py, build_cats_panel.py
and build_device_map.py get the solved bands, so they and publishing solve the same inputs once between them. The
key covers the source of the plugin code the solve runs, the graphs and the layer files, so a SCHEMATIC_PLUGIN trial
or an edited layer file solves again; a change to the title block's date, revision or sheet alone does not (the
plugin draws the cached page again with them). build_layout_le.py also keeps its Layout Editor panels and their fit
grids there (cache_on). SCHEMATIC_CACHE= (empty) turns it off, as must any test that patches plugin code. factory/check.sh sets it
to the same folder for every job, the unit tests included.
"""

import concurrent.futures
import contextlib
import datetime
import difflib
import functools
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("ops/lib")
from hartlib.layout import layer_files, track_names  # noqa: E402
from hartlib.core import paths  # noqa: E402
from hartlib.screenshot import ChromeMissing, find_chrome  # noqa: E402
from hartops import map_revision  # noqa: E402

REPO = paths.REPO_ROOT
CACHE = paths.cache_dir("schematic")  # <main checkout>/.cache/hart/schematic, shared by every worktree
DATA = REPO / "jmri/layouts/hart/data/schematic"
GRAPHS = DATA / "inputs"
OUT = REPO / "docs/ops"
STATIONS = OUT / "stations"  # one SVG per station detail sheet
INPUTS = [(Path(graph).name, sheet) for sheet, graph in track_names.PLAN_GRAPHS.items()]  # the last sets the page

PLUGIN = Path(os.environ.get("SCHEMATIC_PLUGIN") or REPO / "external/model-railroad-skills/plugins/schematic-maps")
if PLUGIN.is_dir():
    hartlib.root.use(".", root=PLUGIN)  # plugin() stops when it is missing or off its pin
hartlib.root.use("jmri/build/schematic")
import helix_labels  # noqa: E402
import host_screen  # noqa: E402

# the plugin's title box (it grows for a long title line), drawn after the drawing itself
TITLE_BOX = re.compile(r'<rect x="24" y="728" width="([\d.]+)" height="64"')


class PublishError(Exception):
    """Publishing or checking cannot go on; the message says why and what to run. main() prints it and exits 1."""


class PluginMissing(PublishError):
    """The schematic-maps plugin is not in this checkout or is off its pinned commit, and SCHEMATIC_PLUGIN is not
    set. The --check builders skip on it (build_signals, build_cats_panel); le_common turns it into a BuildError."""


class DrawFailed(PublishError):
    """bin/schematic exited non-zero; its output is printed already. main() exits with its status."""

    def __init__(self, returncode: int) -> None:
        super().__init__(f"bin/schematic exited {returncode}")
        self.returncode = returncode


# hartops.map_revision.PAGE_SHEET must name the last input, which sets the page: a test pins it
# (test_publish_draft.PageSheet), so no importer stops at import.


def page_prefs():
    """The preferences section that sets the page: the last input's in preferences.json (hartops.map_revision)."""
    return map_revision.page_prefs(DATA)


def _git(*args):
    return subprocess.run(["git", "-C", str(REPO), *args], capture_output=True, text=True)


@functools.cache
def main_base() -> str:
    """The commit where this branch left main, asked of git once per run. Publishing stops if git cannot tell (no
    origin/main, a shallow clone): compared with HEAD instead, a committed drawing change would equal itself and
    keep its old revision. --check and --preview never ask, so they run in a clone without origin/main (CI's is one)."""
    r = _git("merge-base", "HEAD", "origin/main")
    base = r.stdout.strip()
    if r.returncode != 0 or not base:
        why = r.stderr.strip() or f"exit {r.returncode}, no commit named"
        if _git("rev-parse", "--verify", "--quiet", "origin/main").returncode != 0:
            fix = "This checkout has no origin/main: run `git fetch origin main:refs/remotes/origin/main`"
        elif _git("rev-parse", "--is-shallow-repository").stdout.strip() == "true":
            fix = "This clone is shallow, so the shared commit is not in it: run `git fetch --unshallow origin`"
        else:
            fix = (
                "HEAD and origin/main share no commit: check out a branch made from main "
                "(`make wt TOPIC=<topic>`) and bring the drawing change there"
            )
        raise PublishError(
            f"`git merge-base HEAD origin/main` failed ({why}), so the revision cannot be counted from "
            f"main; nothing written. {fix}, then run `python3 jmri/build/schematic/publish_draft.py` again"
        )
    return base


_MAIN_BLOBS: dict[tuple[str, str], bytes] = {}  # (base, path) -> the file's bytes on main
_MAIN_FOLDERS: set[tuple[str, str, str]] = set()  # (base, folder, suffix) read into _MAIN_BLOBS


def _read_folder_on_main(base: str, rel: str) -> None:
    """Keep in _MAIN_BLOBS every file on main in `rel`'s folder with its suffix: one ls-tree and one cat-file --batch
    in place of two git calls per file (the station sheets are read one by one). Keeps nothing on a git failure;
    on_main then reads the file alone and names the failure."""
    folder, suffix = rel.rpartition("/")[0], Path(rel).suffix
    r = subprocess.run(
        ["git", "-C", str(REPO), "ls-tree", "-z", "--name-only", base, "--", f"{folder}/" if folder else "."],
        capture_output=True,
    )
    if r.returncode != 0:
        return
    # why: -z lists names as they are; without it git C-quotes a name with a space or non-ASCII letter
    listed = r.stdout.decode().split("\0")
    names = [n for n in listed if n and n.endswith(suffix) and "/" not in n[len(folder) + 1 :]]
    got: dict[tuple[str, str], bytes] = {}
    if names:
        cat = subprocess.run(
            ["git", "-C", str(REPO), "cat-file", "--batch"],
            input="".join(f"{base}:{n}\n" for n in names).encode(),
            capture_output=True,
        )
        if cat.returncode != 0:
            return
        out, at = cat.stdout, 0
        for n in names:
            end = out.find(b"\n", at)
            head = out[at:end].split()
            if len(head) != 3 or head[1] != b"blob":
                return
            size = int(head[2])
            got[(base, n)] = out[end + 1 : end + 1 + size]
            at = end + 1 + size + 1
    _MAIN_BLOBS.update(got)
    _MAIN_FOLDERS.add((base, folder, suffix))


def on_main(path: Path) -> str | None:
    """The file's text where this branch left main (None if it was not there). A git failure raises PublishError:
    read as "not there", it would count the revision from nothing."""
    base, rel = main_base(), path.relative_to(REPO).as_posix()
    folder = (base, rel.rpartition("/")[0], Path(rel).suffix)
    if (base, rel) not in _MAIN_BLOBS and folder not in _MAIN_FOLDERS:
        _read_folder_on_main(base, rel)
    if (base, rel) in _MAIN_BLOBS:
        with contextlib.suppress(UnicodeDecodeError):
            return _MAIN_BLOBS[(base, rel)].decode().replace("\r\n", "\n").replace("\r", "\n")  # as text=True reads it
    elif folder in _MAIN_FOLDERS:
        return None  # git read the commit's folder; the path is not in it
    r = _git("ls-tree", "-z", "--name-only", base, "--", rel)
    if r.returncode == 0 and not r.stdout.strip("\0"):
        return None  # git read the commit; the path is not in it
    if r.returncode == 0:
        r = _git("show", f"{base}:{rel}")
    if r.returncode != 0:
        raise PublishError(
            f"git could not read {rel} at {base} ({r.stderr.strip() or f'exit {r.returncode}'}), so "
            "the drawing cannot be compared with main; the files this run changed are put back. Run "
            "`git fsck` if git names a missing or corrupt object, then "
            "`python3 jmri/build/schematic/publish_draft.py` again"
        )
    return r.stdout


def plugin() -> Path:
    """The plugin folder: SCHEMATIC_PLUGIN, else this checkout's submodule at its pinned commit. PluginMissing when
    the submodule is not checked out or is off its pin."""
    env = os.environ.get("SCHEMATIC_PLUGIN")
    if env:
        print(f"plugin: {env} (SCHEMATIC_PLUGIN)")
        return Path(env)
    sub = REPO / "external/model-railroad-skills"
    p = sub / "plugins/schematic-maps"
    if not (p / "bin/schematic").exists():
        raise PluginMissing(
            "schematic-maps plugin not found: run git submodule update --init external/model-railroad-skills"
        )
    have, pinned = _submodule_commits(REPO)
    if have != pinned:
        raise PluginMissing(
            f"submodule is at {have[:8]}, pinned {pinned[:8]}: run git submodule update, "
            "or set SCHEMATIC_PLUGIN to draw with other plugin code on purpose"
        )
    print(f"plugin: submodule at {have[:8]}")
    return p


@functools.cache
def _submodule_commits(repo: Path) -> tuple[str, str]:
    """(the submodule's HEAD, its pinned commit), asked of git once per run (plugin() is called by each step)."""
    git = lambda *a: subprocess.run(["git", *a], capture_output=True, text=True).stdout.strip()
    have = git("-C", str(repo / "external/model-railroad-skills"), "rev-parse", "HEAD")
    return have, git("-C", str(repo), "ls-files", "-s", "external/model-railroad-skills").split()[1]


def cache_env():
    """os.environ with SCHEMATIC_CACHE set to CACHE (made private to this user) unless the caller set it, even to
    empty (off)."""
    env = dict(os.environ)
    if "SCHEMATIC_CACHE" not in env:
        CACHE.mkdir(parents=True, exist_ok=True)
        CACHE.chmod(0o700)  # the plugin unpickles what is in it: nobody else may write there
        env["SCHEMATIC_CACHE"] = str(CACHE)
    return env


@contextlib.contextmanager
def cache_on():
    """The plugin's cache on (cache_env) for the code inside, in this process; the variable as it was afterwards."""
    old = os.environ.get("SCHEMATIC_CACHE")
    os.environ["SCHEMATIC_CACHE"] = cache_env()["SCHEMATIC_CACHE"]
    try:
        yield
    finally:
        if old is None:
            del os.environ["SCHEMATIC_CACHE"]
        else:
            os.environ["SCHEMATIC_CACHE"] = old


def solved_sheet(sheet, desk=False):
    """The solved Sheet of the schematic (INPUTS from GRAPHS, layer files in DATA), from the plugin's `sheet` module,
    through the cache. Every builder gets its bands here, on publishing's cache key (`desk`: with desk_min_cells). Its page
    options gain le_window and cats_window, both from the page's host_screen (apply_host_screen): the one place the
    Layout Editor panel's and the CATS desks' windows are derived. host_screen.HostScreenError when that stops; a
    caller turns it into its own error (le_common.schematic: BuildError)."""
    with cache_on():
        built = sheet.build([(str(GRAPHS / g), n) for g, n in INPUTS], str(layer_files.view(DATA, desk)))
    apply_host_screen(built.opts)
    return built


def apply_host_screen(opts, data=DATA):
    """`opts` (the solved page options) with le_window and cats_window from preferences.json's host_screen
    (host_screen.apply, over every section of the file in `data`). Every stop is a host_screen.HostScreenError,
    a preferences file that cannot be read included."""
    try:
        map_revision.page_prefs(data)  # stops on a sheet.preferences.json beside it
        sections = layer_files.read_file("preferences", data)
    except ValueError as exc:  # LayerFileError is one
        raise host_screen.HostScreenError(f"the page's preferences: {exc}") from exc
    return host_screen.apply(opts, sections, map_revision.PAGE_SHEET)


FINGERPRINT = OUT / "schematic-system-draft.fingerprint.json"
FINGERPRINT_VERSION = 1
SCRIPT = Path(__file__).resolve()
# why: the plugin reads <kind>.json, <input>.<kind>.json and sheet.preferences.json (layers.py, cache.read_files)
LAYER_KINDS = ("plan_overrides", "hints", "preferences", "signals")
REPUBLISH = "python3 jmri/build/schematic/publish_draft.py"
PREVIEW = "python3 jmri/build/schematic/publish_draft.py --preview DIR"


def pinned_commit() -> str | None:
    if os.environ.get("SCHEMATIC_PLUGIN"):
        return None
    sub = REPO / "external/model-railroad-skills"
    # why: uncommitted edits in the submodule are not in its commit: no fingerprint, so --check draws
    if (sub / ".git").exists():
        dirty = subprocess.run(["git", "-C", str(sub), "status", "--porcelain"], capture_output=True, text=True)
        if dirty.returncode != 0 or dirty.stdout.strip():
            return None
    r = subprocess.run(
        ["git", "-C", str(REPO), "ls-files", "-s", "external/model-railroad-skills"], capture_output=True, text=True
    )
    fields = r.stdout.split()
    return fields[1] if r.returncode == 0 and len(fields) > 1 else None


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def view_files() -> list[str]:
    names = [n for _, n in INPUTS]
    return (
        [f"{k}.json" for k in LAYER_KINDS]
        + [f"{n}.{k}.json" for n in names for k in LAYER_KINDS]
        + ["sheet.preferences.json"]
    )


# why: plan_generated.json, preferences_generated.json, devices_field.csv, devices_generated.csv and
# why: label_track_keys.csv reach the drawing only through the merged view, so the view's files are hashed
def fingerprint(commit: str | None) -> dict | None:
    if commit is None:
        return None
    try:
        view = layer_files.view(DATA)
        inputs = {"plugin": commit, "script": _sha(SCRIPT), "helix_labels.py": _sha(Path(helix_labels.__file__))}
        inputs[layer_files.HELIX_TO_LABELS] = str(not helix_labels.words_off(DATA))
        inputs.update({f"inputs/{g}": _sha(GRAPHS / g) for g, _ in INPUTS})
        inputs.update({n: _sha(view / n) for n in view_files() if (view / n).is_file()})
        target = OUT / "schematic-system-draft.svg"
        sheets = {target.name: _sha(target)} if target.exists() else {}
        if STATIONS.exists():
            sheets.update({f"stations/{f.name}": _sha(f) for f in sorted(STATIONS.glob("*.svg"))})
    except (OSError, ValueError) as e:
        print(f"cannot take the drawing fingerprint ({e}); drawing to compare", file=sys.stderr)
        return None
    return {"version": FINGERPRINT_VERSION, "inputs": inputs, "sheets": sheets}


def read_fingerprint() -> dict | None:
    try:
        fp = json.loads(FINGERPRINT.read_text())
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        print(f"cannot read {FINGERPRINT.name} ({e}); drawing to compare", file=sys.stderr)
        return None
    return fp if isinstance(fp, dict) else None


def write_fingerprint() -> None:
    fp = fingerprint(pinned_commit())
    if fp is None:
        print(f"{FINGERPRINT.name} not written: no pinned plugin commit (SCHEMATIC_PLUGIN) or a file could not be read")
        return
    fp = {"_note": "written by publish_draft.py when it publishes; --check skips the drawing while it matches", **fp}
    text = json.dumps(fp, indent=2, sort_keys=True) + "\n"
    if FINGERPRINT.exists() and FINGERPRINT.read_text() == text:
        return
    FINGERPRINT.write_text(text)
    print(f"wrote {FINGERPRINT.relative_to(REPO)}")


def _same(fp, committed):
    return bool(fp) and bool(committed) and all(fp[k] == committed.get(k) for k in ("version", "inputs", "sheets"))


def changed_keys(fp, committed, part):
    now, was = (fp or {}).get(part) or {}, (committed or {}).get(part) or {}
    return sorted(k for k in now.keys() | was.keys() if now.get(k) != was.get(k))


def first_differences(published: str, drawn: str, lines: int = 6) -> list[str]:
    diff = difflib.unified_diff(published.splitlines(), drawn.splitlines(), "published", "drawn", n=0, lineterm="")
    out = []
    for line in diff:
        out.append(line if len(line) <= 160 else line[:157] + "...")
        if len(out) >= lines + 2:
            break
    return out


def report_failure(fp, committed, sheet, stations):
    if committed is None:
        print(f"no committed fingerprint ({FINGERPRINT.relative_to(REPO)})")
    elif fp is None:
        print("the current fingerprint could not be taken")
    else:
        keys = changed_keys(fp, committed, "inputs")
        print(f"inputs changed since the committed fingerprint: {', '.join(keys) if keys else 'none'}")
        keys = changed_keys(fp, committed, "sheets")
        if keys:
            print(f"published sheets changed since the committed fingerprint: {', '.join(keys)}")
    target = OUT / "schematic-system-draft.svg"
    pairs = [(target, sheet)] + [(STATIONS / n, svg) for n, svg in stations]
    for path, drawn in pairs:
        published = path.read_text() if path.exists() else None
        if published == drawn:
            continue
        print(f"{path.relative_to(REPO)} differs from the drawing:")
        if published is None:
            print("  not published")
        elif drawn is None:
            print("  no longer drawn")
        else:
            print("\n".join(f"  {line}" for line in first_differences(published, drawn)))
    print(f"to republish: {REPUBLISH}")
    print(f"when the look is new, the owner approves it first: {PREVIEW}")


def compare_drawing():
    """(sheet current, [station sheets that differ]) for --check. When the fingerprint of the drawing's inputs and the
    published sheets equals the committed one, nothing is drawn; otherwise both are drawn and compared, and a
    difference is explained (report_failure)."""
    fp, committed = fingerprints()
    if _same(fp, committed):
        print(f"drawing inputs and sheets match {FINGERPRINT.name}: not drawn again")
        return True, []
    target = OUT / "schematic-system-draft.svg"
    sheet, sheets = draw(), draw_stations()
    same = target.exists() and target.read_text() == sheet
    differ = stations_differ(sheets)
    if same and not differ:
        if committed is not None and fp is not None:
            keys = changed_keys(fp, committed, "inputs") + changed_keys(fp, committed, "sheets")
            print(f"sheets current; {FINGERPRINT.name} is behind ({', '.join(keys)}): {REPUBLISH} records it")
    else:
        report_failure(fp, committed, sheet, [(n, sheets.get(n)) for n in differ])
    return same, differ


def fingerprints():
    """(the drawing fingerprint taken now, the committed one); PluginMissing without the plugin."""
    committed = read_fingerprint()
    return (fingerprint(pinned_commit()) if plugin() else None), committed


def published_stations() -> dict[str, str]:
    """{file name: SVG} of the station sheets in docs/ops/stations, as draw_stations returns them."""
    return {f.name: f.read_text() for f in sorted(STATIONS.glob("*.svg"))} if STATIONS.exists() else {}


def draw() -> str:
    """The schematic SVG as the plugin draws it now. DrawFailed when bin/schematic fails."""
    with tempfile.TemporaryDirectory() as tmp:
        svg = Path(tmp) / "sheet.svg"
        run = subprocess.run(
            [
                str(plugin() / "bin/schematic"),
                "draw",
                str(svg),
                "--data",
                str(layer_files.view(DATA)),
                *(f"{GRAPHS}/{g}:{n}" for g, n in INPUTS),
            ],
            capture_output=True,
            text=True,
            env=cache_env(),
        )
        print(run.stdout + run.stderr, end="")
        if run.returncode:
            raise DrawFailed(run.returncode)
        return helix_labels.sheet(svg.read_text(), DATA)


def draw_stations() -> dict[str, str]:
    """{file name: SVG} of every station detail sheet (the detail_sheets preference), drawn from both
    inputs so the sheet-wide look (helix coils, mileposts) reaches them as it does the overall sheet. DrawFailed
    when bin/schematic fails."""
    plugin_bin, view = str(plugin() / "bin/schematic"), str(layer_files.view(DATA))
    jobs = station_jobs()
    with tempfile.TemporaryDirectory() as tmp:

        def one(n):
            return subprocess.run(
                [
                    plugin_bin,
                    "detail",
                    f"{tmp}/{n}/",
                    "--data",
                    view,
                    *(f"{GRAPHS}/{g}:{name}" for g, name in INPUTS),
                    *(a for s in jobs[n] for a in ("--station", s)),
                ],
                capture_output=True,
                text=True,
                env=cache_env(),
            )

        with concurrent.futures.ThreadPoolExecutor(len(jobs)) as pool:
            runs = list(pool.map(one, range(len(jobs))))
        for run in runs:
            print(run.stdout + run.stderr, end="")
        for run in runs:
            if run.returncode:
                raise DrawFailed(run.returncode)
        drawn = sorted(Path(tmp).glob("*/*.svg"), key=lambda f: f.name)
        return {f.name: helix_labels.sheet(f.read_text(), DATA) for f in drawn}


# why: level sheets take most of the time (6.9, 6.0, 1.8 s; station cuts under 1 s), so each gets its own process
def station_jobs() -> list[list[str]]:
    try:
        sections = layer_files.merged(DATA, "preferences").values()
        names = list(dict.fromkeys(n for s in sections if isinstance(s, dict) for n in s.get("detail_sheets") or {}))
    except (OSError, ValueError):
        names = []
    levels = [[n] for n in names if n.lower().endswith("level")]
    rest = [n for n in names if not n.lower().endswith("level")]
    return (levels + [rest] if rest else levels) or [[]]


def stations_differ(sheets):
    """Names of station sheets that differ from (or are missing in, or no longer belong to) docs/ops/stations."""
    have = {f.name for f in STATIONS.glob("*.svg")} if STATIONS.exists() else set()
    return sorted(
        n for n in have | set(sheets) if n not in sheets or n not in have or (STATIONS / n).read_text() != sheets[n]
    )


def write_stations(sheets, folder):
    folder.mkdir(parents=True, exist_ok=True)
    for f in folder.glob("*.svg"):
        if f.name not in sheets:
            f.unlink()
    for name, svg in sheets.items():
        (folder / name).write_text(svg)


def drawing_only(svg):
    """The sheet up to the title block (which the plugin draws last), to tell a real drawing change."""
    box = TITLE_BOX.search(svg)
    return svg[: box.start()] if box else svg


def next_fields(main_prefs, today):
    """(date, revision) for a changed drawing: today and main's revision plus one; None if that revision
    is not a whole number (a lettered revision is the owner's to set). `main_prefs`: the page's preferences section
    on main, or None for none."""
    rev = main_prefs.get("revision", 0) if main_prefs else 0
    if isinstance(rev, bool) or not str(rev).strip().isdigit():
        return None
    return today.isoformat(), int(rev) + 1


def prefs_on_main(prefs: layer_files.Section) -> dict:
    """The page's preferences section where this branch left main. PublishError (one line) if main has no such
    file or section: counted from nothing, the revision would restart at 1."""
    text = on_main(prefs.path)
    if text is None:
        raise PublishError(
            f"{prefs.path.relative_to(REPO)} is not on main, so the revision cannot be counted from "
            "main; nothing written. Publish from a branch made from a main that has it"
        )
    try:
        return prefs.of(text, f"{prefs.path.name} on main")
    except layer_files.LayerFileError as exc:
        raise PublishError(f"{exc}; nothing written") from exc


def set_fields(prefs, date, rev):
    """Set the title block's date and revision in the page's preferences section (a hartlib.layout.layer_files.Section)."""
    section = prefs.read()
    section["date"], section["revision"] = date, rev
    prefs.write(section)


def pdf(svg_path: Path, pdf_path: Path) -> None:
    """Print the SVG to a Letter landscape PDF with headless Chrome. PublishError when there is no Chrome; a failed
    print is the subprocess error."""
    try:
        chrome = find_chrome()
    except ChromeMissing as exc:
        raise PublishError(str(exc)) from exc
    with tempfile.TemporaryDirectory() as tmp:
        page = Path(tmp) / "page.html"
        page.write_text(
            "<!doctype html><style>@page{size:11in 8.5in;margin:0}html,body{margin:0}"
            "img{width:11in;height:8.5in;display:block}</style>"
            f'<img src="{svg_path.resolve().as_uri()}">'
        )
        subprocess.run(
            [
                chrome,
                "--headless",
                "--disable-gpu",
                f"--user-data-dir={tmp}/profile",
                "--no-pdf-header-footer",
                f"--print-to-pdf={pdf_path}",
                page.as_uri(),
            ],
            capture_output=True,
            timeout=120,
            check=True,
        )


def main(argv: list[str]) -> int:
    """Run publish_draft with `argv`; a PublishError ends the run with its message, a failed drawing with the
    plugin's exit status."""
    try:
        return run(argv)
    except DrawFailed as exc:
        return exc.returncode
    except PublishError as exc:
        sys.exit(str(exc))


def run(argv: list[str]) -> int:
    """--check, --preview DIR or a publish (the module docstring); PublishError when one cannot go on."""
    target = OUT / "schematic-system-draft.svg"
    i = argv.index("--preview") + 1 if "--preview" in argv else None
    unknown = [a for n, a in enumerate(argv) if a not in ("--check", "--preview") and n != i]
    if unknown or ("--check" in argv and i):  # anything else would publish: say how to call it instead
        print(__doc__.split("\n\n")[0])
        return 2
    if "--preview" in argv:
        return run_preview(argv)
    if "--check" in argv:
        return check_published()
    return run_publish(target)


def run_preview(argv: list[str]) -> int:
    i = argv.index("--preview")
    if i + 1 >= len(argv) or argv[i + 1].startswith("--"):
        raise PublishError("--preview needs a folder")
    folder = Path(argv[i + 1]).expanduser().resolve()
    if folder.is_relative_to(REPO):
        raise PublishError(f"--preview writes outside the repo; {folder} is inside it")
    write_stations(draw_stations(), folder / "stations")
    return preview(draw(), folder)


def check_published() -> int:
    same, differ = compare_drawing()
    print("published draft is current" if same else "published draft differs from the drawing")
    print(f"station sheets differ: {', '.join(differ)}" if differ else "station sheets are current")
    try:
        pages = [p.relative_to(REPO).as_posix() for p in map_revision.drift(prefs=page_prefs())]
        pages = [
            f"{p} (differs from crew_master.build: the crew master or the title block)"
            if p == "www/data/crew.json"
            else p
            for p in pages
        ]
    except ValueError as e:
        pages = [str(e)]
    print(
        f"station map pages differ from the title block: {', '.join(pages)}"
        if pages
        else "station map pages carry the title block's revision and date"
    )
    return 0 if same and not differ and not pages else 1


def run_publish(target: Path) -> int:
    try:
        prefs = page_prefs()
        map_revision.planned(REPO / "www", prefs)  # the station map data holds together before any write
    except ValueError as e:
        raise PublishError(f"station map pages: {e}; nothing written") from e
    main_base()  # stops here, before any write, if git cannot find it
    site_package = site_package_that_builds()
    kept = {p: p.read_text() for p in (prefs.path,)}  # put back if anything below fails
    try:
        if _same(*fingerprints()) and (OUT / "schematic-system-draft.pdf").exists():
            # why: the fingerprint covers the inputs, the plugin pin and the published sheets: a drawing equals them
            print(f"drawing inputs and sheets match {FINGERPRINT.name}: the published sheets stand for the drawing")
            sheet, sheets = target.read_text(), published_stations()
        else:
            sheet, sheets = draw(), draw_stations()
        publish(sheet, target, prefs, kept[prefs.path], stations_changed(sheets))
        if prefs.path.read_text() != kept[prefs.path]:
            sheets = draw_stations()  # publish set the title block's date and revision: the station sheets carry it
        write_stations(sheets, STATIONS)
        print(f"wrote the station sheets in {STATIONS.relative_to(REPO)}")
        write_station_map_pages(site_package)
        write_fingerprint()
    except BaseException:
        for p, text in kept.items():
            if p.read_text() != text:
                p.write_text(text)
                print(f"put back {p.name}")
        raise
    return 0


# why: the site package holds the one builder of these files; it writes them, not this script
SITE_PACKAGE = REPO / "jmri/build/site/site_package.py"
STATION_MAP_FILES = ["data/publications.json", "crew/maps", "data/crew.json"]


def _site_package():
    spec = importlib.util.spec_from_file_location("site_package", SITE_PACKAGE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def site_package_that_builds():
    try:
        site_package = _site_package()
    except (ImportError, OSError, SystemExit) as e:
        raise PublishError(f"cannot load {SITE_PACKAGE.relative_to(REPO)}: {e}; nothing written") from e
    try:
        site_package.build_tracked("data/crew.json")
    except site_package.ViewError as e:
        raise PublishError(f"station map pages: {e}; nothing written") from e
    return site_package


def _site_files() -> dict[Path, bytes]:
    out = {}
    for rel in STATION_MAP_FILES:
        path = REPO / "www" / rel
        files = sorted(path.rglob("*")) if path.is_dir() else [path]
        out.update({f: f.read_bytes() for f in files if f.is_file()})
    return out


def write_station_map_pages(site_package):
    before = _site_files()
    problems = site_package.write_tracked(only=STATION_MAP_FILES)
    if problems:
        raise PublishError("station map pages not all written:\n" + "\n".join(problems))
    changed = [p.relative_to(REPO).as_posix() for p, data in _site_files().items() if before.get(p) != data]
    for page in changed:
        print(f"set {page} to the title block's revision and date")
    if not changed:
        print("the station map pages already carry the title block's revision and date")


def preview(sheet, folder):
    """The drawing as it stands, into folder; nothing in the repo changes."""
    folder.mkdir(parents=True, exist_ok=True)
    svg, printed = folder / "schematic-system-draft.svg", folder / "schematic-system-draft.pdf"
    svg.write_text(sheet)
    printed.unlink(missing_ok=True)  # never report an old PDF as this one
    try:
        pdf(svg, printed)
    except (subprocess.SubprocessError, OSError) as e:
        print(f"PDF not printed: {e}")
    print(f"preview: {svg}" + (f" and {printed.name}" if printed.exists() else ""))
    return 0


def stations_changed(sheets):
    """Names of the station sheets whose drawing (title block left out) differs from main's, a new sheet included:
    the station maps carry the schematic's revision, so such a change moves it too."""
    return sorted(n for n, svg in sheets.items() if drawing_only(on_main(STATIONS / n) or "") != drawing_only(svg))


def publish(sheet: str, target: Path, prefs: layer_files.Section, original: str, stations: Sequence[str] = ()) -> None:
    """`stations`: the station sheets whose drawing changed (stations_changed); they move the revision as the overall
    sheet does. PublishError when the PDF is not printed."""
    base = on_main(target) or (target.read_text() if target.exists() else None)
    if base and (drawing_only(base) != drawing_only(sheet) or stations):
        fields = next_fields(prefs_on_main(prefs), datetime.date.today())
        now = prefs.of(original)
        if fields is None:
            print(
                f"drawing changed; revision {now.get('revision')!r} is not a number, so date and revision are left as set"
            )
        elif (now.get("date"), now.get("revision")) != fields:
            set_fields(prefs, *fields)
            print(f"drawing changed: title block set to {fields[0]}, revision {fields[1]}")
            sheet = draw()
    pdf_file = OUT / "schematic-system-draft.pdf"
    if target.exists() and target.read_text() == sheet and pdf_file.exists():
        print(f"{target.relative_to(REPO)} is current: SVG and PDF left as they are")
        return
    with tempfile.TemporaryDirectory() as tmp:
        svg, printed = Path(tmp) / target.name, Path(tmp) / "sheet.pdf"
        svg.write_text(sheet)
        try:
            pdf(svg, printed)
        except (subprocess.SubprocessError, OSError) as e:
            raise PublishError(f"PDF not printed, nothing written: {e}") from e
        if not printed.exists():
            raise PublishError("Chrome wrote no PDF, nothing written")
        shutil.copyfile(printed, pdf_file)  # the PDF first: a run stopped between the two leaves the SVG
        shutil.copyfile(svg, target)  # old, so the next publish sees it differ and prints again
    print(f"wrote {target} and the PDF (--check compares the SVG only; the PDF follows it)")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
