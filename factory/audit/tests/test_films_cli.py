"""tools/ctc_history/films.py sends each film name to its builder's main() and nothing else; no film is built here."""

from __future__ import annotations

import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

ROOT = hartlib.root.REPO_ROOT
HISTORY = ROOT / "tools/ctc_history"
hartlib.root.use("tools/ctc_history")
import films  # noqa: E402


class Dispatch(unittest.TestCase):
    def test_each_film_runs_its_own_builder(self) -> None:
        for name, module in films.FILMS.items():
            calls: list[str] = []
            fake = types.SimpleNamespace(main=lambda m=module: calls.append(m))
            with mock.patch.object(films.importlib, "import_module", return_value=fake) as imp:
                self.assertEqual(films.main([name]), 0)
            imp.assert_called_once_with(module)
            self.assertEqual(calls, [module])


if __name__ == "__main__":
    unittest.main()
