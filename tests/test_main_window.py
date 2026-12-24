"""The whole window (Main.qml): the library's cards, and the tags a captured video starts with."""
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QMetaObject, QObject, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

from dailytodo.storage import SqliteTodoRepository
from dailytodo.ui import TodoController

QML = Path(__file__).resolve().parent.parent / "qml"
VIDEO = "https://www.youtube.com/watch?v=abcdefghijk"


def plain(value):
    return value.toVariant() if hasattr(value, "toVariant") else value


class MainWindowTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        QQuickStyle.setStyle("Basic")

    def load(self, resources):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.repo = SqliteTodoRepository(":memory:")
        workspace = self.repo.list_workspaces()[0].id
        for i in range(resources):
            self.repo.add_resource(workspace, f"https://example.com/{i}", f"Page {i:03}", [])
        self.ctl = TodoController(self.repo, data_dir=self.tmp)
        self.engine = QQmlApplicationEngine()
        self.engine.addImportPath(str(QML))
        self.engine.setInitialProperties({"controller": self.ctl})
        self.engine.load(QUrl.fromLocalFile(str(QML / "Main.qml")))
        self.win = self.engine.rootObjects()[0]
        self.addCleanup(self.close)
        self.win.showNormal()
        self.win.resize(1100, 800)
        QTest.qWait(100)

    def close(self):
        self.win.close()
        self.engine.deleteLater()
        QTest.qWait(1)

    # ---- the library ----
    def cards(self, grid):
        return {c.property("name") for c in grid.property("contentItem").childItems()
                if c.property("resourceId") is not None and c.isVisible()}

    def test_the_library_only_makes_the_cards_near_the_view(self):
        self.load(300)
        self.ctl.setResourceSort("name")
        grid = self.win.findChild(QQuickItem, "libraryGrid")
        QTest.qWait(100)
        self.assertEqual(grid.property("count"), 300)
        first = self.cards(grid)
        self.assertIn("Page 000", first)
        self.assertLess(len(first), 40)
        self.assertEqual(grid.property("contentHeight"), 150 * 90)  # two next to each other

        grid.setProperty("contentY", 150 * 90 - grid.height())      # scrolled to the end
        QTest.qWait(100)
        last = self.cards(grid)
        self.assertIn("Page 299", last)
        self.assertNotIn("Page 000", last)
        self.assertLess(len(last), 40)

    # ---- a video captured from the browser ----
    def capture_dialog(self):
        self.ctl.capture("note", VIDEO, 5, "A video")
        QTest.qWait(50)
        return next(d for d in self.win.findChildren(QObject)
                    if d.property("documentTags") is not None and d.property("selectedTags") is not None)

    def make_document(self):
        self.tag = self.ctl.createTag("Biology", -1)
        pdf = self.tmp / "doc.pdf"
        pdf.write_bytes(b"%PDF-1.4")
        self.ctl.addResource(str(pdf), "Doc", [self.tag])
        return self.ctl.documentChoices()[0]["id"]

    def test_a_captured_video_starts_with_the_tags_of_the_open_document(self):
        self.load(0)
        self.ctl.openResourceById(self.make_document())
        QTest.qWait(100)
        dialog = self.capture_dialog()
        self.assertTrue(dialog.property("visible"))
        self.assertEqual(list(plain(dialog.property("selectedTags"))), [self.tag])
        QMetaObject.invokeMethod(dialog, "submit")
        QTest.qWait(300)
        video = next(c for c in self.ctl.resources.rows if c.uri == VIDEO)
        self.assertEqual(list(video.tag_ids), [self.tag])

    def test_tags_of_another_workspace_are_not_used(self):
        self.load(0)
        document = self.make_document()
        here = self.ctl.property("currentWorkspaceId")
        self.ctl.createWorkspace("Other", str(self.tmp / "other"))
        other = self.ctl.property("currentWorkspaceId")
        self.assertNotEqual(here, other)
        self.ctl.setWorkspace(here)
        self.ctl.openResourceById(document)
        QTest.qWait(100)
        dialog = self.capture_dialog()
        dialog.setProperty("workspaceId", other)
        self.assertEqual(list(plain(dialog.property("selectedTags"))), [])
        dialog.setProperty("workspaceId", here)
        self.assertEqual(list(plain(dialog.property("selectedTags"))), [self.tag])

    def test_without_a_document_open_there_are_no_tags(self):
        self.load(0)
        self.make_document()
        self.assertEqual(list(plain(self.capture_dialog().property("selectedTags"))), [])


if __name__ == "__main__":
    unittest.main()
