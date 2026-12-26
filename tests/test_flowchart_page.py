"""The flowchart editor, used the way a person does: real clicks, drags and keys on the page."""
import json
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QEvent, QMetaObject, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QGuiApplication, QMouseEvent
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

from dailytodo.storage import SqliteTodoRepository
from dailytodo.ui import TodoController

ROOT = Path(__file__).resolve().parent.parent
LEFT, RIGHT, MIDDLE = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton


def node(nid, x, y, title=None, **more):
    return {"id": nid, "type": "text", "text": f"# {title or nid.upper()}", "x": x, "y": y,
            "width": 220, "height": 48, **more}


def section(sid, x, y, w, h, **more):
    return {"id": sid, "type": "group", "label": sid.upper(), "x": x, "y": y, "width": w, "height": h, **more}


def edge(eid, a, b, **more):
    return {"id": eid, "fromNode": a, "toNode": b, **more}


class FlowchartPageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        QQuickStyle.setStyle("Basic")

    def open(self, nodes=(), edges=()):
        if edges and edges[0].get("type") == "group":        # (sections instead of arrows)
            nodes, edges = list(edges) + list(nodes), ()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ctl = TodoController(SqliteTodoRepository(":memory:"), data_dir=Path(self.tmp.name))
        self.chart = self.ctl.createFlowchart("Chart", -1)
        self.file = Path(self.ctl.resourceInfo(self.chart)["uri"])
        self.file.write_text(json.dumps({"nodes": list(nodes), "edges": list(edges)}), encoding="utf-8")
        self.engine = QQmlApplicationEngine()
        self.warnings = []
        self.engine.warnings.connect(lambda ws: self.warnings.extend(w.toString() for w in ws))
        self.engine.addImportPath(str(ROOT / "qml"))
        self.engine.setInitialProperties({"controller": self.ctl})
        self.engine.load(QUrl.fromLocalFile(str(ROOT / "tests" / "qml" / "FlowchartScene.qml")))
        self.assertTrue(self.engine.rootObjects(), self.warnings)
        self.win = self.engine.rootObjects()[0]
        self.addCleanup(self.close)
        self.page = self.win.property("page")
        self.page.setProperty("resourceId", self.chart)
        QTest.qWaitForWindowExposed(self.win)
        QTest.qWait(80)
        self.page.setProperty("zoom", 1.0)       # world = screen, moved by (100, 100)
        self.page.setProperty("panX", 100.0)
        self.page.setProperty("panY", 100.0)
        QTest.qWait(20)

    def close(self):
        self.win.close()
        self.engine.deleteLater()
        QTest.qWait(1)
        self.assertEqual(self.warnings, [])

    # ---- the hand on the mouse (world coordinates; the page is moved by 100, 100) ----
    def at(self, x, y):
        zoom = self.page.property("zoom")
        return QPoint(round(x * zoom + self.page.property("panX")), round(y * zoom + self.page.property("panY")))

    def click(self, x, y, button=LEFT, mods=Qt.KeyboardModifier.NoModifier):
        QTest.mouseMove(self.win, self.at(x, y))
        QTest.qWait(20)
        QTest.mouseClick(self.win, button, mods, self.at(x, y))
        QTest.qWait(30)

    def double_click(self, x, y):
        p = self.at(x, y)
        QTest.mouseMove(self.win, p)
        QTest.mouseDClick(self.win, LEFT, Qt.KeyboardModifier.NoModifier, p)
        QTest.qWait(400)

    def drag(self, x0, y0, x1, y1, button=LEFT, drop=True):
        a, b = self.at(x0, y0), self.at(x1, y1)
        QTest.mouseMove(self.win, a)
        QTest.qWait(20)
        QTest.mousePress(self.win, button, Qt.KeyboardModifier.NoModifier, a)
        for k in range(1, 13):
            QTest.mouseMove(self.win, a + (b - a) * (k / 12))
            QTest.qWait(8)
        if drop:
            self.drop(x1, y1, button)

    def drop(self, x, y, button=LEFT):
        QTest.mouseRelease(self.win, button, Qt.KeyboardModifier.NoModifier, self.at(x, y))
        QTest.qWait(30)

    def type(self, text):
        for c in text:
            QTest.keyClick(self.win, c)
        QTest.qWait(10)

    def key(self, key, mods=Qt.KeyboardModifier.NoModifier):
        QTest.keyClick(self.win, key, mods)
        QTest.qWait(20)

    def saved(self):
        QTest.qWait(700)                         # (it is written a moment after the last change)
        data = json.loads(self.file.read_text(encoding="utf-8"))
        self.sections = [n for n in data["nodes"] if n["type"] == "group"]
        return {n["id"]: n for n in data["nodes"] if n["type"] == "text"}, data["edges"]

    def titled(self, nodes, title):
        found = [n for n in nodes.values() if n["text"] == f"# {title}"]
        self.assertEqual(len(found), 1, (title, nodes))
        return found[0]

    # ---- typing ----
    def test_double_click_and_type(self):
        self.open()
        self.double_click(300, 200)
        self.type("hello")
        self.key(Qt.Key.Key_Return)
        nodes, _ = self.saved()
        self.titled(nodes, "hello")
        self.key(Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
        self.assertEqual(self.page.property("nodeCount"), 0)

    def test_a_new_node_left_empty_goes_away(self):
        self.open([node("a", 0, 0)])
        self.double_click(300, 300)
        self.assertEqual(self.page.property("nodeCount"), 2)
        self.click(500, 500)
        self.assertEqual(self.page.property("nodeCount"), 1)
        self.assertEqual(self.page.property("undoStack").toVariant(), [])

    def test_double_click_a_node_renames_it(self):
        self.open([node("a", 0, 0)])
        self.double_click(100, 24)
        self.type("new name")
        self.click(500, 400)                     # a click elsewhere ends it
        self.assertEqual(self.page.property("editingNode"), "")
        nodes, _ = self.saved()
        self.assertEqual(nodes["a"]["text"], "# new name")

    def test_a_note_is_one_text(self):
        self.open([node("n", 0, 0, note=True)])
        self.double_click(100, 20)
        self.key(Qt.Key.Key_A, Qt.KeyboardModifier.ControlModifier)
        self.type("just text")
        self.key(Qt.Key.Key_Escape)
        nodes, _ = self.saved()
        self.assertEqual(nodes["n"]["text"], "just text")

    def test_tab_adds_a_connected_node(self):
        self.open([node("a", 0, 0)])
        self.click(100, 24)
        self.key(Qt.Key.Key_Tab)
        self.type("b")
        self.key(Qt.Key.Key_Tab)
        self.type("c")
        self.key(Qt.Key.Key_Return)
        nodes, edges = self.saved()
        b, c = self.titled(nodes, "b"), self.titled(nodes, "c")
        self.assertEqual([(e["fromNode"], e["toNode"]) for e in edges], [("a", b["id"]), (b["id"], c["id"])])
        self.assertLess(b["x"], c["x"])

    # ---- lists ----
    def test_add_items_to_a_list(self):
        self.open([node("a", 0, 0), node("b", 0, 0)], [edge("e", "a", "b", list=True)])
        self.click(100, 24)
        self.click(70, 48 + 12 + 48 + 6 + 14)    # "Add item", under the list
        self.type("two")
        self.key(Qt.Key.Key_Return)
        self.type("three")
        self.key(Qt.Key.Key_Return)
        self.key(Qt.Key.Key_Return)              # an empty item: done
        nodes, edges = self.saved()
        two, three = self.titled(nodes, "two"), self.titled(nodes, "three")
        self.assertEqual([(e["toNode"], e["list"]) for e in edges],
                         [("b", True), (two["id"], True), (three["id"], True)])
        self.assertEqual([nodes["b"]["y"], two["y"], three["y"]], [60, 120, 180])

    def test_drag_an_item_to_another_place_and_out_of_its_list(self):
        self.open([node(i, 0, 0) for i in "abc"],
                  [edge("e", "a", "b", list=True), edge("f", "a", "c", list=True)])
        self.drag(120, 84, 120, 150)
        nodes, edges = self.saved()
        self.assertEqual([e["toNode"] for e in edges], ["c", "b"])
        self.assertLess(nodes["c"]["y"], nodes["b"]["y"])
        self.drag(120, 84, 620, 300)
        nodes, edges = self.saved()
        self.assertEqual({e["toNode"]: e.get("list", False) for e in edges}, {"c": False, "b": True})
        self.assertGreater(nodes["c"]["x"], 400)

    def test_drop_a_node_on_a_list(self):
        self.open([node("a", 0, 0), node("b", 0, 0), node("c", 500, 0)], [edge("e", "a", "b", list=True)])
        self.drag(600, 24, 120, 126)
        nodes, edges = self.saved()
        self.assertEqual([(e["fromNode"], e["toNode"], e["list"]) for e in edges],
                         [("a", "b", True), ("a", "c", True)])
        self.assertEqual((nodes["c"]["x"], nodes["c"]["y"]), (40, 120))

    # ---- arrows ----
    def test_an_arrow_keeps_its_sides_when_its_nodes_move(self):
        self.open([node("a", 0, 0), node("b", 400, 0)], [edge("e", "a", "b")])
        self.drag(500, 24, 180, 400)             # from the right of a to under it
        nodes, edges = self.saved()
        self.assertGreater(nodes["b"]["y"], 300)
        self.assertEqual((edges[0]["fromSide"], edges[0]["toSide"]), ("right", "left"))

    def test_draw_an_arrow_from_a_dot(self):
        self.open([node("a", 0, 0), node("b", 400, 300)])
        for start in (107, 113):                 # the half of the dot in the card, and the one outside
            self.drag(start, 48 + (start - 110), 480, 320)
            _, edges = self.saved()
            self.assertEqual([(e["fromNode"], e["toNode"], e["fromSide"]) for e in edges], [("a", "b", "bottom")])
            self.key(Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)

    def test_drop_an_arrow_on_the_grid_for_a_new_node(self):
        self.open([node("a", 0, 0)])
        self.drag(220, 24, 420, 200)
        self.type("made")
        self.key(Qt.Key.Key_Return)
        nodes, edges = self.saved()
        made = self.titled(nodes, "made")
        self.assertAlmostEqual(made["x"], 420, delta=2)
        self.assertEqual((edges[0]["fromSide"], edges[0]["toSide"]), ("right", "left"))

    def test_click_a_dot_for_a_connected_node(self):
        self.open([node("a", 0, 0)])
        self.click(220, 24)
        QTest.qWait(350)
        self.type("next")
        self.key(Qt.Key.Key_Return)
        nodes, edges = self.saved()
        self.assertEqual(edges[0]["toNode"], self.titled(nodes, "next")["id"])

    def test_drag_an_end_of_an_arrow_to_another_node(self):
        self.open([node("a", 0, 0), node("b", 400, 0), node("c", 400, 300)],
                  [edge("e", "a", "b", label="so")])
        self.click(310, 24)
        self.assertEqual(self.page.property("selectedEdge"), "e")
        self.drag(396, 24, 480, 320)
        _, edges = self.saved()
        self.assertEqual([(e["id"], e["fromNode"], e["toNode"], e["label"]) for e in edges], [("e", "a", "c", "so")])

    def test_label_an_arrow(self):
        self.open([node("a", 0, 0), node("b", 400, 0)], [edge("e", "a", "b")])
        self.double_click(310, 24)
        self.type("why")
        self.key(Qt.Key.Key_Return)
        _, edges = self.saved()
        self.assertEqual(edges[0]["label"], "why")

    def test_kinds_of_arrows(self):
        self.open([node("a", 0, 0), node("b", 400, 0), node("c", 400, 300)], [edge("e", "a", "b")])
        self.page.setProperty("arrowKind", "relation")
        self.drag(110, 51, 480, 320)
        _, edges = self.saved()
        self.assertEqual([e.get("kind") for e in edges], [None, "relation"])

    # ---- sections ----
    def test_a_section_takes_its_nodes_along(self):
        self.open([node("a", 60, 100), node("b", 600, 100)], [section("s", 0, 20, 400, 300)])
        self.drag(300, 38, 340, 238)
        nodes, _ = self.saved()
        s = self.sections[0]
        self.assertGreater(s["y"], 180)
        self.assertEqual((nodes["a"]["x"] - s["x"], nodes["a"]["y"] - s["y"]), (60, 80))
        self.assertEqual((nodes["b"]["x"], nodes["b"]["y"]), (600, 100))
        self.key(Qt.Key.Key_Delete)              # the section goes, its nodes stay
        nodes, _ = self.saved()
        self.assertEqual((sorted(nodes), self.sections), (["a", "b"], []))

    def test_resize_a_section(self):
        self.open([node("a", 60, 100)], [section("s", 0, 20, 400, 300)])
        self.drag(400, 320, 500, 380)
        self.drag(0, 180, -50, 180)
        nodes, _ = self.saved()
        s = self.sections[0]
        self.assertEqual([s[k] for k in ("x", "y", "width", "height")], [-50, 20, 550, 360])
        self.assertEqual(nodes["a"]["x"], 60)

    def test_draw_a_section_and_name_it(self):
        self.open([node("a", 60, 100)])
        self.assertTrue(QMetaObject.invokeMethod(self.page, "toggleDrawSection"))
        QTest.qWait(30)
        self.drag(20, 40, 420, 340)
        self.type("part one")
        self.key(Qt.Key.Key_Return)
        nodes, _ = self.saved()
        s = self.sections[0]
        self.assertEqual((s["label"], s["x"], s["y"], s["width"], s["height"]), ("part one", 20, 40, 400, 300))
        self.assertEqual(nodes["a"]["x"], 60)
        self.double_click(120, 58)               # its title
        self.type("one")
        self.click(600, 500)
        self.saved()
        self.assertEqual(self.sections[0]["label"], "one")

    def test_ctrl_g_puts_the_selection_in_a_section(self):
        self.open([node("a", 60, 100), node("b", 60, 200), node("c", 600, 100)])
        self.drag(40, 80, 300, 260)
        self.key(Qt.Key.Key_G, Qt.KeyboardModifier.ControlModifier)
        self.key(Qt.Key.Key_Escape)
        self.saved()
        s = self.sections[0]
        self.assertEqual([s[k] for k in ("x", "y", "width", "height")], [36, 40, 268, 232])

    def test_the_inside_of_a_section_is_still_the_grid(self):
        self.open([], [section("s", 0, 0, 600, 400)])
        self.double_click(300, 200)
        self.type("inside")
        self.key(Qt.Key.Key_Return)
        nodes, _ = self.saved()
        self.titled(nodes, "inside")

    # ---- the rest ----
    def test_click_the_attached_document_to_open_it(self):
        self.open([node("a", 0, 0)])
        pdf = Path(self.tmp.name) / "doc.pdf"
        pdf.write_bytes(b"%PDF-1.4")
        self.ctl.addResource(str(pdf), "Doc", [])
        self.ctl.setAttachment(self.chart, self.ctl.documentChoices()[0]["id"])
        chip = self.win.findChild(QQuickItem, "documentChip")
        opened = []
        self.ctl.pdfRequested.connect(lambda *a: opened.append(a))
        QTest.qWait(50)
        QTest.mouseClick(self.win, LEFT, Qt.KeyboardModifier.NoModifier,
                         chip.mapToScene(QPointF(chip.width() / 2, chip.height() / 2)).toPoint())
        QTest.qWait(30)
        self.assertEqual(len(opened), 1)

    def test_rename_the_chart(self):
        self.open([node("a", 0, 0)])
        QTest.mouseClick(self.win, LEFT, Qt.KeyboardModifier.NoModifier, QPoint(50, 30))
        QTest.qWait(30)
        self.type("My map")
        self.key(Qt.Key.Key_Return)
        self.assertEqual(self.ctl.resourceInfo(self.chart)["name"], "My map")
        self.assertEqual(self.page.property("title"), "My map")

    def test_right_click_opens_a_menu_and_right_drag_moves_the_view(self):
        self.open([node("a", 0, 0)])
        self.click(100, 24, RIGHT)
        QTest.qWait(200)
        self.assertTrue(self.page.property("menuOpen"))
        self.assertEqual(self.page.property("selectedNode"), "a")
        self.key(Qt.Key.Key_Escape)
        QTest.qWait(200)
        self.assertFalse(self.page.property("menuOpen"))
        self.drag(100, 24, 200, 124, RIGHT)
        QTest.qWait(150)
        self.assertFalse(self.page.property("menuOpen"))
        self.assertGreater(self.page.property("panX"), 180)

    def test_shift_and_the_left_button_move_the_view(self):
        self.open([node("a", 60, 100), node("b", 600, 100)], [section("s", 0, 20, 400, 300)])
        before = self.saved()
        home = self.page.property("panX"), self.page.property("panY")
        shift, none = Qt.KeyboardModifier.ShiftModifier, Qt.KeyboardModifier.NoModifier

        def send(kind, at, buttons, mods):
            button = LEFT if kind != QEvent.Type.MouseMove else Qt.MouseButton.NoButton
            QGuiApplication.sendEvent(self.win, QMouseEvent(kind, QPointF(at), QPointF(at), button, buttons, mods))
            QTest.qWait(8)

        # from the grid, a node, a section's title, a section's edge, a dot of a node
        for x, y in ((500, 400), (160, 124), (300, 38), (400, 200), (600, 124)):
            for let_go in (False, True):
                self.page.setProperty("panX", home[0])
                self.page.setProperty("panY", home[1])
                view = home
                a = self.at(x, y)
                QTest.mouseMove(self.win, a)
                QTest.qWait(20)
                send(QEvent.Type.MouseButtonPress, a, LEFT, shift)
                for k in range(1, 13):
                    send(QEvent.Type.MouseMove, a + QPoint(5 * k, -4 * k), LEFT, none if let_go and k > 8 else shift)
                self.assertTrue(self.page.property("panning"), (x, y, let_go))
                send(QEvent.Type.MouseButtonRelease, a + QPoint(60, -48), Qt.MouseButton.NoButton, shift)
                self.assertFalse(self.page.property("panning"))
                with self.subTest(start=(x, y), let_go=let_go):
                    self.assertAlmostEqual(self.page.property("panX") - view[0], 60, delta=12)
                    self.assertAlmostEqual(self.page.property("panY") - view[1], -48, delta=12)
                    self.assertEqual(self.page.property("selectionCount"), 0)
        self.assertEqual(self.saved(), before)
        self.click(160, 124)                     # a click with Shift still adds to the selection
        self.click(700, 124, mods=shift)
        self.assertEqual(self.page.property("selectionCount"), 2)

    def test_select_with_a_box_and_delete(self):
        self.open([node("a", 0, 0), node("b", 0, 100), node("c", 500, 400)])
        self.drag(-40, -30, 300, 200)
        self.assertEqual(self.page.property("selectionCount"), 2)
        self.key(Qt.Key.Key_Delete)
        nodes, _ = self.saved()
        self.assertEqual(list(nodes), ["c"])

    def test_the_floating_bar_does_not_let_clicks_through(self):
        self.open([node("a", 300, 200)])
        self.click(400, 224)
        self.click(360, 164)                     # on, or just beside, a button of the bar
        self.assertNotEqual(self.page.property("selectionCount"), 0)


if __name__ == "__main__":
    unittest.main()
