import sys
import shutil
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

SCRIPTS = hartlib.root.REPO_ROOT / "www/scripts"
hartlib.root.use("www/scripts")
import prepare_site as build  # noqa: E402

INTRO = "Everything on the clipboard, readable on a phone, with a page for each job."


def _page(title="Session paperwork — HART", body=None, head=""):
    body = body if body is not None else f"<h1>Session paperwork</h1><p>{INTRO}</p><h2 id='jobs'>Crew sheets</h2>"
    return f"<!doctype html><html><head><title>{title}</title>{head}</head><body><header><p>Menu chrome that is not indexed.</p></header><main>{body}</main></body></html>"


def _site(pages: dict[str, str]) -> Path:
    root = Path(tempfile.mkdtemp())
    unittest.addModuleCleanup(shutil.rmtree, root, True)
    for name, text in pages.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text, encoding="utf-8")
    return root


def _index(root: Path) -> dict:
    return build.build_search_index(root)
