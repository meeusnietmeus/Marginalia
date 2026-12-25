"""Ctrl+F in a PDF: finding the text, where it is on the page, and the search bar in the whole window."""
import os
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

from dailytodo.core.markdown import mark
from dailytodo.core.document_matches import (
    around, clean_with_places, find, fold_letters, merge_lines, pattern,
)
from dailytodo.storage import ClientState, SqliteTodoRepository
from dailytodo.storage.text_index import TextIndex, clean_text
from dailytodo.ui import TodoController
from dailytodo.ui.document_search import DocumentSearch
from tests.search_support import make_pdf, pause, until

QML = Path(__file__).resolve().parent.parent / "qml"
Key = Qt.Key
PAGES = ["Opening words\nA dopamine neuron", "nothing", "Dopamine and more dopamine\nneurodopamines",
         "The spanning\ntree of a graph", "One last dopamine"]


class MatchingTest(unittest.TestCase):
    def found(self, typed, text, whole=False):
        return [text[a:b] for a, b in find(pattern(typed, whole), fold_letters(text))]

    def test_capitals_accents_quotes_and_dashes_do_not_matter(self):
        self.assertEqual(self.found("cafe", "Un CAFÉ"), ["CAFÉ"])
        self.assertEqual(self.found("don't", "I don’t"), ["don’t"])
        self.assertEqual(self.found("a-b", "a–b"), ["a–b"])
        self.assertEqual(self.found("office", "the oﬃce"), ["oﬃce"])

    def test_what_was_typed_is_taken_literally(self):
        self.assertEqual(self.found("f(x", "f(x) f x"), ["f(x"])
        self.assertEqual(self.found("matrix  v", "a matrix value"), ["matrix v"])
        self.assertIsNone(pattern("  "))
        self.assertEqual(self.found("-", "a-b"), ["-"])

    def test_full_words(self):
        self.assertEqual(len(self.found("art", "art particle art", True)), 2)
        self.assertEqual(self.found("c++", "in c++ code", True), ["c++"])

    def test_folding_keeps_every_letter_in_place(self):
        text = "Éİﬁ’ß x"
        self.assertEqual(len(fold_letters(text)), len(text))

    def test_the_text_is_the_same_as_in_the_index_and_knows_where_it_was(self):
        raw = "  An eigen-\r\nvalue  is\r\n\x00well-known "
        text, places = clean_with_places(raw)
        self.assertEqual(text, clean_text(raw))
        self.assertEqual(text, "An eigenvalue is well-known")
        self.assertTrue(all(c == " " or raw[i] == c for c, i in zip(text, places, strict=True)))

    def test_the_words_around_a_match(self):
        text = "filler " * 30 + "needle " + "filler " * 30
        line, (a, b) = around(text, (210, 216))
        self.assertEqual(line[a:b], "needle")
        self.assertTrue(line.startswith("… filler") and line.endswith("filler …"))

    def test_boxes_of_letters_become_one_per_line(self):
        self.assertEqual(merge_lines([(10, 5, 4, 8), (15, 6, 4, 6), (2, 20, 4, 8)]), [[10, 5, 9, 8], [2, 20, 4, 8]])


class Folder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        QQuickStyle.setStyle("Basic")

    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.pdf = make_pdf(self.tmp / "book.pdf", PAGES)


