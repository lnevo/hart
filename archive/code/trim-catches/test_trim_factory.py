"""factory/audit/trim_factory.py: criterion 14 of make trim-score (wiki/projects/repo-trim.md, F0)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/audit")
import trim_factory as tf  # noqa: E402

USE_OWN = 'import hartlib.root\nhartlib.root.use("factory/ci")\nimport x\n'
USE_OTHER = 'import hartlib.root\nhartlib.root.use("factory/ci", "factory/agent")\n'


def is_test(p: str) -> bool:
    return "/tests/" in p


class Imports(unittest.TestCase):
    def test_hartlib_root_and_the_own_folder_are_not_hart(self) -> None:
        self.assertEqual(tf.hart_imports(USE_OWN, "factory/ci"), set())
        self.assertEqual(tf.hart_imports("from hartlib.root import use\n", "factory/ci"), set())
        self.assertEqual(tf.hart_imports('sys.path.insert(0, "tools/hartlib/src")\n', "factory/ci"), set())

    def test_another_folder_or_hartlib_module_is(self) -> None:
        self.assertEqual(tf.hart_imports(USE_OTHER, "factory/ci"), {"factory/agent"})
        self.assertEqual(tf.hart_imports("from hartlib.layout import names\n", "factory/ci"), {"hartlib.layout"})
        self.assertEqual(tf.hart_imports("from hartlib import core, root\n", "factory/ci"), {"hartlib.core"})
        self.assertEqual(tf.hart_imports('sys.path.insert(0, "tools/mqtt")\n', "factory/ci"), {"tools/mqtt"})


class Plugin(unittest.TestCase):
    def test_a_quiet_folder_that_imports_only_hartlib_root_is_a_candidate(self) -> None:
        texts = {
            "factory/ci/a.py": USE_OWN,
            "factory/ci/tests/test_a.py": USE_OTHER,
            "factory/agent/b.py": USE_OTHER.replace("factory/agent", "factory/repo"),
            "factory/repo/c.py": "import json\n",
        }
        days = {"ci": 4, "agent": 1, "repo": 5}
        self.assertEqual(tf.plugin_candidates(texts, texts.__getitem__, days, is_test), ["ci"])


class Days(unittest.TestCase):
    def test_changes_count_once_a_day_under_the_name_of_today(self) -> None:
        log = (
            "@2026-12-10\ntools/ci/a.py\nfactory/ci/b.py\n@2026-12-09\ntools/ci/a.py\nREADME\n@2026-12-09\nfactory/x\n"
        )
        self.assertEqual(tf.folder_days(log, {"tools/ci/a.py": "factory/ci/a.py"}), {"ci": 2})

    def test_a_rename_chain_is_followed_and_a_loop_ends(self) -> None:
        self.assertEqual(tf.today_name("a", {"a": "b", "b": "c"}), "c")
        self.assertIn(tf.today_name("a", {"a": "b", "b": "a"}), ("a", "b"))


class Catches(unittest.TestCase):
    STEPS = [{"name": "a", "cmd": ["python3", "x.py"]}, {"name": "b", "cmd": ["python3", "y.py"]}, {"name": "c"}]
    RULINGS = [{"id": "R7", "enforcer": ["tool:y.py", "judgment"]}, {"id": "R8", "enforcer": ["check:c"]}]

    def test_a_ruling_names_a_step_by_check_or_by_its_script(self) -> None:
        self.assertEqual(tf.enforced(self.RULINGS, self.STEPS), {"b": ["R7"], "c": ["R8"]})

    def test_a_step_with_no_catch_and_no_ruling_is_a_retire_candidate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            f0 = Path(tmp)
            self.assertIsNone(tf.catch_table(f0, self.STEPS, self.RULINGS))
            (f0 / "catches.json").write_text(json.dumps({"steps": {"c": {"catches": 1}}}), encoding="utf-8")
            table = tf.catch_table(f0, self.STEPS, self.RULINGS)
        self.assertEqual(table, [("a", 0, []), ("b", 0, ["R7"]), ("c", 1, ["R8"])])
        self.assertEqual(tf.retire_candidates(table or []), ["a"])


if __name__ == "__main__":
    unittest.main()
