"""store_split settings, version and invariants: wiki/decisions/ADR-029-tables-xml-is-an-output.md"""

from __future__ import annotations

import copy
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
from hartlib.layout import tables, tables_sections  # noqa: E402
from hartlib.layout import store_plan as sp  # noqa: E402
from hartlib.layout import store_split as ss  # noqa: E402
from hartlib.layout import tables_build as tb  # noqa: E402
from schematic import jmri_xml  # noqa: E402
from store_split_fixtures import bean, doc, kinds, plan  # noqa: E402


class NewTemplate(unittest.TestCase):
    def tdoc(self) -> tables.Tables:
        root = doc(template=True)
        return tables.Tables(root=root, prolog=jmri_xml.PROLOG, epilog=jmri_xml.EPILOG)

    def test_changes_land_in_place(self) -> None:
        routes = (
            '<routes class="jmri.managers.configurexml.DefaultRouteManagerXml"><route systemName="IO1">'
            "<systemName>IO1</systemName></route></routes>"
        )
        store = doc(memories=bean("memory", "IMA", "A"), timebase_rate="4.0", extra=routes)
        p = plan(doc(), doc(), store)
        new = ss.new_template(self.tdoc(), store, ss.template_changes(p, ss.Choices())).root
        tags = [c.tag for c in tables.elements(new)]
        self.assertEqual(tags.index("timebase") + 1, tags.index("routes"))  # where the Store had it
        self.assertEqual("4.0", new.find("timebase").get("rate"))
        self.assertEqual(["IMA", "IMCURRENTTIME"], [tables.system_name(m) for m in new.find("memories")])

    def test_a_dropped_kept_item_stays_out(self) -> None:
        store = doc(memories=bean("memory", "IMA", "A"))
        p = plan(doc(), doc(), store)
        new = ss.new_template(self.tdoc(), store, ss.template_changes(p, ss.Choices(drop=frozenset({"K1"})))).root
        self.assertEqual(["IMCURRENTTIME"], [tables.system_name(m) for m in new.find("memories")])


class Verify(unittest.TestCase):
    def test_a_rebuild_that_gives_the_plan_passes(self) -> None:
        store = doc(timebase_rate="4.0")
        p = plan(doc(), doc(), store)
        self.assertEqual(
            [], ss.verify(p, ss.Choices(), doc(), doc(timebase_rate="4.0"), doc(template=True, timebase_rate="4.0"))
        )

    def test_a_change_that_did_not_land_or_one_nobody_asked_for_fails(self) -> None:
        store = doc(timebase_rate="4.0")
        p = plan(doc(), doc(), store)
        bad = ss.verify(p, ss.Choices(), doc(), doc(timebase_rate="1.0"), doc(template=True))
        self.assertTrue(any("K1" in b for b in bad), bad)
        bad = ss.verify(
            p, ss.Choices(), doc(), doc(timebase_rate="4.0", panel_x="99"), doc(template=True, timebase_rate="4.0")
        )
        self.assertTrue(any("panel" in b for b in bad), bad)


class ReadTemplate(unittest.TestCase):
    def test_an_extra_section_reads_but_a_second_known_one_stops(self) -> None:
        import tempfile

        base = tb.read_template()
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "t.xml"
            root = copy.deepcopy(base.root)
            routes = ET.SubElement(root, "routes", {"class": "jmri.managers.configurexml.DefaultRouteManagerXml"})
            jmri_xml.finish(root)
            p.write_bytes(tables.Tables(root=root, prolog=base.prolog, epilog=base.epilog).tobytes())
            tb.read_template(p)
            root.remove(routes)
            root.append(copy.deepcopy(root.find("memories")))
            jmri_xml.finish(root)
            p.write_bytes(tables.Tables(root=root, prolog=base.prolog, epilog=base.epilog).tobytes())
            with self.assertRaises(tb.TablesBuildError):
                tb.read_template(p)


def with_version(root: ET.Element, major: str, minor: str = "16") -> ET.Element:
    root = copy.deepcopy(root)
    sec = root.find("jmriversion")
    for kid in list(sec):
        sec.remove(kid)
    for tag, text in (("major", major), ("minor", minor), ("test", "0")):
        ET.SubElement(sec, tag).text = text
    jmri_xml.finish(root)
    return root


