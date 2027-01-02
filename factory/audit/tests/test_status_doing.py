# why: the Projects page's "Who is doing what" rows (factory/status/doing.py) leave private text out, and the page escapes every text; made-up text
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent", "factory/repo")
import doing  # noqa: E402



def z(clock: str) -> str:
    return f"2026-12-29T{clock}:00Z"


class MacSessions(unittest.TestCase):
    def test_a_private_title_is_left_out(self) -> None:
        more = ("see /Volumes/Data/x", "fix /srv/www/x", "path $HOME/x", "box fe80::1", "a secret name")
        for title in ("fix /Users/x/y", "see ~/notes", "box 192.0.2.7", "mail a@b.c", "C:\\Users", *more):
            self.assertEqual(doing.plain(title, lambda text: "secret" in text), "", title)
        self.assertEqual(doing.plain("fix the Pi at 10.0.0.150", lambda _t: False), "fix the Pi at 10.0.0.150")
        self.assertEqual(doing.plain("ssh pi@10.0.0.150", lambda _t: False), "")
        self.assertEqual(doing.plain("www/home/ and factory/audit, 12:30", lambda _t: False)[:9], "www/home/")


if __name__ == "__main__":
    unittest.main()
