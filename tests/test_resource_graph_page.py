"""The resource graph's page, used the way a person does: real clicks, drags and hovering."""
import unittest
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QGuiApplication, QWheelEvent
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QQuickItem
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

from dailytodo.storage import SqliteTodoRepository
from dailytodo.ui import TodoController

ROOT = Path(__file__).resolve().parent.parent
LEFT, RIGHT, MIDDLE = Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton
NONE = Qt.KeyboardModifier.NoModifier


class ResourceGraphPageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        QQuickStyle.setStyle("Basic")

    def setUp(self):
        """Maths > Algebra > Linear with 50 resources in it, 2 in Maths itself, 3 in Thesis; the
        first of Linear is linked with two in Thesis."""
        self.repo = SqliteTodoRepository(":memory:")
        ws = self.repo.list_workspaces()[0].id
        self.maths = self.repo.create_tag(ws, "Maths").id
        self.algebra = self.repo.create_tag(ws, "Algebra", self.maths).id
        self.linear = self.repo.create_tag(ws, "Linear", self.algebra).id
        self.thesis = self.repo.create_tag(ws, "Thesis").id

        def add(name, tag):
            return self.repo.add_resource(ws, f"https://{name.replace(' ', '')}.example", name, [tag]).id

        self.docs = [add(f"Doc {i:02}", self.linear) for i in range(50)]
        self.calculus = [add(f"Calculus {i}", self.maths) for i in range(2)]
        self.chapters = [add(f"Chapter {i}", self.thesis) for i in range(3)]
        for target in self.chapters[:2]:
            self.repo.add_note(self.docs[0], None, f"see @{{{target}|x}}")
        self.repo.set_resource_status(self.chapters[0], "opened")
        self.repo.set_resource_status(self.chapters[1], "finished")
        self.ctl = TodoController(self.repo)
        self.opened = []
        self.ctl.openResourceById = self.opened.append
        self.graph = self.ctl.resourceGraph
        self.engine = QQmlApplicationEngine()
        self.warnings = []
        self.engine.warnings.connect(lambda ws: self.warnings.extend(w.toString() for w in ws))
        self.engine.addImportPath(str(ROOT / "qml"))
        self.engine.setInitialProperties({"controller": self.ctl})
        self.engine.load(QUrl.fromLocalFile(str(ROOT / "tests" / "qml" / "ResourceGraphScene.qml")))
        self.assertTrue(self.engine.rootObjects(), self.warnings)
        self.win = self.engine.rootObjects()[0]
        self.addCleanup(self.close)
        self.page = self.win.property("page")
        QTest.qWaitForWindowExposed(self.win)
        self.until(lambda: self.graph.built and self.page.property("settled"))
        self.started_with = self.shown()
        self.graph.toggle(self.maths)            # (the tests look at what is in the cards)
        self.graph.toggle(self.thesis)
        QTest.qWait(50)

    def close(self):
        self.win.close()
        self.engine.deleteLater()
        QTest.qWait(1)
        self.ctl.search.stop()
        self.repo.close()
        self.assertEqual(self.warnings, [])

    # ---- helpers ----
    def until(self, done, ms=3000):
        for _ in range(ms // 10):
            if done():
                return
            QTest.qWait(10)
        self.fail("it never happened")

    def row(self, key):
        return next((r for r in self.graph.rows.rows if r.key == key), None)

    def shown(self):
        return {r.key for r in self.graph.rows.rows}

    def view(self):
        return tuple(self.page.property(p) for p in ("panX", "panY", "zoom"))

    def at(self, key, dx=80):
        r = self.row(key) or next(c for c in self.graph.cards.rows if c.key == key)
        x, y, zoom = self.view()
        return QPoint(round((r.x + dx) * zoom + x), round((r.y + 16) * zoom + y))

    def click(self, point, button=LEFT):
        QTest.mouseMove(self.win, point)
        QTest.qWait(20)
        QTest.mouseClick(self.win, button, NONE, point)
        QTest.qWait(30)

    def drag(self, start, by, button):
        QTest.mouseMove(self.win, start)
        QTest.mousePress(self.win, button, NONE, start)
        for k in range(1, 9):
            QTest.mouseMove(self.win, start + by * (k / 8))
            QTest.qWait(5)
        QTest.mouseRelease(self.win, button, NONE, start + by)
        QTest.qWait(20)

    def landed(self):
        """Wait for the view to finish flying somewhere."""
        last = [None]

        def still():
            now, before = self.view(), last[0]
            last[0] = now
            return now == before
        QTest.qWait(60)
        self.until(still)

    def lit(self):
        rows = self.page.property("litRows")
        return set(rows.toVariant() if hasattr(rows, "toVariant") else rows)

    # ---- moving around ----
    def test_any_button_drags_the_view_and_opens_nothing(self):
        for button in (MIDDLE, LEFT, RIGHT):
            x, y, zoom = self.view()
            self.drag(self.at(f"r{self.chapters[0]}"), QPoint(80, 40), button)
            moved = self.view()
            self.assertAlmostEqual(moved[0] - x, 80, delta=12)  # (less the way it took to be a drag)
            self.assertAlmostEqual(moved[1] - y, 40, delta=12)
            self.assertEqual(moved[2], zoom)
        self.assertEqual((self.opened, self.win.property("menuFor")), ([], -1))

    def test_scrolling_zooms_around_the_pointer(self):
        spot = self.at(f"r{self.chapters[0]}")
        x, y, zoom = self.view()
        board = ((spot.x() - x) / zoom, (spot.y() - y) / zoom)
        event = QWheelEvent(QPointF(spot), QPointF(spot), QPoint(), QPoint(0, -240), Qt.MouseButton.NoButton, NONE,
                            Qt.ScrollPhase.NoScrollPhase, False)
        QGuiApplication.sendEvent(self.win, event)
        QTest.qWait(20)
        x, y, after = self.view()
        self.assertLess(after, zoom)
        self.assertAlmostEqual((spot.x() - x) / after, board[0], places=3)
        self.assertAlmostEqual((spot.y() - y) / after, board[1], places=3)

    # ---- tags ----
    def test_the_page_opens_with_just_the_top_tags(self):
        self.assertEqual(self.started_with, set())
        self.assertEqual([c.name for c in self.graph.cards.rows if c.count], ["Maths", "Thesis"])

    def test_sub_tags_start_folded_and_a_click_unfolds_them(self):
        self.assertIn(f"t{self.algebra}", self.shown())
        self.assertNotIn(f"t{self.linear}", self.shown())
        self.click(self.at(f"t{self.algebra}"))
        self.assertIn(f"t{self.linear}", self.shown())
        self.click(self.at(f"t{self.linear}"))
        self.assertIn(f"r{self.docs[-1]}", self.shown())
        self.assertNotIn(f"r{self.docs[0]}", self.shown())
        self.click(self.at(f"m{self.linear}"))
        self.assertIn(f"r{self.docs[0]}", self.shown())
        QTest.qWait(300)
        self.click(self.at(f"t{self.maths}"))  # the card's title folds all of it
        self.assertFalse([r for r in self.graph.rows.rows if r.card == self.maths])

    def test_the_tag_list_starts_with_the_top_tags_and_unfolds(self):
        tags = self.page.findChild(QQuickItem, "graphTagList")
        self.assertEqual(tags.property("count"), 2)  # Maths, Thesis
        corner = tags.mapToScene(QPointF(0, 0)).toPoint()
        self.click(corner + QPoint(12, 15))  # the arrow before Maths
        self.assertEqual(tags.property("count"), 3)  # and Algebra; not Linear yet
        self.assertEqual(self.page.property("focusTag"), -2)
        self.click(corner + QPoint(80, 15))  # its name: picks it
        self.assertEqual(self.page.property("focusTag"), self.maths)
        self.click(corner + QPoint(80, 15))
        self.assertEqual(self.page.property("focusTag"), -2)

    def test_show_tag_unfolds_the_way_to_it(self):
        self.page.showTag(self.linear)
        self.landed()
        self.assertEqual(self.page.property("focusTag"), self.linear)
        self.assertIn(f"r{self.docs[-1]}", self.shown())
        self.assertEqual(self.page.findChild(QQuickItem, "graphTagList").property("count"), 4)
        spot = self.at(f"t{self.linear}")
        self.assertTrue(0 < spot.x() < self.win.width() and 0 < spot.y() < self.win.height())

    # ---- resources and their links ----
    def test_a_click_opens_and_a_right_click_asks_for_the_menu(self):
        spot = self.at(f"r{self.chapters[2]}")
        self.click(spot)
        self.assertEqual(self.opened, [self.chapters[2]])
        self.click(spot, RIGHT)
        self.assertEqual((self.opened, self.win.property("menuFor")), ([self.chapters[2]], self.chapters[2]))

    def test_hovering_lights_up_the_links_of_a_row(self):
        chapter = f"r{self.chapters[0]}"
        QTest.mouseMove(self.win, self.at(chapter))
        QTest.qWait(30)
        self.assertEqual(self.page.property("hoverKey"), chapter)
        self.assertEqual(self.lit(), {chapter, f"t{self.algebra}"})  # the folded tag stands for Doc 00
        QTest.mouseMove(self.win, self.at(f"r{self.chapters[2]}"))
        QTest.qWait(30)
        self.assertEqual(self.lit(), set())  # not linked with anything
        for tag in (self.thesis, self.algebra):  # only a resource lights up links, a tag doesn't
            QTest.mouseMove(self.win, self.at(f"t{tag}"))
            QTest.qWait(30)
            self.assertEqual((self.page.property("hoverKey"), self.lit()), (f"t{tag}", set()))

    def rows_named(self, name):
        def walk(item):
            for child in item.childItems():
                if child.property("key") == name:
                    yield child
                yield from walk(child)
        return next(walk(self.page))

    def test_the_hovered_resource_stands_out_from_the_ones_it_is_linked_with(self):
        first, second = f"r{self.chapters[0]}", f"r{self.chapters[1]}"
        self.graph.reveal([self.docs[0]])
        QTest.qWait(300)
        QTest.mouseMove(self.win, self.at(first))
        doc = f"r{self.docs[0]}"
        self.until(lambda: self.lit() == {first, doc})
        self.assertEqual([self.rows_named(k).property("strong") for k in (first, doc, second)], [True, False, False])
        self.assertTrue(self.rows_named(doc).property("lit"))

    def test_the_sort_button_changes_the_order_and_folds_nothing(self):
        def order():
            return [r.id for r in self.graph.rows.rows if r.type == "resource" and r.card == self.thesis]
        a, b, c = self.chapters
        self.assertEqual(order(), [c, b, a])         # the newest first
        card = next(x for x in self.graph.cards.rows if x.tag == self.thesis)
        margin = 40 + 26 + 12
        spot = self.at(card.key, dx=card.width - margin)
        tip = self.page.findChild(QObject, "sortTip")
        for expected, says in (([a, b, c], "oldest first"), ([a, b, c], "A to Z"), ([c, b, a], "newest first")):
            self.click(spot)
            self.assertEqual(order(), expected)
            self.until(lambda: tip.property("opened"))
            self.assertIn(says, tip.property("text").split("\n")[0])
        self.graph.cycleSort(self.thesis)
        self.graph.setAllOpen(False)
        self.graph.toggle(self.thesis)               # it is remembered while it is folded
        self.assertEqual(order(), [a, b, c])

    def test_a_flowchart_that_is_attached_shows_so_at_once(self):
        ws = self.ctl.currentWorkspaceId
        paper = self.repo.add_resource(ws, "C:/nope/paper.pdf", "Paper", [self.thesis]).id
        near = self.repo.add_resource(ws, "C:/nope/a.canvas", "Near", [self.thesis]).id
        far = self.repo.add_resource(ws, "C:/nope/b.canvas", "Far", [self.maths]).id
        self.ctl._refresh_resources()
        for chart in (near, far):
            self.ctl.setAttachment(chart, paper)
        self.until(lambda: (r := self.row(f"r{near}")) and r.nested)
        self.until(lambda: self.graph.belongs)
        self.assertNotEqual(self.page.property("restBelongs"), "")
        QTest.qWait(300)
        QTest.mouseMove(self.win, self.at(f"r{far}"))
        self.until(lambda: self.lit() == {f"r{far}", f"r{paper}"})
        tip = self.page.findChild(QObject, "graphTip")
        self.assertIn("Flowchart of Paper", tip.property("text"))
        self.assertNotIn("Finished", tip.property("text"))   # a flowchart has no status
        self.ctl.setAttachment(far, -1)
        self.ctl.setAttachment(near, -1)
        self.until(lambda: not self.graph.belongs and not self.row(f"r{near}").nested)

    def test_the_tooltip_is_beside_the_resource_and_leaves_its_links_to_the_lines(self):
        tip = self.page.findChild(QObject, "graphTip")
        chapter = self.row(f"r{self.chapters[0]}")
        for pan, side in ((500.0, "left"), (20.0, "right")):  # no room on the left: on the right
            self.page.setProperty("panX", pan - chapter.x)
            QTest.mouseMove(self.win, self.at(chapter.key, dx=200))
            self.until(lambda: tip.property("opened"))
            text = tip.property("text")
            self.assertIn("Chapter 0", text)
            self.assertNotIn("Doc 00", text)
            if side == "left":
                self.assertLess(tip.property("x") + tip.property("width"), pan)
            else:
                self.assertGreater(tip.property("x"), pan + self.graph.rowWidth)
            QTest.mouseMove(self.win, QPoint(3, 500))
            self.until(lambda: not tip.property("visible"))

    def test_the_toolbar_is_in_the_middle_of_the_page(self):
        dock = self.page.findChild(QQuickItem, "graphDock")
        self.assertAlmostEqual(dock.x() + dock.width() / 2, self.page.width() / 2, delta=1)

    def test_a_click_on_the_link_count_pins_the_links_and_unfolds_their_ends(self):
        chapter = f"r{self.chapters[0]}"
        self.click(self.at(chapter, dx=self.graph.rowWidth - 30))
        self.landed()
        self.assertEqual((self.opened, self.page.property("pinnedId")), ([], self.chapters[0]))
        doc = f"r{self.docs[0]}"
        self.assertIn(doc, self.shown())
        self.assertEqual(self.lit(), {chapter, doc})
        QTest.mouseMove(self.win, QPoint(3, 500))    # (what is hovered is lit too)
        QTest.keyClick(self.win, Qt.Key.Key_Escape)
        QTest.qWait(20)
        self.assertEqual((self.page.property("pinnedId"), self.lit()), (-1, set()))

    def test_finding_a_resource_unfolds_it(self):
        field = self.page.findChild(QQuickItem, "graphFind")
        self.click(field.mapToScene(QPointF(30, 15)).toPoint())
        for c in "doc 37":
            QTest.keyClick(self.win, c)
        QTest.keyClick(self.win, Qt.Key.Key_Return)
        self.landed()
        self.assertIn(f"r{self.docs[37]}", self.shown())
        self.assertEqual(self.page.property("foundId"), self.docs[37])
        self.assertTrue(0 < self.at(f"r{self.docs[37]}").y() < self.win.height())

    def test_a_change_elsewhere_shows_at_once_and_leaves_the_view(self):
        self.drag(QPoint(20, 600), QPoint(60, -30), MIDDLE)
        before = self.view()
        self.ctl.setResourceStatus(self.chapters[2], "finished")
        self.until(lambda: self.row(f"r{self.chapters[2]}").status == "finished")
        QTest.qWait(50)
        self.assertEqual(self.view(), before)


if __name__ == "__main__":
    unittest.main()