def with_threads(root: ET.Element, *names: str) -> ET.Element:
    """`root` with a LogixNG section of nameless <Thread> settings, one per name (a tag given more than once)."""
    root = copy.deepcopy(root)
    sec = ET.SubElement(
        root, "LogixNGs", {"class": "jmri.jmrit.logixng.implementation.configurexml.DefaultLogixNGManagerXml"}
    )
    for name in names:
        t = ET.SubElement(sec, "Thread")
        ET.SubElement(t, "id").text = name[0]  # a thread keeps its id when others come and go
        ET.SubElement(t, "name").text = name
    jmri_xml.finish(root)
    return root


class JmriVersion(unittest.TestCase):
    def test_a_newer_jmri_is_always_kept(self) -> None:
        """Even with no base and the repo's version changed since the deploy (a clash for any other setting)."""
        repo = with_version(doc(), "5", "16")
        store = with_version(doc(), "5", "18")
        for base in (None, with_version(doc(), "5", "14")):
            p = plan(base, repo, store, template=with_version(doc(template=True), "5", "16"))
            self.assertEqual({ss.KEPT: ["<jmriversion> <minor>"]}, kinds(p), base)
            self.assertIn("'16' -> '18'", p.by_id()["K1"].what)

    def test_the_same_jmri_gives_no_item(self) -> None:
        repo = with_version(doc(), "5", "16")
        self.assertEqual([], plan(repo, repo, with_version(doc(), "5", "16")).items)

    def test_the_template_takes_the_newer_version(self) -> None:
        template = with_version(doc(template=True), "5", "16")
        tdoc = tables.loads(ET.tostring(template))
        store = with_version(doc(), "6", "0")
        p = plan(None, with_version(doc(), "5", "16"), store, template=template)
        new = ss.new_template(tdoc, store, ss.template_changes(p, ss.Choices()), p.by_content).root
        self.assertEqual(("6", "0"), (new.findtext("jmriversion/major"), new.findtext("jmriversion/minor")))

    def test_an_older_jmri_is_named_and_the_repo_keeps_its_version(self) -> None:
        p = plan(None, with_version(doc(), "5", "16"), with_version(doc(), "5", "14"))
        [item] = p.items
        self.assertEqual(ss.DROPPED, item.kind)
        self.assertIn("older JMRI", item.note)

    def test_a_version_that_is_not_a_number_stops(self) -> None:
        with self.assertRaises(ss.SplitError):
            plan(None, doc(), with_version(doc(), "5", "16beta"))
        with self.assertRaises(ss.SplitError):
            plan(None, doc(), with_version(doc(), "5", "1\u00b2"))


