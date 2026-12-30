"""The todos in the window (TodoRow in the timeline and the backlog): what a row makes and when, its menu
and editor, and that a row stays when another todo changes."""
import gc
import itertools
import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path

from PySide6.QtCore import QMetaObject, QPoint, Qt, QUrl
from PySide6.QtGui import QGuiApplication, QTextCursor
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

from dailytodo.storage import SqliteTodoRepository
from dailytodo.ui import TodoController
from tests.search_support import pause, until

QML = Path(__file__).resolve().parent.parent / "qml"


class TodoRowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        QQuickStyle.setStyle("Basic")

    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.repo = SqliteTodoRepository(":memory:")
        self.ws = self.repo.list_workspaces()[0].id
        today = date.today()
        self.missed = self.repo.add(self.ws, today - timedelta(days=1), "missed one").id
        self.first = self.repo.add(self.ws, today, "first").id
        self.second = self.repo.add(self.ws, today, "see https://example.com now").id
        self.waiting = self.repo.add(self.ws, None, "someday").id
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
        self.win.resize(1200, 800)
        self.win.requestActivate()
        QTest.qWaitForWindowActive(self.win)
        self.assertTrue(until(lambda: self.row(self.first) and self.row(self.waiting)))
        pause(50)

    def close(self):
        self.win.close()
        self.engine.deleteLater()
        pause(1)
        self.win = self.engine = None
        gc.collect()

    # ---- helpers ----
    def items(self, root=None):
        todo = [root or self.win.contentItem()]
        while todo:
            item = todo.pop()
            todo += item.childItems()
            yield item

    def row(self, todo_id):
        return next((i for i in self.items() if i.property("todoId") == todo_id
                     and i.property("canMoveToToday") is not None), None)

    def label(self, row):
        return next(i for i in self.items(row) if i.property("laidOut") is not None and i.property("source") is not None)

    def editor(self, row):
        return next((i for i in self.items(row) if i.property("enterSubmits") is not None), None)

    def click(self, item, button=Qt.MouseButton.LeftButton):
        QTest.mouseClick(self.win, button, Qt.KeyboardModifier.NoModifier,
                         item.mapToScene(QPoint(4, int(item.height() / 2))).toPoint())
        pause(50)

    def entries(self):
        """The texts of the menu that is open."""
        overlay = next(i for i in self.items(self.win.contentItem().parentItem() or self.win.contentItem())
                       if i.property("depth") is not None and i.property("iconTint") is not None and i.isVisible())
        menu = overlay.parentItem()
        return [i.property("text") for i in menu.childItems() if i.isVisible() and i.property("iconTint") is not None]

    # ---- a row makes only what it shows ----
    def test_the_editor_is_made_when_it_is_used(self):
        row = self.row(self.first)
        self.assertIsNone(self.editor(row))
        QMetaObject.invokeMethod(row, "startEdit")
        self.assertEqual(self.editor(row).property("text"), "first")

    def test_only_a_text_with_markup_is_laid_out(self):
        self.assertFalse(self.label(self.row(self.first)).property("laidOut"))
        self.assertTrue(self.label(self.row(self.second)).property("laidOut"))

    # ---- what it shows ----
    def shown(self, label):
        return label.getText(0, label.property("length"))

    def test_a_row_that_gets_another_todo_shows_its_text(self):
        tag = self.ctl.createTag("Maths", -1)
        texts = {"plain words": "plain words", "a < b & c": "a < b & c", "a **bold** one": "a bold one",
                 "see https://a.example now": "see https://a.example now",
                 f"do !{{{tag}|Maths}} now": "do \u00a0Maths\u00a0 now"}
        label = self.label(self.row(self.first))
        for before, after in itertools.permutations(texts, 2):
            with self.subTest(before=before, after=after):
                self.repo.update_text(self.first, before)
                self.ctl._refresh()
                pause(10)
                self.repo.update_text(self.first, after)
                self.ctl._refresh()
                pause(10)
                self.assertEqual(label.property("source"), after)       # (still the same row)
                self.assertEqual(self.shown(label), texts[after])

    def test_completing_a_todo_leaves_the_others_as_they_are(self):
        self.ctl.setDoneLast(True)
        self.ctl.setDone(self.first, True)          # it goes below the one with a link in it
        pause(50)
        self.assertEqual(self.shown(self.label(self.row(self.first))), "first")
        self.assertEqual(self.shown(self.label(self.row(self.second))), "see https://example.com now")

    def test_no_link_has_a_solid_underline(self):
        tag = self.ctl.createTag("Maths", -1)
        for text in (f"do !{{{tag}|Maths}} now", "see https://a.example now"):
            with self.subTest(text):
                self.repo.update_text(self.first, text)
                self.ctl._refresh()
                pause(30)
                quick_document = self.label(self.row(self.first)).property("textDocument")  # (keeps the next alive)
                document = quick_document.textDocument()
                cursor = QTextCursor(document)
                links = 0
                for position in range(1, document.characterCount()):
                    cursor.setPosition(position)
                    links += cursor.charFormat().isAnchor()
                    self.assertFalse(cursor.charFormat().fontUnderline())
                self.assertGreater(links, 0)

    # ---- its menu ----
    def test_the_menu_of_each_kind_of_todo(self):
        always = ["Priority", "In progress"]
        for todo, moves in ((self.first, ["Move to backlog", "Move to..."]),
                            (self.missed, ["Move to today", "Move to backlog", "Move to..."])):
            with self.subTest(todo):
                row = self.row(todo)
                self.click(self.label(row), Qt.MouseButton.RightButton)
                self.assertTrue(row.property("menuOpen"))
                self.assertEqual(self.entries(), always + moves)
                QTest.keyClick(self.win, Qt.Key.Key_Escape)
                self.assertTrue(until(lambda: not row.property("menuOpen")))
        self.assertEqual(self.warnings, [])

    # ---- editing ----
    def test_enter_saves_and_escape_does_not(self):
        row = self.row(self.first)
        for key, text in ((Qt.Key.Key_Escape, "first"), (Qt.Key.Key_Return, "changed")):
            QMetaObject.invokeMethod(row, "startEdit")
            pause(50)
            self.editor(row).setProperty("text", "changed")
            QTest.keyClick(self.win, key)
            pause(20)
            self.assertFalse(row.property("editing"))
            self.assertEqual(self.label(row).property("source"), text)

    # ---- a change of one todo leaves the rows of the others alone ----
    def test_the_other_rows_stay(self):
        before = self.row(self.second)
        QMetaObject.invokeMethod(before, "startEdit")
        self.ctl.setDone(self.first, True)
        pause(20)
        self.assertEqual(self.row(self.second), before)
        self.assertTrue(before.property("editing"))

    def test_an_edit_does_not_move_on_to_another_todo(self):
        row = self.row(self.first)
        QMetaObject.invokeMethod(row, "startEdit")
        self.ctl.deleteTodo(self.first)
        pause(50)
        self.assertIsNone(self.row(self.first))
        self.assertFalse(self.row(self.second).property("editing"))
        self.assertEqual(self.warnings, [])


if __name__ == "__main__":
    unittest.main()
