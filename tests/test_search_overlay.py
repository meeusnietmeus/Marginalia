"""The search overlay in the whole window: when Space opens it, its keys, and where results lead."""
import gc
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from PySide6.QtCore import QMetaObject, QObject, QPoint, Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

from dailytodo.storage import ClientState, SqliteTodoRepository
from dailytodo.ui import TodoController
from tests.search_support import make_pdf, pause, until

QML = Path(__file__).resolve().parent.parent / "qml"
VIDEO = "https://www.youtube.com/watch?v=abcdefghijk"
Key = Qt.Key


class SearchOverlayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        QQuickStyle.setStyle("Basic")

    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.repo = SqliteTodoRepository(self.tmp / "t.db")
        self.client = ClientState(self.tmp / "client.db")
        self.ctl = TodoController(self.repo, client_state=self.client, data_dir=self.tmp,
                                  text_index=self.tmp / "t.search.db")
        self.addCleanup(self.client.close)
        self.addCleanup(self.repo.close)
        self.addCleanup(self.ctl.search.stop)
        self.pdf = self.add(make_pdf(self.tmp / "book.pdf", ["Opening words", "Middle page", "A dopamine neuron"]), "Book")
        self.mark = self.repo.add_highlight(self.pdf, 2, "marked passage", [[72, 130, 60, 14]]).id
        self.note = self.repo.add_note(self.pdf, 2, "remember the hippocampus", highlight_id=self.mark).id
        self.repo.add_note(self.pdf, 1, "a cortex note")
        self.repo.add_note(self.pdf, 3, "a cortex question?", is_question=True)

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
        pause(50)
        self.popup = self.win.findChild(QObject, "searchPopup")
        self.field = self.win.findChild(QQuickItem, "searchField")
        self.list = self.win.findChild(QQuickItem, "searchResults")

    def close(self):
        self.win.close()
        self.engine.deleteLater()
        pause(1)
        # PySide knows its objects by their address: what is left of this window would be taken for
        # an object of the next one.
        self.win = self.engine = self.popup = self.field = self.list = None
        gc.collect()

    # ---- helpers ----
    def add(self, uri, name):
        self.ctl.addResource(str(uri), name, [])
        return next(r.id for r in self.repo.list_resources(self.ctl.currentWorkspaceId) if r.name == name)

    def key(self, key, modifier=Qt.KeyboardModifier.NoModifier):
        QTest.keyClick(self.win, key, modifier)
        pause(10)

    def showing(self):
        return bool(self.popup.property("visible"))

    def space(self):
        self.key(Key.Key_Space)
        return self.showing()

    def escape(self):
        self.key(Key.Key_Escape)
        self.assertTrue(until(lambda: not self.showing()))

    def ask(self, text):
        """Type it in the open overlay and wait for the answer."""
        for letter in text:
            QTest.keyClick(self.win, letter)
        self.answered(text)

    def answered(self, text):
        search = self.ctl.search
        self.assertTrue(until(lambda: search._latest and search._latest.request == search._request
                              and search.answeredText == text), text)
        pause(10)

    def rows(self):
        return self.ctl.search.results.rows

    def kind(self, name, visible=False):
        """Everything of a type: the objects of the window, and what lists and loaders made."""
        found, items = list(self.win.findChildren(QObject)), [self.win.contentItem()]
        while items:
            item = items.pop()
            items += item.childItems()
            found.append(item)
        return [o for o in dict.fromkeys(found) if o.metaObject().className().startswith(name + "_QML")
                and (not visible or o.isVisible())]

    def open(self, resource, page=0):
        self.ctl.openResourceAtPage(resource, page)
        pause(150)

    def give_focus(self, item, reason=Qt.FocusReason.OtherFocusReason):
        item.forceActiveFocus(reason)
        self.assertEqual(self.win.activeFocusItem(), item)

    # ---- the navbar ----
    def test_the_pages_are_in_the_order_of_the_navbar(self):
        def items(item):
            for child in item.childItems():
                yield child
                yield from items(child)
        buttons = {b.property("text"): b for b in items(self.win.contentItem())
                   if b.property("text") in ("Overview", "Resource graph", "Open questions") and b.property("compact")}
        self.assertEqual(sorted(buttons, key=lambda t: buttons[t].x()), ["Overview", "Resource graph", "Open questions"])
        for text, view in (("Open questions", "questions"), ("Resource graph", "graph"), ("Overview", "overview")):
            button = buttons[text]
            QTest.mouseClick(self.win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
                             button.mapToScene(button.boundingRect().center()).toPoint())
            pause(200)
            graph = [i for i in items(self.win.contentItem()) if i.objectName() == "graphBoard" and i.isVisible()]
            self.assertEqual((self.win.property("currentView"), len(graph)), (view, int(view == "graph")))

    # ---- where Space opens it ----
    def test_on_every_page(self):
        for view in ("overview", "questions", "graph"):
            with self.subTest(view):
                self.win.setProperty("currentView", view)
                pause(150)
                self.assertTrue(self.space())
                self.assertEqual(self.field.property("text"), "")
                self.assertTrue(self.field.hasActiveFocus())
                self.escape()

    def test_on_every_kind_of_tab(self):
        chart = self.tmp / "chart.canvas"
        chart.write_text('{"nodes": [], "edges": []}', encoding="utf-8")
        for name, uri in (("Video", VIDEO), ("Web", "https://a.example/x"), ("Chart", chart), ("Book", None)):
            with self.subTest(name):
                self.open(self.add(uri, name) if uri else self.pdf)
                self.assertEqual(self.win.property("currentView"), "tab" if name != "Web" else self.win.property("currentView"))
                self.assertTrue(self.space())
                self.escape()

    def test_in_the_reading_mode_of_a_pdf(self):
        self.open(self.pdf)
        page = self.kind("PdfViewerPage")[0]
        self.assertTrue(until(lambda: page.property("hasDocument") and page.property("resumed")))
        self.key(Key.Key_R)
        self.assertTrue(page.property("reading"))
        self.assertTrue(self.space())
        self.escape()
        self.assertTrue(page.property("reading"))            # Esc only closed the search
        self.key(Key.Key_Escape)
        self.assertFalse(page.property("reading"))

    # ---- where it doesn't ----
    def test_not_while_typing(self):
        self.win.setProperty("currentView", "graph")         # (with a field to find a resource in)
        pause(300)
        fields = [f for f in self.kind("AppTextField", visible=True) if f is not self.field
                  and f.property("cursorPosition") is not None and f.property("readOnly") is False
                  and f.isEnabled()]
        self.assertGreater(len(fields), 0)
        for field in fields:
            field.setProperty("text", "")
            self.give_focus(field)
            self.assertFalse(self.space())
            self.assertEqual(field.property("text"), " ")
            field.setProperty("text", "")

    def test_not_while_writing_a_note(self):
        self.open(self.pdf)
        page = self.kind("PdfViewerPage")[0]
        until(lambda: page.property("resumed"))
        self.key(Key.Key_N)
        pause(50)
        editor = self.win.activeFocusItem()
        self.assertIsNotNone(editor.property("cursorPosition"))
        self.assertFalse(self.space())
        self.assertEqual(editor.property("text"), " ")

    def test_not_under_a_dialog(self):
        QMetaObject.invokeMethod(self.kind("AppHeader")[0], "createWorkspaceRequested")
        dialog = self.kind("NewWorkspaceDialog")[0]
        self.assertTrue(until(lambda: dialog.property("opened")))
        self.win.contentItem().forceActiveFocus()            # not even with the keyboard elsewhere
        self.assertFalse(self.space())
        self.key(Key.Key_Escape)
        self.assertTrue(until(lambda: not dialog.property("visible")))
        self.assertTrue(self.space())

    def test_not_under_a_menu(self):
        gear = self.gear()
        QTest.mouseClick(self.win, Qt.MouseButton.LeftButton,
                         pos=gear.mapToScene(gear.boundingRect().center()).toPoint())
        menus = lambda: [m for m in self.kind("AppMenu") if m.property("visible")]  # noqa: E731
        self.assertTrue(until(menus))
        self.assertFalse(self.space())
        self.assertTrue(until(lambda: not menus()) or (self.key(Key.Key_Escape) or until(lambda: not menus())))

    def gear(self):
        button, = [b for b in self.kind("IconButton", visible=True) if b.property("enabled")]
        self.pressed = []
        button.clicked.connect(lambda: self.pressed.append(1))
        return button

    def test_a_button_reached_with_tab_is_pressed(self):
        self.give_focus(self.gear(), Qt.FocusReason.TabFocusReason)
        self.assertFalse(self.space())
        self.assertEqual(self.pressed, [1])

    def test_a_button_that_was_clicked_does_not_keep_space(self):
        self.give_focus(self.gear(), Qt.FocusReason.MouseFocusReason)
        self.assertTrue(self.space())
        self.assertEqual(self.pressed, [])

    # ---- closing ----
    def test_closing_gives_the_keyboard_back(self):
        button = self.gear()
        self.give_focus(button, Qt.FocusReason.MouseFocusReason)
        self.space()
        self.escape()
        self.assertEqual(self.win.activeFocusItem(), button)
        self.space()
        pause(200)
        QTest.mouseClick(self.win, Qt.MouseButton.LeftButton, pos=QPoint(30, 600))
        self.assertTrue(until(lambda: not self.showing()))
        self.assertEqual(self.win.activeFocusItem(), button)

    def test_a_click_on_the_bar_does_not_close_it(self):
        self.space()
        pause(200)
        middle = self.field.mapToScene(self.field.boundingRect().center()).toPoint()
        QTest.mouseClick(self.win, Qt.MouseButton.LeftButton, pos=middle)
        pause(150)
        self.assertTrue(self.showing())

    def test_space_held_down_does_not_type_spaces(self):
        self.space()
        self.key(Key.Key_Space)
        self.assertEqual(self.field.property("text"), "")
        self.ask("a b")                                     # but one between words does

    # ---- the keys ----
    def test_arrows_choose(self):
        self.space()
        self.ask("cortex")
        self.assertEqual(self.list.property("count"), 2)
        self.assertEqual(self.list.property("currentIndex"), 0)
        self.key(Key.Key_Down)
        self.assertEqual(self.list.property("currentIndex"), 1)
        self.key(Key.Key_Down)
        self.assertEqual(self.list.property("currentIndex"), 1)
        self.key(Key.Key_Up)
        self.assertEqual(self.list.property("currentIndex"), 0)

    def test_tab_goes_through_the_filters_and_alt_flips_the_switches(self):
        overlay = self.kind("SearchOverlay")[0]
        self.space()
        self.ask("cortex")
        self.key(Key.Key_Tab)
        self.answered("cortex")
        self.assertEqual((overlay.property("filter"), [r.kind for r in self.rows()]), ("notes", ["note"]))
        self.key(Key.Key_Tab)
        self.answered("cortex")
        self.assertEqual([r.kind for r in self.rows()], ["question"])
        self.key(Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
        self.key(Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
        self.key(Key.Key_Backtab, Qt.KeyboardModifier.ShiftModifier)
        self.assertEqual(overlay.property("filter"), "todos")
        self.key(Key.Key_Tab)
        self.key(Key.Key_W, Qt.KeyboardModifier.AltModifier)
        self.answered("cortex")
        self.assertEqual((overlay.property("media"), len(self.rows())), ("watch", 0))
        self.key(Key.Key_R, Qt.KeyboardModifier.AltModifier)
        self.answered("cortex")
        self.assertEqual(len(self.rows()), 2)
        self.key(Key.Key_F, Qt.KeyboardModifier.AltModifier)
        self.assertTrue(overlay.property("wholeWord"))
        self.assertEqual(self.field.property("text"), "cortex")
        self.assertTrue(self.field.hasActiveFocus())

    def test_enter_right_after_typing_waits_for_the_answer(self):
        self.space()
        for letter in "hippocampus":
            QTest.keyClick(self.win, letter)
        QTest.keyClick(self.win, Key.Key_Return)
        self.assertTrue(until(lambda: self.win.property("currentView") == "tab"))

    # ---- where results lead ----
    def go(self, text, filters=0):
        self.space()
        self.ask(text)
        for _ in range(filters):
            self.key(Key.Key_Tab)
        self.answered(text)
        self.assertGreater(len(self.rows()), 0)
        self.key(Key.Key_Return)
        self.assertTrue(until(lambda: not self.showing()))

    def test_a_note_opens_its_page_with_the_note_and_its_passage_marked(self):
        self.go("hippocampus", 1)
        page = self.kind("PdfViewerPage")[0]
        self.assertTrue(until(lambda: page.property("currentPage") == 2 and page.property("markedNote") == self.note))
        self.assertEqual(page.property("glowHighlight"), self.mark)

    def test_a_highlight_opens_at_the_highlight(self):
        self.open(self.pdf)                                 # its tab is open already, on another page
        self.go("marked passage", 3)
        page = self.kind("PdfViewerPage")[0]
        self.assertTrue(until(lambda: page.property("currentPage") == 2 and page.property("glowHighlight") == self.mark))

    def test_text_in_a_document_opens_with_the_words_lit_up(self):
        self.space()
        self.assertTrue(until(lambda: self.ctl.search._reading[1] and not self.ctl.search.documentsLeft, 30000))
        self.escape()
        self.go("dopamine")
        page = self.kind("PdfViewerPage")[0]
        self.assertTrue(until(lambda: page.property("foundPage") == 3))
        self.assertEqual(page.property("currentPage"), 3)

    def test_a_moment_in_a_video(self):
        video = self.add(VIDEO, "Talk")
        self.repo.add_note(video, 75, "the synapse moment")
        moments = []
        self.ctl.videoRequested.connect(lambda *args: moments.append(args))
        self.go("synapse")
        self.assertTrue(until(lambda: moments))
        self.assertIn(75, moments[0])
        self.assertTrue(until(lambda: self.kind("VideoPage") and self.kind("VideoPage")[0].property("markedTime") == 75))

    def test_a_node_of_a_flowchart(self):
        chart = self.tmp / "chart.canvas"
        chart.write_text(json.dumps({"nodes": [
            {"id": f"n{i}", "type": "text", "text": f"# Step {'abcdefgh'[i]}\nabout {w}", "x": i * 500, "y": 0,
             "width": 220, "height": 48} for i, w in enumerate(["cells", "axons", "synapses", "glia"])],
            "edges": []}), encoding="utf-8")
        self.add(chart, "Chart")
        self.space()
        self.assertTrue(until(lambda: self.ctl.search._reading[1] and not self.ctl.search.documentsLeft, 30000))
        self.escape()
        self.go("axons")
        self.assertTrue(until(lambda: self.kind("FlowchartPage") and self.kind("FlowchartPage")[0].property("loaded")))
        page = self.kind("FlowchartPage")[0]
        self.assertTrue(until(lambda: page.property("selectedNode") == "n1"))

    def test_a_todo_is_shown_on_the_overview(self):
        self.ctl.addTodo(date.today().isoformat(), "Buy chalk")
        self.win.setProperty("currentView", "graph")
        shown = []
        self.ctl.search.todoChosen.connect(shown.append)
        self.go("chalk")
        self.assertTrue(until(lambda: self.win.property("currentView") == "overview" and shown))
        place = self.ctl.todoPlace(shown[0])
        self.assertIn(place["list"], ("timeline", "backlog"))

    def test_after_opening_a_result_the_search_is_still_there(self):
        self.go("hippocampus", 1)
        pause(300)
        overlay = self.kind("SearchOverlay")[0]
        self.assertTrue(self.space())
        self.assertEqual((self.field.property("text"), self.field.property("selectedText"), overlay.property("filter")),
                         ("hippocampus", "hippocampus", "notes"))
        self.ask("b")                                       # typed over it: a new search
        self.assertEqual(overlay.property("filter"), "all")
        self.escape()
        self.space()                                        # closed without opening anything: empty
        self.assertEqual(self.field.property("text"), "")

    # ---- the rest ----
    def test_the_search_page_is_gone(self):
        self.assertEqual(self.kind("SearchPage"), [])
        texts = {o.property("text") for o in self.kind("NavTab") + self.kind("AppHeader")[0].findChildren(QObject)}
        self.assertNotIn("Search", texts)

    def test_no_warnings(self):
        self.space()
        self.ask("cortex")
        self.escape()
        self.assertEqual([w for w in self.warnings if "Search" in w or "FoundMark" in w], [])


if __name__ == "__main__":
    unittest.main()
