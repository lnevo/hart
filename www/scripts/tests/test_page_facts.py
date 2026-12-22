import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path[:0] = [
    str(p / "tools/hartlib/src") for p in Path(__file__).resolve().parents if (p / "tools/hartlib/src").is_dir()
][:1] or sys.exit(f"no tools/hartlib/src above {__file__}")
import hartlib.root  # noqa: E402

hartlib.root.use("www/scripts/tests")
import prepare_pages_support  # noqa: E402,F401  # why: puts www/scripts on the path

import page_facts  # noqa: E402
import portal_head  # noqa: E402
import provenance  # noqa: E402

PLAIN = '<html><head><title>T</title><meta name="description" content="About it"></head><body><p>x</p></body></html>'
NOINDEX = '<html><head><title>T</title><meta name="robots" content="noindex"></head><body>y</body></html>'


class FactStoreFile(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "page-facts.json"
        self.calls: list[str] = []

    def compute(self, text: str) -> list:
        self.calls.append(text)
        return [len(text)]

    def store(self, code: bytes = b"v1") -> page_facts.FactStore:
        return page_facts.FactStore(self.path, code)

    def test_a_text_is_computed_once_in_a_run_and_never_again_in_the_next(self):
        first = self.store()
        self.assertEqual((first.get("abc", self.compute), first.get("abc", self.compute)), ([3], [3]))
        first.save()
        self.assertEqual(self.store().get("abc", self.compute), [3])
        self.assertEqual(self.calls, ["abc"])

    def test_another_text_is_computed(self):
        s = self.store()
        s.get("abc", self.compute)
        s.get("abcd", self.compute)
        self.assertEqual(self.calls, ["abc", "abcd"])

    def test_edited_parser_code_drops_every_saved_fact(self):
        s = self.store()
        s.get("abc", self.compute)
        s.save()
        self.store(b"v2").get("abc", self.compute)
        self.assertEqual(self.calls, ["abc", "abc"])

    def test_a_file_that_is_missing_or_unreadable_or_malformed_is_empty(self):
        self.assertEqual(self.store().rows, {})
        for text in ("{not json", "[]", '{"code": "x", "facts": []}'):
            self.path.write_text(text, encoding="utf-8")
            self.assertEqual(self.store().rows, {}, text)

    def test_a_row_that_is_not_a_list_is_computed_again(self):
        s = self.store()
        s.get("abc", self.compute)
        s.save()
        data = json.loads(self.path.read_text(encoding="utf-8"))
        data["facts"] = dict.fromkeys(data["facts"], "junk")
        self.path.write_text(json.dumps(data), encoding="utf-8")
        self.assertEqual(self.store().get("abc", self.compute), [3])
        self.assertEqual(self.calls, ["abc", "abc"])

    def test_save_keeps_only_the_texts_this_run_used(self):
        s = self.store()
        s.get("abc", self.compute)
        s.get("old page", self.compute)
        s.save()
        again = self.store()
        again.get("abc", self.compute)
        again.save()
        self.assertEqual(len(json.loads(self.path.read_text(encoding="utf-8"))["facts"]), 1)

    def test_a_full_build_reads_no_saved_fact_but_saves_its_own(self):
        s = self.store()
        s.get("abc", self.compute)
        s.save()
        fresh = page_facts.FactStore(self.path, b"v1", reuse=False)
        fresh.get("abc", self.compute)
        self.assertEqual(self.calls, ["abc", "abc"])

    def test_no_path_means_memory_only(self):
        s = page_facts.FactStore(None, b"v1")
        s.get("abc", self.compute)
        s.save()
        self.assertEqual(self.calls, ["abc"])


class PortalFacts(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        store = page_facts.FactStore(Path(self._tmp.name) / "f.json", b"x")
        portal_head._fact_store.cache_clear()
        self.addCleanup(portal_head._fact_store.cache_clear)
        patch = mock.patch.object(portal_head, "_fact_store", lambda: store)
        patch.start()
        self.addCleanup(patch.stop)

    def test_facts_equal_the_parsers_they_stand_for(self):
        for text in (PLAIN, NOINDEX, "<p>no head</p>"):
            skipped, description, sources = portal_head._facts(text)
            self.assertEqual(skipped, provenance.skipped(text))
            self.assertEqual(description, portal_head._parse_facts(text)[1])
            self.assertEqual(sources, provenance.sources(text))

    def test_a_page_is_parsed_once_however_many_stages_ask(self):
        with mock.patch.object(provenance, "skipped", wraps=provenance.skipped) as spy:
            for _ in range(4):
                portal_head._own_description(PLAIN)
                portal_head._facts(PLAIN)
            self.assertEqual(spy.call_count, 1)
        self.assertEqual(portal_head._own_description(PLAIN), "About it")
        self.assertTrue(portal_head._facts(NOINDEX)[0])


if __name__ == "__main__":
    unittest.main()
