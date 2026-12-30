"""evolution.py [output folder]

Keep a folder with a picture of every committed version of the schematic sample drawings.

Reads the versions from git history, so it can be re-run after every commit: the stage 0 samples from the
closed spike branch (the head of PR 423; the branch itself is deleted), then every committed change of the published
draft, docs/ops/schematic-system-draft.svg, after the spike copies (commit 60ce2ef3). The current branch's
history is read, so run it from the branch that has the drawing commit. Each version is saved as NNN_<commit>.svg
and .png; pictures that already exist are kept and new ones are added. macOS only (renders
the SVG with Chrome, or sips when Chrome is not installed); needs Pillow, which hart-python has:

    hart-python jmri/build/schematic/evolution.py

When Chrome is installed but makes no image, the run stops with EvolutionError on purpose: it no longer falls back
to sips without a word, since that silently put a blurrier picture among the sharp ones. Install or fix Chrome, or
remove it from the path, to use sips.

The repo root (REPO) is hartlib.core.paths.REPO_ROOT, which honours HART_REPO_ROOT.

Default folder: media/schematic-evolution under the repo root (media/ is gitignored, and a worktree has it linked;
the pictures are large). With no media/ (a fresh clone without the mirror) it stops with a message and makes nothing.
"""

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.core import paths  # noqa: E402
from hartlib.core.errors import HartlibError  # noqa: E402

REPO = paths.REPO_ROOT  # this checkout (a worktree's own folder in a worktree)
SPIKE = "tools/schematic/spike"  # why: a path inside SPIKE_REF, the old branch; the folder's move does not change it
SPIKE_REF = "0d49a3c68025eb5296258c137726832467e1fe1f"  # the head of PR 423; GitHub keeps it as pull/423/head
DRAFT = "docs/ops/schematic-system-draft.svg"
DRAFT_FROM = "60ce2ef3"  # the draft's first two commits are copies of spike samples already shown
ABBREV = "--abbrev=8"  # why: the saved files are named with 8 digits; git's own length grows with the repo
# the drawing that best shows the state at a commit, most complete first
PRIORITY = [
    "signals_sample.svg",
    "system_sample.svg",
    "main_asbuilt_sample.svg",
    "staging_sample.svg",
    "built_sample.svg",
]


class EvolutionError(HartlibError):
    """git, Chrome or sips could not give what the pictures are made from; the message names the command and why."""


def git(*args: str) -> str:
    """git's output for `args`, run in REPO. EvolutionError, with git's own message, when git fails."""
    try:
        run = subprocess.run(["git", *args], cwd=REPO, capture_output=True, text=True, check=False)
    except OSError as exc:
        raise EvolutionError(f"git could not be run: {exc}") from exc
    if run.returncode:
        raise EvolutionError(f"git {' '.join(args[:2])} failed (exit {run.returncode}): {run.stderr.strip()}")
    return run.stdout


def versions() -> list[tuple[str, str]]:
    """(hash, file) for each commit that changed a sample drawing, oldest first. EvolutionError when
    the spike commit is missing or git fails."""
    try:
        log = git(
            "log",
            "--reverse",
            ABBREV,
            "--format=@%h",
            "--name-only",
            SPIKE_REF,
            "--",
            f"{SPIKE}/*_sample.svg",
        )
    except EvolutionError as exc:
        raise EvolutionError(
            f"{SPIKE_REF[:8]} not found: run git fetch origin pull/423/head "
            f"(the spike's pictures number the folder, so they must come first). {exc}"
        ) from exc
    out: list[tuple[str, str]] = []
    head = ""
    files: list[str] = []
    for line in log.splitlines() + ["@"]:
        if line.startswith("@"):
            if head:
                pick = next((f"{SPIKE}/{p}" for p in PRIORITY if f"{SPIKE}/{p}" in files), None)
                if pick:
                    out.append((head, pick))
            head, files = line[1:], []
        elif line.strip():
            files.append(line.strip())
    log = git(
        "log",
        "--reverse",
        ABBREV,
        "--format=%h",
        f"{DRAFT_FROM}..HEAD",
        "--",
        DRAFT,
    )
    out += [(line, DRAFT) for line in log.splitlines() if line.strip()]
    return out


CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"


def render(svg: Path, png: Path) -> None:
    """The whole sheet as an image: Chrome when it is installed (sharp, twice the size), else sips. EvolutionError
    when the installed Chrome makes no image (no silent fall back to the blurrier sips picture), or sips fails."""
    from PIL import Image

    if Path(CHROME).exists():
        with tempfile.TemporaryDirectory() as tmp:
            shot = Path(tmp) / "shot.png"
            try:
                run = subprocess.run(
                    [
                        CHROME,
                        "--headless",
                        "--disable-gpu",
                        f"--user-data-dir={tmp}/profile",
                        f"--screenshot={shot}",
                        "--window-size=1056,816",
                        "--force-device-scale-factor=2",
                        "--hide-scrollbars",
                        svg.resolve().as_uri(),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=120,
                )
            except subprocess.TimeoutExpired as exc:
                raise EvolutionError(f"Chrome took over 120 s to render {svg.name}") from exc
            if not shot.exists():
                raise EvolutionError(
                    f"Chrome made no image of {svg.name} (exit {run.returncode}): {run.stderr.strip()[-300:]}"
                )
            Image.open(shot).convert("RGB").save(png)
            return
    run = subprocess.run(["sips", "-s", "format", "png", str(svg), "--out", str(png)], capture_output=True, text=True)
    if run.returncode:
        raise EvolutionError(f"sips could not render {svg.name} (exit {run.returncode}): {run.stderr.strip()}")
    flat = Image.new("RGB", Image.open(png).size, "white")
    flat.paste(Image.open(png).convert("RGBA"), mask=Image.open(png).convert("RGBA").split()[3])
    flat.save(png)


def main(folder: Path) -> None:
    from PIL import Image  # noqa: F401  stops before the slow renders when Pillow is missing

    folder.mkdir(parents=True, exist_ok=True)
    todo = versions()
    if not todo:
        raise EvolutionError("no committed drawings found")
    for i, (h, name) in enumerate(todo, 1):
        svg, png = folder / f"{i:03d}_{h}.svg", folder / f"{i:03d}_{h}.png"
        if not svg.exists():
            svg.write_text(git("show", f"{h}:{name}"))
        if not png.exists():
            render(svg, png)
    print(f"{len(todo)} versions in {folder}")


def default_folder():
    """<repo>/media/schematic-evolution; stops when media/ is missing rather than making a stray folder."""
    media = REPO / "media"
    if not media.is_dir():
        raise EvolutionError(
            f"{media} is missing. In a worktree link the main checkout's media/ (what make wt does: ln -s <main checkout>/media {media}); "
            "in a fresh clone make the gitignored folder; or name an output folder"
        )
    return media / "schematic-evolution"


def parse_args(argv: list[str]) -> argparse.Namespace:
    """An output folder, or none for the default. Exits 2 on anything else."""
    ap = argparse.ArgumentParser(prog="evolution.py", description=(__doc__ or "").split("\n\n")[1])
    ap.add_argument("folder", nargs="?", type=Path, help="output folder (default: media/schematic-evolution)")
    return ap.parse_args(argv)


def run_cli(argv: list[str]) -> int:
    args = parse_args(argv)
    try:
        main(args.folder.expanduser() if args.folder else default_folder())
    except EvolutionError as exc:
        print(f"evolution.py: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(run_cli(sys.argv[1:]))
