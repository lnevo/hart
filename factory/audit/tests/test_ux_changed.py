"""make ready's UX ratchet on changed www/ pages (docs/pipeline-map/checks-and-remote.md)."""

from __future__ import annotations

import contextlib
import io
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("factory/agent", "factory/audit")
import ready  # noqa: E402
import ux_changed  # noqa: E402

AREAS = ux_changed.card_areas()
PROSE = "The Neville Island crew page says who works the yard, which trains they run and where each one goes. " * 5
GOOD = (
    '<!doctype html><html lang="en"><head><meta name="viewport" content="width=device-width"></head><body>'
    f'<main><h1>Crew</h1><p>{PROSE}</p><img src="a/ck1_cab.jpg" alt="The CK1 crew at the cab">'
    '<a href="../maps/index.html#yard">map</a></main></body></html>'
)
MAPS = '<html><body><h2 id="yard">Yard</h2></body></html>'


def tree(head: dict[str, str], base: dict[str, str]) -> ux_changed.Show:
    return lambda commit, path: (head if commit == "HEAD" else base).get(path)


def run(head: dict[str, str], base: dict[str, str], changed: list[str]) -> tuple[list[str], list[str]]:
    return ux_changed.check(
        changed,
        "base",
        ux_changed.Sources(
            tree(head, base), lambda: sorted(p for p in head if p.endswith(".html")), disk=lambda f: None
        ),
        AREAS,
    )


class Faults(unittest.TestCase):
    def faults(self, html: str, others: dict[str, str | None] | None = None) -> dict[str, list[str]]:
        files: dict[str, str | None] = {"www/maps/index.html": MAPS, **(others or {})}
        return ux_changed.faults("www/crew/index.html", html, files.get, AREAS)

    def test_a_good_page_has_none(self) -> None:
        self.assertEqual({k: [] for k in ux_changed.AREAS}, self.faults(GOOD))

    def test_alt_text_that_tells_nothing_fails(self) -> None:
        got = self.faults(GOOD.replace('alt="The CK1 crew at the cab"', 'alt="photo"'))["links"]
        self.assertEqual(["alt generic 'photo' on ck1_cab.jpg"], got)
        self.assertIn("alt file name", self.faults(GOOD.replace("The CK1 crew at the cab", "ck1_cab"))["links"][0])
        self.assertEqual(
            [],
            self.faults(GOOD.replace("<img", '<img role="presentation"').replace("The CK1 crew at the cab", ""))[
                "links"
            ],
        )

    def test_a_link_to_a_missing_page_or_id_fails(self) -> None:
        self.assertEqual(
            ["broken link ../maps/index.html#yard"], self.faults(GOOD, {"www/maps/index.html": None})["navigation"]
        )
        self.assertEqual(["no id for ../maps/index.html#nvl"], self.faults(GOOD.replace("#yard", "#nvl"))["navigation"])

    def test_four_h2s_need_a_jump_list_and_three_do_not(self) -> None:
        three = GOOD.replace("</main>", "<h2>A</h2><h2>B</h2><h2>C</h2></main>")
        self.assertEqual([], self.faults(three)["navigation"])
        four = three.replace("</main>", "<h2>D</h2></main>")
        self.assertEqual(["4 h2s and no jump list"], self.faults(four)["navigation"])
        jump = '<nav aria-label="On this page"><a href="#a">A</a><a href="#b">B</a></nav>'
        with_jump = (
            four.replace("<main>", "<main>" + jump).replace("<h2>A", '<h2 id="a">A').replace("<h2>B", '<h2 id="b">B')
        )
        self.assertEqual([], self.faults(with_jump)["navigation"])

    def test_a_page_must_say_what_it_is_before_its_first_section(self) -> None:
        short = GOOD.replace(f"<p>{PROSE}</p>", "<h2>Crew</h2><p>" + PROSE + "</p>")
        self.assertIn("0 characters of prose before the first h2", self.faults(short)["clarity"])
        # why: 40 characters, the ux-3 line: a short sentence that names the page passes
        opener = "<p>" + "Guides for crews and visitors to a yard." + "</p>"
        self.assertEqual([], self.faults(short.replace("<h2>", opener + "<h2>", 1))["clarity"])
        label = short.replace("<h2>", "<p>Pipeline map.</p><h2>", 1)
        self.assertIn("13 characters of prose before the first h2", self.faults(label)["clarity"])

    def test_two_h1s_and_no_lang_fail_consistency(self) -> None:
        bad = GOOD.replace(' lang="en"', "").replace("<h1>Crew</h1>", "<h1>Crew</h1><h1>Again</h1>")
        self.assertEqual(["lang", "2 h1 without JS"], self.faults(bad)["consistency"])


