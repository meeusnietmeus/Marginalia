"""The tab of a PDF (PdfViewerPage): the panels under it, its entries and their menu, reading mode."""
import gc
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QMetaObject, QPoint, Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

from dailytodo.storage import SqliteTodoRepository
from dailytodo.ui import TodoController
from tests.search_support import make_pdf, pause, until

QML = Path(__file__).resolve().parent.parent / "qml"


class DocumentPageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        QQuickStyle.setStyle("Basic")

    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        pdf = Path(folder.name) / "Filters.pdf"
        make_pdf(pdf, ["What a filter does", "Another page"])
        self.repo = SqliteTodoRepository(":memory:")
        self.doc = self.repo.add_resource(self.repo.list_workspaces()[0].id, str(pdf), "Filters", []).id
        self.question = self.repo.add_note(self.doc, 1, "why?", is_question=True).id
        self.answered = self.repo.add_note(self.doc, 1, "how?", is_question=True).id
        self.answer = self.repo.add_note(self.doc, 1, "like this", parent_id=self.answered).id
        self.ctl = TodoController(self.repo, data_dir=Path(folder.name))
        self.engine = QQmlApplicationEngine()
        self.warnings = []
        self.engine.warnings.connect(lambda found: self.warnings.extend(w.toString() for w in found))
        self.engine.addImportPath(str(QML))
        self.engine.setInitialProperties({"controller": self.ctl})
        self.engine.load(QUrl.fromLocalFile(str(QML / "Main.qml")))
        self.win = self.engine.rootObjects()[0]
        self.addCleanup(self.close)
        self.win.showNormal()
        self.win.resize(1300, 850)
        self.win.requestActivate()
        QTest.qWaitForWindowActive(self.win)
        self.ctl.openResourceById(self.doc)
        self.assertTrue(until(lambda: self.kind("PdfViewerPage") and self.page.property("resumed")))
        self.assertTrue(until(lambda: len(self.kind("EntryCard")) == 3))
        pause(300)                                   # the page has faded in

    def close(self):
        self.win.close()
        self.engine.deleteLater()
        pause(1)
        self.win = self.engine = None
        gc.collect()

    # ---- helpers ----
    def items(self):
        top = self.win.contentItem()
        while top.parentItem():                      # (the popups are beside the page)
            top = top.parentItem()
        todo = [top]
        while todo:
            item = todo.pop(0)
            todo += item.childItems()
            yield item

    def kind(self, name):
        return [i for i in self.items() if i.isVisible() and i.metaObject().className().startswith(name + "_QML")]

    @property
    def page(self):
        return self.kind("PdfViewerPage")[0]

    def tool(self, label):
        return next(t for t in self.kind("DocumentTool") if t.property("label").startswith(label))

    def card(self, note_id):
        return next(c for c in self.kind("EntryCard") if c.property("noteId") == note_id)

    def click(self, item, button=Qt.MouseButton.LeftButton):
        QTest.mouseClick(self.win, button, Qt.KeyboardModifier.NoModifier,
                         item.mapToScene(QPoint(int(item.width() / 2), min(14, int(item.height() / 2)))).toPoint())
        pause(250)

    def type(self, text, *keys):
        for char in text:
            QTest.keyClick(self.win, char)
        for key in keys:
            QTest.keyClick(self.win, *key) if isinstance(key, tuple) else QTest.keyClick(self.win, key)
        pause(150)

    def bodies(self):
        return [n.body for n in self.repo.list_notes(self.doc, 1)]

    # ---- the tools under the document ----
    def test_a_tool_opens_its_panel_and_closes_it_again(self):
        for label in ("Flowcharts", "Bookmarks", "Abbreviations", "Export"):
            with self.subTest(label):
                tool = self.tool(label)
                self.click(tool)
                self.assertTrue(tool.property("open"))
                self.click(tool)
                self.assertFalse(tool.property("open"))

    def test_bookmarks_opens_with_its_field_ready(self):
        self.click(self.tool("Bookmarks"))
        self.type("start", Qt.Key.Key_Return)
        self.assertEqual([(b.page, b.title) for b in self.repo.list_bookmarks(self.doc)], [(1, "start")])
        self.assertEqual(self.tool("Bookmarks").property("count"), 1)

    # ---- the entries ----
    def test_answering_and_editing_an_answer(self):
        control = Qt.KeyboardModifier.ControlModifier
        self.click(next(a for a in self.kind("NoteTextArea")))
        self.type("because", (Qt.Key.Key_Return, control))
        self.assertIn("because", self.bodies())
        QMetaObject.invokeMethod(self.card(self.answer), "edit")
        pause(150)
        self.type("so", (Qt.Key.Key_Return, control))
        self.assertTrue(any("so" in b and "like this" in b for b in self.bodies()), self.bodies())
        self.assertEqual(self.warnings, [])

    def test_the_menu_of_an_entry(self):
        def entries(card):
            self.click(card, Qt.MouseButton.RightButton)
            found = [i.property("text") for i in self.items() if i.isVisible() and i.property("iconTint") is not None]
            QTest.keyClick(self.win, Qt.Key.Key_Escape)
            pause(250)
            return found
        self.assertIn("Convert to note", entries(self.card(self.question)))
        for settled in (self.answered, self.answer):           # (nothing to convert)
            self.assertEqual(entries(self.card(settled)), ["Move to global"])

    # ---- reading mode ----
    def test_only_the_text(self):
        self.page.setProperty("readingText", True)
        self.page.setProperty("reading", True)
        def texts():
            todo = [self.page]
            while todo:
                item = todo.pop()
                todo += item.childItems()
                yield str(item.property("text"))
        self.assertTrue(until(lambda: any("What a filter does" in text for text in texts())))


if __name__ == "__main__":
    unittest.main()
