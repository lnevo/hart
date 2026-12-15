import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.core import fingerprint  # noqa: E402


class KeyTest(unittest.TestCase):
    def test_parts_are_framed(self):
        self.assertNotEqual(fingerprint.key("ab", "c"), fingerprint.key("a", "bc"))
        self.assertEqual(fingerprint.key("a", b"b"), fingerprint.key("a", b"b"))
        self.assertEqual(len(fingerprint.key("a")), 64)

    def test_path_is_its_contents_and_crlf_only_on_request(self):
        with tempfile.TemporaryDirectory() as d:
            crlf, lf = Path(d, "a"), Path(d, "b")
            crlf.write_bytes(b"x\r\ny\r\n")
            lf.write_bytes(b"x\ny\n")
            self.assertNotEqual(fingerprint.key(crlf), fingerprint.key(lf))
            self.assertEqual(fingerprint.key(crlf, crlf_as_lf=True), fingerprint.key(lf, crlf_as_lf=True))


class CacheTest(unittest.TestCase):
    def test_get_put_and_miss(self):
        with tempfile.TemporaryDirectory() as d:
            c = fingerprint.Cache(Path(d, "sub"))
            self.assertIsNone(c.get("k"))
            c.put("k", b"v")
            self.assertEqual(c.get("k"), b"v")

    def test_prune_by_age(self):
        with tempfile.TemporaryDirectory() as d:
            c = fingerprint.Cache(Path(d))
            old, new = c.put("old", b"1"), c.put("new", b"2")
            os.utime(old, (1, 1))
            self.assertEqual(c.prune(30), 1)
            self.assertIsNone(c.get("old"))
            self.assertEqual(c.get("new"), b"2")
            self.assertEqual(fingerprint.Cache(Path(d, "none")).prune(1), 0)
            self.assertTrue(new.exists())

    def test_named_cache_sits_under_the_cache_dir(self):
        with tempfile.TemporaryDirectory() as d:
            old = os.environ.get("HART_CACHE_DIR")
            os.environ["HART_CACHE_DIR"] = d
            try:
                self.assertEqual(fingerprint.cache("zz").folder, Path(d, "zz"))
            finally:
                if old is None:
                    del os.environ["HART_CACHE_DIR"]
                else:
                    os.environ["HART_CACHE_DIR"] = old


class StampTest(unittest.TestCase):
    def test_round_trip_skips_comments(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d, "approved_x.sha256")
            fingerprint.write_stamp(p, ["a" * 64, "b" * 64], "approved\nby the owner")
            self.assertEqual(fingerprint.read_stamp(p), ["a" * 64, "b" * 64])
            self.assertTrue(p.read_text().startswith("# approved\n# by the owner\n"))


class TrackedStampsTest(unittest.TestCase):
    """R66: no new committed fingerprint file beyond the known publish-proof forms."""

    KNOWN = (
        "approved_",  # approved_*.sha256
        "discovered_sml.stamp",
        "schematic-system-draft.fingerprint.json",
    )

    def test_no_new_tracked_fingerprint_files(self):
        import subprocess

        root = next(p for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir())
        done = subprocess.run(["git", "-C", str(root), "ls-files"], capture_output=True, text=True)
        if done.returncode != 0:
            self.skipTest("git cannot list files")
        bad = []
        for f in done.stdout.splitlines():
            name = Path(f).name
            low = name.lower()
            if not (low.endswith(".sha256") or "stamp" in low or "fingerprint" in low):
                continue
            if low.endswith((".py", ".md", ".sh")) or "/tests/" in f or f.startswith(("wiki/", "docs/")) and "fingerprint.json" not in low:
                continue
            if name.endswith(".png") or name.startswith(self.KNOWN[0]) or name in self.KNOWN[1:]:
                continue
            bad.append(f)
        self.assertEqual(bad, [], "a committed fingerprint proves a published output; others are .cache/hart/<name>/")


if __name__ == "__main__":
    unittest.main()
