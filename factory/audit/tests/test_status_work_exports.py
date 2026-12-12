# why: work.py keeps every name other modules and tests import, after the split into work_model, work_github and work_projects
import sys
import unittest
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/status", "factory/agent")
import work  # noqa: E402
import work_github  # noqa: E402
import work_model  # noqa: E402
import work_projects  # noqa: E402

NAMES = """ARCHIVED DAYS Flow Lane Logs Project ProjectBuilder REF REPO SCHEMA STARTS_COLUMNS WHAT_CHARS
apply_lane_event apply_lane_note apply_lane_prs build build_projects eta_at first_sentence hook_blocks lane_branches
lane_cells lane_in lane_what lane_whats lanes_module lands_stopped local main main_ci nightly_ci pr_lane project_samples
pull_requests read_pages wiki_pages wiki_status""".split()


class WorkExports(unittest.TestCase):
    def test_names_import_from_work(self) -> None:
        for name in NAMES:
            self.assertTrue(hasattr(work, name), name)

    def test_moved_names_are_the_same_objects(self) -> None:
        self.assertIs(work.Lane, work_model.Lane)
        self.assertIs(work.Project, work_model.Project)
        self.assertIs(work.main_ci, work_github.main_ci)
        self.assertIs(work.ProjectBuilder, work_projects.ProjectBuilder)


if __name__ == "__main__":
    unittest.main()
