"""The text inside documents: its index, the helper process that fills it, and searching in it."""
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

from PySide6.QtGui import QGuiApplication

from dailytodo.core.markdown import mark
from dailytodo.core.text_match import parse_query
from dailytodo.storage import SqliteTodoRepository
from dailytodo.storage.text_index import TextIndex, clean_text
from dailytodo.text_worker import TextIndexer
from dailytodo.ui import TodoController
from tests.search_support import make_pdf, until


class Folder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)


class TextIndexTest(Folder):
    def setUp(self):
        super().setUp()
        self.index = TextIndex(self.tmp / "t.search.db")
        self.addCleanup(lambda: self.index.close())
        self.add("a.pdf", ["The spanning tree of a graph", "A tree that is spanning", "Nothing"])
        self.add("b.pdf", ["Café society"])

    def add(self, path, texts, stamp=(1.0, 1)):
        self.index.store(self.index.start(path, *stamp), [(i, "", t) for i, t in enumerate(texts, 1)])

    def pages(self, typed, paths=("a.pdf", "b.pdf"), **options):
        return [(h.path, h.page) for h in self.index.search(parse_query(typed), paths, **options).hits]

    def test_words_standing_together_come_first(self):
        self.assertEqual(self.pages("spanning tree"), [("a.pdf", 1), ("a.pdf", 2)])
        self.assertEqual(self.pages('"spanning tree"'), [("a.pdf", 1)])

    def test_accents_parts_full_words_and_typos(self):
        self.assertEqual(self.pages("cafe"), [("b.pdf", 1)])
        self.assertEqual(self.pages("grap"), [("a.pdf", 1)])
        self.assertEqual(self.pages("grap", whole_word=True), [])
        self.assertEqual(self.pages("sociyet"), [])
        self.assertEqual(self.pages("soceity", near=True), [("b.pdf", 1)])

    def test_only_the_documents_asked_for(self):
        self.assertEqual(self.pages("tree", ["b.pdf"]), [])

    def test_reading_again_replaces_and_forgetting_removes(self):
        self.add("a.pdf", ["Something else"], (2.0, 1))
        self.assertEqual(self.pages("tree"), [])
        self.assertEqual(self.pages("something"), [("a.pdf", 1)])
        self.index.forget(["a.pdf"])
        self.assertEqual(self.pages("something"), [])

    def test_what_has_to_be_read(self):
        files = {"a.pdf": (1.0, 1), "b.pdf": (9.0, 1), "new.pdf": (1.0, 1)}
        self.assertEqual(self.index.stale(files), ["b.pdf", "new.pdf"])
        for _ in range(2):                          # started twice, never finished: left alone
            self.index.start("new.pdf", 1.0, 1)
        self.assertEqual(self.index.stale(files), ["b.pdf"])

    def test_a_damaged_file_is_made_again(self):
        path = self.tmp / "bad.db"
        path.write_bytes(b"this is not a database" * 100)
        index = TextIndex(path)
        self.assertEqual(index.stale({"a": (1.0, 1)}), ["a"])
        index.close()

    def test_words_split_at_the_end_of_a_line(self):
        self.assertEqual(clean_text("an eigen-\r\nvalue  is\nwell-known"), "an eigenvalue is well-known")


class HelperProcessTest(Folder):
    def test_reads_documents_and_goes_on_after_a_bad_one(self):
        pdf = make_pdf(self.tmp / "a.pdf", ["Dopamine neurons", "Reward prediction"])
        bad = self.tmp / "bad.pdf"
        bad.write_bytes(b"%PDF-1.4 nothing")
        chart = self.tmp / "c.canvas"
        chart.write_text(json.dumps({"nodes": [
            {"id": "n1", "type": "text", "text": "# First\nabout widgets", "x": 0, "y": 0, "width": 9, "height": 9}],
            "edges": []}), encoding="utf-8")
        done, seen = threading.Event(), []

        def progress(at, total):
            seen.append((at, total))
            if at == total:
                done.set()

        indexer = TextIndexer(self.tmp / "t.search.db", progress)
        paths = [str(bad), str(pdf), str(chart), str(self.tmp / "missing.pdf")]
        indexer.sync(paths)
        self.assertTrue(done.wait(30))
        indexer.stop()
        self.assertEqual(seen[0], (0, 3))
        index = TextIndex(self.tmp / "t.search.db")
        self.addCleanup(index.close)
        found = index.search(parse_query("prediction"), paths).hits
        self.assertEqual([(h.path, h.page) for h in found], [(str(pdf), 2)])
        self.assertEqual([h.anchor for h in index.search(parse_query("widgets"), paths).hits], ["n1"])


