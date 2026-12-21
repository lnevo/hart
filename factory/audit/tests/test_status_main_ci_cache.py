# why: the portal builds every minute; main_ci keeps its answer 3 minutes so gh run list is not called each build
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import work_github  # noqa: E402


class MainCiCache(unittest.TestCase):
    def test_a_second_read_inside_the_ttl_makes_no_gh_call(self) -> None:
        answer = {"status": "completed", "nightly": None}
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.json"
            with mock.patch.object(work_github, "main_ci_with", return_value=answer) as read:
                first = work_github.main_ci(run=mock.Mock(), cache=path, clock=1000.0)
                second = work_github.main_ci(run=mock.Mock(), cache=path, clock=1000.0 + work_github.MAIN_CI_TTL - 1)
                self.assertEqual((first, second, read.call_count), (answer, answer, 1))
                work_github.main_ci(run=mock.Mock(), cache=path, clock=1000.0 + work_github.MAIN_CI_TTL + 1)
                self.assertEqual(read.call_count, 2)

    def test_a_failed_read_is_not_cached(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.json"
            with mock.patch.object(work_github, "main_ci_with", return_value=None) as read:
                work_github.main_ci(run=mock.Mock(), cache=path, clock=1.0)
                work_github.main_ci(run=mock.Mock(), cache=path, clock=2.0)
                self.assertEqual(read.call_count, 2)
                self.assertFalse(path.exists())

    def test_a_fake_runner_without_a_cache_path_never_touches_the_real_cache(self) -> None:
        with mock.patch.object(work_github, "main_ci_with", return_value={"x": 1}) as read:
            work_github.main_ci(run=mock.Mock())
            work_github.main_ci(run=mock.Mock())
            self.assertEqual(read.call_count, 2)


if __name__ == "__main__":
    unittest.main()
