from __future__ import annotations

import contextlib
import io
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

hartlib.root.use("factory/audit")
import check_colour_literals as CCL  # noqa: E402


class Scope(unittest.TestCase):
    def test_only_the_admin_token_file_is_exempt(self) -> None:
        self.assertFalse(CCL.in_scope("www/admin/admin-tokens.css"))
        self.assertTrue(CCL.in_scope("www/admin/index.html"))
        self.assertTrue(CCL.in_scope("www/admin/admin-shell.css"))
        self.assertTrue(CCL.in_scope("www/library/x.html"))
        self.assertFalse(CCL.in_scope("www/agents/index.html"))
        self.assertFalse(CCL.in_scope("www/option/assets/tour.css"))
        self.assertTrue(CCL.in_scope("www/admin/vpn/index.html"))
        html = "<style>p { color: #abc; }</style>"
        self.assertEqual(1, CCL.count_text("www/library/x.html", html))


class Counting(unittest.TestCase):
    def test_css_values_count(self) -> None:
        self.assertEqual(
            CCL.count_css("a { color: #fff; background: rgba(0, 0, 0, .5); border: 1px solid hsl(1 2% 3%); }"), 3
        )

    def test_token_definitions_do_not_count(self) -> None:
        self.assertEqual(CCL.count_css(":root { --ink: #121a22; --shadow: 0 1px rgba(0,0,0,.1); }"), 0)

    def test_print_rules_and_comments_do_not_count(self) -> None:
        css = "/* #fff */ a { color: var(--ink); } @media print { body { background: #fff; } .x { color: #000; } } b { color: red; }"
        self.assertEqual(CCL.count_css(css), 0)

    def test_rules_after_a_print_block_count(self) -> None:
        self.assertEqual(CCL.count_css("@media print { a { color: #fff; } } b { color: #000; }"), 1)

    def test_marked_line_does_not_count(self) -> None:
        self.assertEqual(CCL.count_css("a {\n  color: #e0322b; /* colour-ok: signal lamp red */\n  fill: #111;\n}"), 1)

    def test_selectors_that_look_like_hex_do_not_count(self) -> None:
        self.assertEqual(CCL.count_css("#add, #face { margin: 0; }"), 0)

    def test_html_style_block_and_attribute(self) -> None:
        html = '<style>p { color: #abc; }</style><p style="color:#fff;margin:0">x</p><p style="--k:#fff">y</p>'
        self.assertEqual(CCL.count_text("a.html", html), 2)

    def test_html_svg_attributes_count(self) -> None:
        html = '<svg><circle fill="#fff" stroke="rgba(0,0,0,.5)"/><path fill="none" stroke="currentColor"/></svg>'
        self.assertEqual(CCL.count_text("a.html", html), 2)

    def test_marked_svg_attribute_does_not_count(self) -> None:
        self.assertEqual(CCL.count_text("a.html", '<circle fill="#e0322b"/> <!-- colour-ok: lamp -->'), 0)

    def test_svg_attributes_in_a_generator_count(self) -> None:
        self.assertEqual(
            CCL.count_text("www/scripts/build_x.py", "S = '<rect stop-color=\"#123456\" fill='#abc'/>'"), 2
        )

    def test_generator_text_counts_css_in_strings(self) -> None:
        self.assertEqual(CCL.count_text("www/scripts/build_x.py", 'S = "a { color: #fff; }"\n'), 1)


class ScratchRepo(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.git("init", "-q")
        env = {k: v for k, v in os.environ.items() if k != "CHECK_BASE"}
        for patch in (mock.patch.object(CCL, "ROOT", self.root), mock.patch.dict(os.environ, env, clear=True)):
            patch.start()
            self.addCleanup(patch.stop)

    def git(self, *args: str) -> str:
        return subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@t", *args],
            cwd=self.root,
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    def put(self, rel: str, text: str) -> None:
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        self.git("add", rel)

    def base(self) -> None:
        self.git("commit", "-q", "--allow-empty", "-m", "c")
        os.environ["CHECK_BASE"] = self.git("rev-parse", "HEAD")

    def run_main(self) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = CCL.main([])
        return rc, out.getvalue(), err.getvalue()


class Ratchet(ScratchRepo):
    def test_unchanged_passes(self) -> None:
        self.put("www/css/a.css", "a { color: #fff; }\n")
        self.base()
        self.assertEqual(self.run_main()[0], 0)

    def test_a_rise_fails_and_names_the_token_file(self) -> None:
        self.put("www/css/a.css", "a { color: #fff; }\n")
        self.base()
        self.put("www/css/a.css", "a { color: #fff; } b { color: #000; }\n")
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn("www/css/a.css: 1 -> 2", out)
        self.assertIn("www/css/ops.css", out)

    def test_new_file_with_literals_fails(self) -> None:
        self.put("www/css/a.css", "a { color: var(--ink); }\n")
        self.base()
        self.put("www/css/b.css", "b { color: #123456; }\n")
        rc, out, _ = self.run_main()
        self.assertEqual(rc, 1)
        self.assertIn("www/css/b.css: 0 -> 1", out)

    def test_fewer_literals_pass(self) -> None:
        self.put("www/css/a.css", "a { color: #fff; background: #000; }\n")
        self.base()
        self.put("www/css/a.css", "a { color: var(--ink); background: #000; }\n")
        self.assertEqual(self.run_main()[0], 0)

    def test_allow_listed_literals_pass(self) -> None:
        self.put("www/css/a.css", "a { color: var(--ink); }\n")
        self.base()
        self.put(
            "www/css/a.css",
            "a { color: var(--ink); }\n:root { --lamp: #e0322b; }\n"
            "@media print { a { color: #000; } }\nb { fill: #e0322b; /* colour-ok: lamp */ }\n",
        )
        self.put("www/scripts/share_card_recipes/x.py", 'S = "a { color: #fff; }"\n')
        self.assertEqual(self.run_main()[0], 0)

    def test_untracked_new_file_counts(self) -> None:
        self.put("www/css/a.css", "a { color: var(--ink); }\n")
        self.base()
        (self.root / "www/css/new.css").write_text("a { color: #fff; }\n")
        self.assertEqual(self.run_main()[0], 1)

    def test_no_base_stops_with_an_error(self) -> None:
        self.put("www/css/a.css", "a { color: #fff; }\n")
        self.git("commit", "-q", "-m", "c")
        rc, _, err = self.run_main()
        self.assertEqual(rc, 2)
        self.assertIn("check_colour_literals:", err)


class Step(unittest.TestCase):
    def test_the_step_runs_the_contrast_check_even_when_the_literals_fail(self) -> None:
        import check_token_contrast

        for literals, contrast, want in ((0, 0, 0), (1, 0, 1), (0, 1, 1), (1, 1, 1), (2, 0, 2)):
            with (
                self.subTest(literals=literals, contrast=contrast),
                mock.patch.object(CCL, "main", return_value=literals),
                mock.patch.object(check_token_contrast, "main", return_value=contrast) as tc,
            ):
                self.assertEqual(CCL.run_step([]), want)
                tc.assert_called_once_with([])


class RealRepo(unittest.TestCase):
    def test_ops_css_has_no_literals_outside_tokens_and_print(self) -> None:
        text = (hartlib.root.REPO_ROOT / "www/css/ops.css").read_text(encoding="utf-8")
        self.assertEqual(CCL.count_text("www/css/ops.css", text), 0)


if __name__ == "__main__":
    unittest.main()