class DocumentSearchTest(Folder):
    def start(self, page=1, index=None, path=None):
        search = DocumentSearch(str(path or self.pdf), index)
        self.addCleanup(search.close)
        search.open(page)
        return search

    def find(self, search, text, whole=False, page=0):
        search.run(text, whole, page)
        self.assertTrue(until(lambda: not search.searching))
        return [search.matches.place(i) for i in range(search.count)]

    def test_every_match_in_the_document(self):
        search = self.start()
        self.assertEqual(self.find(search, "dopamine"), [(1, 0), (3, 0), (3, 1), (3, 2), (5, 0)])
        self.assertEqual(self.find(search, "dopamine", whole=True), [(1, 0), (3, 0), (3, 1), (5, 0)])
        self.assertEqual(self.find(search, "zebra"), [])
        self.assertEqual((search.current, search.ticks), (-1, []))
        self.assertEqual(self.find(search, " "), [])

    def test_a_match_over_the_end_of_a_line_has_a_box_on_each(self):
        search = self.start(4)
        self.assertEqual(self.find(search, "spanning tree"), [(4, 0)])
        self.assertTrue(until(lambda: search.currentBoxes()))
        self.assertEqual(len(search.currentBoxes()), 2)

    def test_it_starts_at_the_page_that_is_showing_and_goes_around(self):
        search = self.start(3)
        self.find(search, "dopamine")
        self.assertEqual((search.current, search.currentPage), (1, 3))
        self.find(search, "opening")                     # only before it
        self.assertEqual(search.currentPage, 1)
        self.find(search, "dopamine")                    # typing on doesn't move the place it starts from
        self.assertEqual(search.currentPage, 3)
        self.find(search, "dopamine", page=5)            # scrolling does
        self.assertEqual(search.currentPage, 5)
        search.step(1)
        self.assertEqual(search.current, 0)
        search.step(-1)
        self.assertEqual(search.current, 4)

    def test_refining_goes_on_from_the_match_that_was_chosen(self):
        search = self.start()
        self.find(search, "dopamine")
        search.choose(2)
        self.find(search, "dopamine", whole=True)
        self.assertEqual(search.matches.place(search.current), (3, 1))

    def test_where_the_matches_are(self):
        search = self.start(3)
        self.find(search, "dopamine")
        self.assertTrue(until(lambda: search.marksOn(3)))
        self.assertEqual(search.marksOn(3).count("M"), 3)
        (x, y, width, height), = search.currentBoxes()
        self.assertTrue(70 < x < 76 and 125 < y < 140 and 40 < width < 70 and 5 < height < 20)
        search.step(1)
        (x2, y2, _, _), = search.currentBoxes()
        self.assertTrue(x2 > x + width and abs(y2 - y) < 5)
        self.assertEqual(search.marksOn(2), "")

    def test_full_words_are_marked_at_the_right_ones(self):
        path = make_pdf(self.tmp / "w.pdf", ["particle art party art"])
        search = self.start(path=path)
        self.find(search, "art")
        self.assertTrue(until(lambda: search.marksOn(1)))
        every = [boxes[0] for boxes in search._marks[1][1]]
        self.find(search, "art", whole=True)
        self.assertTrue(until(lambda: search.marksOn(1)))
        self.assertEqual([boxes[0] for boxes in search._marks[1][1]], [every[1], every[3]])

    def test_the_index_is_used_when_it_is_of_this_version_of_the_file(self):
        stat = os.stat(self.pdf)
        for size, expected in ((stat.st_size, 1), (stat.st_size + 1, 0)):
            path = self.tmp / f"{size}.search.db"
            index = TextIndex(path)
            index.store(index.start(str(self.pdf), stat.st_mtime, size), [(2, "", "only in the index")])
            index.close()
            search = self.start(index=path)
            self.assertEqual(len(self.find(search, "only in the index")), expected)
            self.assertEqual(len(self.find(search, "dopamine")), 0 if expected else 5)

    def test_a_file_that_changed_is_read_again(self):
        search = self.start()
        self.assertEqual(len(self.find(search, "dopamine")), 5)
        make_pdf(self.tmp / "new.pdf", ["just one dopamine here, and a longer text"])
        # (the file is let go of when there is nothing to do; the tab's own document isn't open here)
        search.close()
        os.replace(self.tmp / "new.pdf", self.pdf) if until(lambda: self.replaceable(), 3000) else None
        search.open(1)
        self.assertEqual(len(self.find(search, "dopamine")), 1)

    def replaceable(self):
        try:
            with open(self.pdf, "r+b"):
                return True
        except OSError:
            return False

    def test_a_file_that_cannot_be_read_has_no_matches(self):
        bad = self.tmp / "bad.pdf"
        bad.write_bytes(b"nothing")
        self.assertEqual(self.find(self.start(path=bad), "a"), [])
        self.assertEqual(self.find(self.start(path=self.tmp / "gone.pdf"), "a"), [])

    def test_the_list_says_the_page_and_the_words_around_it(self):
        search = self.start()
        self.find(search, "last")
        model = search.matches
        roles = {bytes(name).decode(): role for role, name in model.roleNames().items()}
        self.assertEqual(model.data(model.index(0), roles["page"]), 5)
        self.assertEqual(model.data(model.index(0), roles["line"]), mark("One last dopamine", [(4, 8)]))

    def test_closing_ends_the_thread_and_it_can_be_opened_again(self):
        search = self.start()
        self.find(search, "dopamine")
        search.close()
        self.assertEqual((search.count, search.searching), (0, False))
        search.open(1)
        self.assertEqual(len(self.find(search, "dopamine")), 5)