class Ratchet(unittest.TestCase):
    PAGE = "www/crew/index.html"

    def test_a_changed_admin_asset_does_not_list_pages(self) -> None:
        page = GOOD.replace("<head>", '<head><link rel="stylesheet" href="../admin/a.css">')
        head = {self.PAGE: page, "www/maps/index.html": MAPS, "www/admin/a.css": "h1{}"}
        self.assertEqual(([], []), run(head, head, ["www/admin/a.css"]))

    def test_the_ratchet_measures_public_pages_and_not_the_private_admin_site(self) -> None:
        h2s = "".join(f"<h2>S{i}</h2>" for i in range(5))
        bad = GOOD.replace(f"<p>{PROSE}</p>", h2s + f"<p>{PROSE}</p>").replace("<h1>Crew</h1>", "<h1>A</h1><h1>B</h1>")
        for page, exempt in (
            ("www/admin/x.html", True),
            ("www/agents/index.html", True),
            ("www/option/index.html", True),
            ("www/library/x.html", False),
            ("www/remote/x.html", False),
        ):
            failures, _ = run({page: bad, "www/maps/index.html": MAPS}, {}, [page])
            if exempt:
                self.assertEqual([], failures, page)
            else:
                text = " ".join(failures)
                for fault in ("5 h2s and no jump list", "0 characters of prose before the first h2", "2 h1 without JS"):
                    self.assertIn(fault, text, page)

    def test_a_changed_page_that_gets_worse_fails(self) -> None:
        worse = GOOD.replace('alt="The CK1 crew at the cab"', 'alt="image"')
        failures, _ = run(
            {self.PAGE: worse, "www/maps/index.html": MAPS}, {self.PAGE: GOOD, "www/maps/index.html": MAPS}, [self.PAGE]
        )
        self.assertEqual(["www/crew/index.html: links 0 -> 1 faults: alt generic 'image' on ck1_cab.jpg"], failures)

    def test_the_same_or_fewer_faults_pass(self) -> None:
        worse = GOOD.replace('alt="The CK1 crew at the cab"', 'alt="image"')
        files = {self.PAGE: worse, "www/maps/index.html": MAPS}
        self.assertEqual([], run(files, files, [self.PAGE])[0])
        self.assertEqual([], run({**files, self.PAGE: GOOD}, files, [self.PAGE])[0])

    def test_a_new_page_must_pass_the_thresholds(self) -> None:
        failures, _ = run({self.PAGE: GOOD.replace(' lang="en"', ""), "www/maps/index.html": MAPS}, {}, [self.PAGE])
        self.assertEqual(["www/crew/index.html: new page, consistency: lang"], failures)
        self.assertEqual([], run({self.PAGE: GOOD, "www/maps/index.html": MAPS}, {}, [self.PAGE])[0])

    def test_a_moved_page_is_compared_with_its_old_path(self) -> None:
        old, new = "www/crew.html", "www/guide/crew.html"
        bad = GOOD.replace(' lang="en"', "").replace("../maps/index.html#yard", "#top")
        head, base = {new: bad}, {old: bad}
        got = ux_changed.check(
            [new], "base", ux_changed.Sources(tree(head, base), list, lambda f: None), AREAS, renamed={new: old}
        )
        self.assertEqual([], got[0])
        self.assertIn("new page, consistency: lang", run(head, base, [new])[0][0])

    def test_name_status_maps_renames_and_keeps_other_paths(self) -> None:
        tokens = ["M", "www/a.html", "R087", "www/b.html", "www/x/b.html", "C100", "www/c.css", "www/d.css", "D", "e"]
        changed, renamed = ux_changed.name_status(tokens)
        self.assertEqual(["www/a.html", "www/x/b.html", "www/d.css", "e"], changed)
        self.assertEqual({"www/x/b.html": "www/b.html"}, renamed)

    def test_main_reads_renames_from_git(self) -> None:
        calls: list[tuple[str, ...]] = []

        def lines(*args: str) -> list[str]:
            calls.append(args)
            return ["R100", "www/crew.html", "www/guide/crew.html"] if args[0] == "diff" else []

        shown = {("base", "www/crew.html"): GOOD.replace(' lang="en"', "")}
        shown[("HEAD", "www/guide/crew.html")] = shown[("base", "www/crew.html")]
        with (
            mock.patch.object(ux_changed, "git_lines", side_effect=lines),
            mock.patch.object(ux_changed, "git_show", side_effect=lambda c, p: shown.get((c, p))),
            contextlib.redirect_stdout(io.StringIO()),
        ):
            self.assertEqual(0, ux_changed.main(["--base", "base"]))
        self.assertIn(("diff", "--name-status", "-M", "base", "HEAD"), calls)

    def test_a_changed_stylesheet_names_the_pages_that_load_it(self) -> None:
        page = GOOD.replace("<head>", '<head><link rel="stylesheet" href="../css/crew.css">')
        head = {self.PAGE: page, "www/maps/index.html": MAPS, "www/css/crew.css": "h1{}"}
        failures, notes = run(head, head, ["www/css/crew.css"])
        self.assertEqual([], failures)
        self.assertIn('make ux-measure PAGES="/crew/"', notes[0])


class Skip(unittest.TestCase):
    def test_a_link_to_a_file_the_build_writes_is_not_broken(self) -> None:
        page = GOOD.replace("../maps/index.html#yard", "../library/pipeline-map.html")
        disk = {"www/library/pipeline-map.html": "<html></html>"}.get
        sources = ux_changed.Sources(tree({"www/crew/index.html": page}, {}), list, disk)
        got = ux_changed.check(["www/crew/index.html"], "b", sources, AREAS)
        self.assertEqual([], got[0])

    def test_a_branch_with_no_www_change_skips_in_milliseconds(self) -> None:
        out = io.StringIO()
        start = time.perf_counter()
        with (
            mock.patch.object(ux_changed, "git_lines", side_effect=AssertionError("no git with paths given")),
            contextlib.redirect_stdout(out),
        ):
            self.assertEqual(0, ux_changed.main(["--base", "x", "factory/agent/ready.py", "wiki/home.md"]))
        self.assertLess(time.perf_counter() - start, 0.05)
        self.assertIn("skipped", out.getvalue())

    def test_make_ready_runs_the_check_only_when_www_changed(self) -> None:
        step = ready.UX_CHANGED
        self.assertEqual("www/", step.only_if_changed)
        with mock.patch.object(ready.subprocess, "run", side_effect=AssertionError("ran")):
            self.assertEqual([], ready.run_steps(Path("."), [step], {"factory/agent/ready.py"}, lambda _: None))


if __name__ == "__main__":
    unittest.main()