class SearchControllerTest(Folder):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def setUp(self):
        super().setUp()
        self.repo = SqliteTodoRepository(self.tmp / "t.db")
        self.addCleanup(lambda: self.repo.close())
        self.ctl = TodoController(self.repo, data_dir=self.tmp, text_index=self.tmp / "t.search.db")
        self.search = self.ctl.search
        self.addCleanup(self.search.stop)

    def add(self, uri, name):
        self.ctl.addResource(str(uri), name, [])
        return next(r.id for r in self.repo.list_resources(self.ctl.currentWorkspaceId) if r.name == name)

    def find(self, text, name="all", media="", whole=False):
        self.search.run(text, name, media, whole)
        asked = self.search._request
        self.assertTrue(until(lambda: self.search._latest and self.search._latest.request.number == asked.number))
        return self.search.results.rows

    def test_finds_what_is_in_the_open_workspace_and_what_changed_since(self):
        here = self.add("https://a.example/x", "Alpha")
        self.repo.add_note(here, 3, "needle in a haystack")
        self.search.opened()
        self.assertEqual([(r.kind, r.resource, r.place) for r in self.find("needle")], [("note", "Alpha", "Page 3")])
        self.assertIn(mark("needle", [(0, 6)]), self.search.results.rows[0].text)
        self.repo.add_note(here, 4, "another needle")
        self.search.opened()
        self.assertEqual(len(self.find("needle")), 2)
        self.ctl.createWorkspace("Other", str(self.tmp / "other"))
        self.search.opened()
        self.assertEqual(len(self.find("needle")), 0)

    def test_text_in_documents_is_found_and_leads_to_the_words_on_the_page(self):
        rid = self.add(make_pdf(self.tmp / "a.pdf", ["First page", "A dopamine neuron"]), "Book")
        self.search.opened()
        self.assertTrue(until(lambda: self.search._reading[1] == 1 and self.search.documentsLeft == 0, 30000))
        rows = self.find("dopamine", "documents")
        self.assertEqual([(r.kind, r.place) for r in rows], [("text", "Page 2")])
        opened, located = [], []
        self.ctl.pdfRequested.connect(lambda *args: opened.append(args))
        self.search.located.connect(lambda *args: located.append(args))
        self.assertTrue(self.search.choose(rows[0].key))
        self.assertEqual(len(opened), 1)
        self.assertTrue(until(lambda: located))
        self.assertEqual(located[0][:2], (rid, 2))
        (x, y, width, height), = located[0][2]
        self.assertTrue(72 < x < 110 and 120 < y < 150 and 40 < width < 70 and 5 < height < 25, located)

    def test_before_typing_it_offers_what_was_open_last(self):
        for i in range(12):
            self.add(f"https://a.example/{i}", f"Page {i}")
        self.search.opened()
        rows = self.find("")
        self.assertEqual({r.kind for r in rows}, {"resource"})
        self.assertEqual(len(rows), 8)

    def test_more_results_come_when_asked_for(self):
        rid = self.add("https://a.example/x", "Alpha")
        for i in range(150):
            self.repo.add_note(rid, i + 1, f"needle {i}")
        self.search.opened()
        self.assertEqual(len(self.find("needle")), 60)
        self.assertEqual(self.search.counts["notes"], 150)
        self.search.loadMore()
        self.assertTrue(until(lambda: len(self.search.results.rows) == 150))

    def test_thousands_of_notes_are_searched_quickly(self):
        rid = self.add("https://a.example/x", "Alpha")
        self.repo._conn.executemany(
            "INSERT INTO notes (resource_id, page, body, is_question, created_at, updated_at) VALUES (?, 1, ?, 0, ?, ?)",
            [(rid, f"note {i} on matrix{i % 700} and kernel{i % 900}", "2026-01-01", "2026-01-01") for i in range(8000)])
        self.repo._conn.commit()
        self.search.opened()
        self.find("matrix")
        start = time.perf_counter()
        self.search._searcher.answer(self.search._request)
        self.assertLess(time.perf_counter() - start, 0.5)     # (some 15 ms; a slow machine may take longer)


if __name__ == "__main__":
    unittest.main()