class SearchBarTest(Folder):
    def setUp(self):
        super().setUp()
        self.repo = SqliteTodoRepository(self.tmp / "t.db")
        self.client = ClientState(self.tmp / "client.db")
        self.ctl = TodoController(self.repo, client_state=self.client, data_dir=self.tmp)
        self.addCleanup(self.client.close)
        self.addCleanup(self.repo.close)
        self.addCleanup(self.ctl.search.stop)
        self.ctl.addResource(str(self.pdf), "Book", [])
        self.engine = QQmlApplicationEngine()
        self.warnings = []
        self.engine.warnings.connect(lambda found: self.warnings.extend(w.toString() for w in found))
        self.engine.addImportPath(str(QML))
        self.engine.setInitialProperties({"controller": self.ctl})
        self.engine.load(QUrl.fromLocalFile(str(QML / "Main.qml")))
        self.win = self.engine.rootObjects()[0]
        self.addCleanup(self.close)
        self.win.showNormal()
        self.win.resize(1200, 800)
        self.win.requestActivate()
        QTest.qWaitForWindowActive(self.win)
        self.ctl.openResourceById(self.repo.list_resources(self.ctl.currentWorkspaceId)[0].id)
        self.assertTrue(until(lambda: self.kind("PdfViewerPage") and self.kind("PdfViewerPage")[0].property("resumed")))
        self.page = self.kind("PdfViewerPage")[0]
        self.bar = self.kind("PdfSearchBar")[0]
        pause(50)

    def close(self):
        self.win.close()
        self.engine.deleteLater()
        pause(1)

    def kind(self, name):
        found, items = [], [self.win.contentItem()]
        while items:
            item = items.pop()
            items += item.childItems()
            if item.metaObject().className().startswith(name + "_QML"):
                found.append(item)
        return found

    def key(self, key, modifier=Qt.KeyboardModifier.NoModifier):
        QTest.keyClick(self.win, key, modifier)
        pause(10)

    @property
    def finder(self):
        return self.page.property("finder")

    def ask(self, text):
        self.key(Key.Key_F, Qt.KeyboardModifier.ControlModifier)
        self.assertTrue(until(lambda: self.bar.property("text") is not None and self.win.activeFocusItem().objectName() == "pdfSearchField"))
        for letter in text:
            QTest.keyClick(self.win, letter)
        self.assertTrue(until(lambda: not self.finder.searching))
        pause(200)

    def test_finds_steps_and_closes(self):
        self.ask("dopamine")
        self.assertEqual((self.finder.count, self.finder.current), (5, 0))
        for key, modifier, row in ((Key.Key_Return, Qt.KeyboardModifier.NoModifier, 1), (Key.Key_Down, Qt.KeyboardModifier.NoModifier, 2),
                                   (Key.Key_F3, Qt.KeyboardModifier.NoModifier, 3), (Key.Key_F3, Qt.KeyboardModifier.ShiftModifier, 2),
                                   (Key.Key_Up, Qt.KeyboardModifier.NoModifier, 1), (Key.Key_Return, Qt.KeyboardModifier.ShiftModifier, 0)):
            self.key(key, modifier)
            self.assertEqual(self.finder.current, row)
        self.key(Key.Key_Up)
        self.assertEqual(self.finder.current, 4)
        self.assertTrue(until(lambda: self.page.property("currentPage") == 5))
        self.assertTrue(until(lambda: len(self.boxes()) == 1))
        self.key(Key.Key_Escape)
        self.assertFalse(self.page.property("searchOpen"))
        self.assertEqual(self.finder.count, 0)
        self.assertEqual([w for w in self.warnings if "SearchBar" in w or "TypeError" in w and "of null" not in w], [])

    def boxes(self):
        value = self.page.property("currentMatchBoxes")
        return value.toVariant() if hasattr(value, "toVariant") else value

    def test_the_search_is_still_there_the_next_time(self):
        self.ask("dopamine")
        self.key(Key.Key_Escape)
        self.key(Key.Key_F, Qt.KeyboardModifier.ControlModifier)
        self.assertTrue(until(lambda: self.finder.count == 5))
        self.assertEqual(self.win.activeFocusItem().property("selectedText"), "dopamine")

    def test_full_words_and_the_list_from_the_keyboard(self):
        self.ask("dopamine")
        self.key(Key.Key_F, Qt.KeyboardModifier.AltModifier)
        self.assertTrue(until(lambda: self.finder.count == 4))
        matches = self.win.findChild(QObject, "pdfSearchList") or next(
            i for i in self.bar.findChildren(QObject) if i.objectName() == "pdfSearchList")
        self.assertEqual(matches.property("count"), 0)            # nothing is made until it is shown
        self.key(Key.Key_L, Qt.KeyboardModifier.AltModifier)
        self.assertEqual(matches.property("count"), 4)
        self.assertEqual(self.bar.property("text"), "dopamine")
        self.key(Key.Key_L, Qt.KeyboardModifier.AltModifier)
        self.assertEqual(matches.property("count"), 0)

    def test_a_match_that_is_in_view_does_not_move_the_page(self):
        self.ask("dopamine")
        self.finder.choose(1)
        pause(200)
        at = self.page.property("scroller").property("contentY")
        self.finder.choose(2)
        pause(200)
        self.assertEqual(self.page.property("scroller").property("contentY"), at)


if __name__ == "__main__":
    unittest.main()