class RepeatedSettings(unittest.TestCase):
    def test_adding_one_in_the_middle_shows_only_that_one(self) -> None:
        """Matched by place, the second and third would both look changed."""
        base = with_threads(doc(), "Main", "Late")
        store = with_threads(doc(), "Main", "Owner", "Late")
        p = plan(base, copy.deepcopy(base), store, template=with_threads(doc(template=True), "Main", "Late"))
        [item] = p.items
        self.assertEqual((ss.KEPT, "added"), (item.kind, item.what))
        self.assertIn("'O'", item.where)  # its id

    def test_a_tag_given_once_still_shows_a_change(self) -> None:
        p = plan(with_threads(doc(), "Main"), with_threads(doc(), "Main"), with_threads(doc(), "Renamed"))
        [item] = p.items
        self.assertIn("'Main' -> 'Renamed'", item.what)

    def test_going_from_one_to_two_keeps_the_first(self) -> None:
        """Every file keys a tag the same way, so the one the base had is not shown as deleted and added again."""
        base = with_threads(doc(), "Main")
        p = plan(base, copy.deepcopy(base), with_threads(doc(), "Main", "Owner"))
        self.assertEqual(["added"], [i.what for i in p.items])

    def test_an_edit_to_one_copy_with_an_id_is_one_change(self) -> None:
        """Threads carry an <id>, so a renamed one is matched by it: one change, not a deletion and an addition."""
        base = with_threads(doc(), "Main", "Late")
        store = copy.deepcopy(base)
        [late] = [t for t in store.iter("Thread") if t.findtext("name") == "Late"]
        late.find("name").text = "Lane"  # the same id, L
        p = plan(base, copy.deepcopy(base), store, template=with_threads(doc(template=True), "Main", "Late"))
        [item] = p.items
        self.assertEqual(ss.KEPT, item.kind)
        self.assertIn("'Late' -> 'Lane'", item.what)
        self.assertIn("'L'", item.where)

    def test_copies_without_ids_are_matched_by_content(self) -> None:
        base, store = doc(), doc()
        for root, names in ((base, ("a", "b")), (store, ("a", "x", "b"))):
            sec = root.find("blocks")
            for n in names:
                ET.SubElement(sec, "defaultspeed").text = n
        p = plan(base, copy.deepcopy(base), store)
        [item] = p.items
        self.assertEqual("added", item.what)
        self.assertIn("(x;", item.where)

    def test_a_deleted_item_the_template_lacks_stops(self) -> None:
        base = with_threads(doc(), "Main", "Late")
        p = plan(
            base,
            copy.deepcopy(base),
            with_threads(doc(), "Main"),
            template=with_threads(doc(template=True), "Main", "Late"),
        )
        tdoc = tables.loads(ET.tostring(with_threads(doc(template=True), "Main")))
        with self.assertRaises(ss.SplitError):
            ss.new_template(tdoc, doc(), ss.template_changes(p, ss.Choices()), p.by_content)

    def test_a_deleted_one_leaves_the_template_and_the_rest_stays(self) -> None:
        template = with_threads(doc(template=True), "Main", "Owner", "Late")
        tdoc = tables.loads(ET.tostring(template))
        store = with_threads(doc(), "Main", "Late")
        base = with_threads(doc(), "Main", "Owner", "Late")
        p = plan(base, copy.deepcopy(base), store, template=template)
        self.assertEqual(["deleted"], [i.what for i in p.items])
        new = ss.new_template(tdoc, store, ss.template_changes(p, ss.Choices()), p.by_content).root
        self.assertEqual(["Main", "Late"], [t.findtext("name") for t in new.iter("Thread")])
        rebuilt = with_threads(doc(), "Main", "Late")
        self.assertEqual([], ss.verify(p, ss.Choices(), base, rebuilt, new))


class Invariants(unittest.TestCase):
    """The checks plan and verify make on their own records."""

    KEY = ss.BeanKey("bean", tables_sections.LCC_TURNOUTS, "turnout", "bean", "M2T408")

    def test_a_device_draft_with_no_edits_stops(self) -> None:
        draft = sp.Draft(ss.DEVICE, self.KEY, sp.Sides(None, None, None), "userName", "merge writes nothing")
        with self.assertRaisesRegex(ss.SplitError, "device item .* has no edits"):
            sp._numbered([draft])

    def test_a_dropped_draft_with_edits_stops(self) -> None:
        edit = ss.Edit(("1", "x"), "user_name", "a", "b")
        draft = sp.Draft(ss.DROPPED, self.KEY, sp.Sides(None, None, None), "userName", "dropped", edits=(edit,))
        with self.assertRaisesRegex(ss.SplitError, "dropped item .* has 1 edit\\(s\\): only a device item merges"):
            sp._numbered([draft])

    def test_a_merged_rename_of_a_bean_the_store_lacks_is_a_verify_problem(self) -> None:
        item = ss.Item(
            "D1",
            ss.DEVICE,
            self.KEY,
            "userName",
            "merge writes",
            store=None,
            edits=(ss.Edit(("1", "x"), "user_name", "a", "b"),),
            part="userName",
        )
        p = ss.Plan([item], True, "f")
        bad = ss.verify(p, ss.Choices(merge=frozenset({"D1"})), doc(), doc(), doc(template=True))
        self.assertIn("D1 turnout M2T408: the plan merges a userName of a bean the Store lacks", bad)


if __name__ == "__main__":
    unittest.main()
