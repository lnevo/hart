import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

SCRIPTS = hartlib.root.REPO_ROOT / "www/scripts"
hartlib.root.use("www/scripts")
import prepare_site as build  # noqa: E402
import portal_common  # noqa: E402
import portal_photos as photos  # noqa: E402,F401
import portal_search_index as search  # noqa: E402,F401

try:
    from PIL import Image
except ImportError:
    Image = None

# Stands in for the private name in tests: the real check works by fingerprint and the name is never written.
PLANTED = "PLANTED-PRIVATE-MARKER"


def _write(root: Path, rel: str, text: str = "x") -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _page(
    title="Session paperwork — HART",
    body="<h1>Session paperwork</h1><p>Everything on the clipboard, readable on a phone, with a page for each job.</p>",
):
    return f"<!doctype html><html><head><title>{title}</title></head><body><main>{body}</main></body></html>"


def _png(path: Path, colour=(200, 120, 40), size=(300, 200)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, colour).save(path)
    return path


def _clean_env() -> dict:
    # why: the environment without any GIT_* variable (a hook or worktree sets GIT_DIR and friends)
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


class _Repo(unittest.TestCase):
    # why: a throwaway git repo holding a www/ tree; PORTAL points at it

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name) / "repo"
        self.portal = self.repo / "www"
        self.portal.mkdir(parents=True)
        env = mock.patch.dict(os.environ)  # restored on cleanup; the module's own git calls read it
        env.start()
        self.addCleanup(env.stop)
        for key in [k for k in os.environ if k.startswith("GIT_")]:
            del os.environ[key]
        subprocess.run(["git", "-C", str(self.repo), "init", "-q", "--template="], check=True, env=_clean_env())
        for patch in (
            mock.patch.object(build, "PORTAL", self.portal),
            mock.patch.object(portal_common, "PORTAL", self.portal),
            mock.patch.object(portal_common, "SITE_URL", "https://example.invalid/"),
            mock.patch.object(
                build.build_times_last, "LAST", Path(self._tmp.name) / "last-feed.json"
            ),  # never the real copy
            mock.patch.dict(
                os.environ,
                {
                    build.JPEG_CACHE_ENV: str(Path(self._tmp.name) / "cache"),
                    "HART_STEP_TIMINGS_LOG": str(Path(self._tmp.name) / "step-timings.tsv"),  # never the real log
                },
            ),
        ):
            patch.start()
            self.addCleanup(patch.stop)
        build._jpeg_cache_at.cache_clear()
        self.addCleanup(build._jpeg_cache_at.cache_clear)
        _write(self.repo, "jmri/build/site/published-files.json", "{}")

    def track_files(self, files: dict[str, str]) -> None:
        for rel, text in files.items():
            _write(self.portal, rel, text)
        add = ["git", "-C", str(self.repo), "add", "-f", *(f"www/{rel}" for rel in files)]
        subprocess.run(add, check=True, env=_clean_env())

    def track(self, rel: str, text: str = "x") -> Path:
        self.track_files({rel: text})
        return self.portal / rel
