"""The startup animation: when it plays, that it can be skipped, and that nothing of it is left after it."""
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from PySide6.QtCore import QMetaObject, QObject, QPoint, Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuick import QSGRendererInterface
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

from dailytodo import app
from dailytodo.config import parse_args
from dailytodo.storage import ClientState, SqliteTodoRepository
from dailytodo.ui import TodoController

QML = Path(__file__).resolve().parent.parent / "qml"


def below(item):
    """The item and everything in it."""
    items = [item]
    for each in items:
        items += each.childItems()
    return items


class StartupAnimationTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        QQuickStyle.setStyle("Basic")

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.tmp = Path(folder.name)
        self.client = ClientState(self.tmp / "client.db")
        self.addCleanup(self.client.close)

    def controller(self, client=None):
        return TodoController(SqliteTodoRepository(":memory:"), client_state=client, data_dir=self.tmp)

    def load(self, **properties):
        self.ctl = self.controller(self.client)
        self.engine = QQmlApplicationEngine()
        self.engine.addImportPath(str(QML))
        self.engine.setInitialProperties({"controller": self.ctl, **properties})
        self.engine.load(QUrl.fromLocalFile(str(QML / "Main.qml")))
        self.win = self.engine.rootObjects()[0]
        self.addCleanup(self.close)
        self.win.showNormal()
        self.win.resize(900, 700)
        self.win.requestActivate()
        QTest.qWaitForWindowActive(self.win)

    def play(self):
        """Load the window with the animation; it needs a graphics card (offscreen there is none)."""
        self.load(intro=True)
        if self.draws_in_software():
            self.skipTest("no graphics card to play it on")
        return self.find("GrowthRings")

    def draws_in_software(self):
        return self.win.rendererInterface().graphicsApi() == QSGRendererInterface.GraphicsApi.Software

    def close(self):
        self.win.close()
        self.engine.deleteLater()
        QTest.qWait(1)

    def find(self, kind):
        root = self.win.property("header").parentItem()
        return next((i for i in below(root) if i.metaObject().className().startswith(kind + "_QML")), None)

    def is_over(self):
        return not self.win.property("intro") and self.find("GrowthRings") is None

    def ends_within(self, ms):
        end = time.monotonic() + ms / 1000
        while not self.is_over() and time.monotonic() < end:
            QTest.qWait(10)
        return self.is_over()

    # ---- when it plays ----
    def test_on_until_switched_off_and_remembered(self):
        ctl = self.controller(self.client)
        self.assertTrue(ctl.startupAnimation)
        changes = []
        ctl.startupAnimationChanged.connect(lambda: changes.append(ctl.startupAnimation))
        ctl.setStartupAnimation(False)
        ctl.setStartupAnimation(False)
        self.assertEqual(changes, [False])
        self.assertFalse(self.controller(self.client).startupAnimation)

    def test_not_for_a_link_or_against_a_setting(self):
        ctl = self.controller()
        plain, link = parse_args([])[0], parse_args(["--open", "marginalia://x"])[0]
        with mock.patch.object(app, "_system_shows_animations", return_value=True):
            self.assertTrue(app._plays_startup_animation(plain, ctl))
            self.assertFalse(app._plays_startup_animation(link, ctl))
        with mock.patch.object(app, "_system_shows_animations", return_value=False):
            self.assertFalse(app._plays_startup_animation(plain, ctl))
        ctl.setStartupAnimation(False)
        with mock.patch.object(app, "_system_shows_animations", return_value=True):
            self.assertFalse(app._plays_startup_animation(plain, ctl))

    def test_the_window_does_not_play_it_by_itself(self):
        self.load()
        self.assertTrue(self.is_over())

    # ---- playing ----
    def test_covers_the_window_and_leaves_nothing_behind(self):
        rings = self.play()
        self.assertEqual((rings.width(), rings.height()), (self.win.width(), self.win.height()))
        self.assertGreater(rings.parentItem().z(), self.win.property("header").z())
        self.assertTrue(self.ends_within(5000))
        self.assertFalse(self.win.activeFocusItem().metaObject().className().startswith("GrowthRings"))

    def test_a_key_skips_it(self):
        rings = self.play()
        rings.setProperty("growTime", 60_000)
        QTest.qWait(100)
        self.assertFalse(rings.property("opening"))
        QTest.keyClick(self.win, Qt.Key.Key_Escape)
        self.assertTrue(rings.property("opening"))
        QTest.keyClick(self.win, Qt.Key.Key_Escape)          # once more: at once
        self.assertTrue(self.ends_within(200))

    def test_a_click_counts_only_when_the_app_shows(self):
        rings = self.play()
        rings.setProperty("growTime", 60_000)
        rings.setProperty("openTime", 60_000)
        QTest.qWait(100)
        view = next(i for i in below(self.win.property("header"))
                    if i.property("text") == "Open questions" and i.isVisible())
        at = view.mapToScene(view.boundingRect().center()).toPoint()
        press = lambda: QTest.mouseClick(self.win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, at)
        press()
        self.assertEqual(self.win.property("currentView"), "overview")
        self.assertTrue(rings.property("opening"))
        press()
        self.assertEqual(self.win.property("currentView"), "questions")
        self.assertTrue(self.ends_within(200))

    def test_over_at_once_without_a_graphics_card(self):
        self.load(intro=True)
        if not self.draws_in_software():
            self.skipTest("there is one")
        self.assertTrue(self.ends_within(200))

    def test_a_link_from_another_start_ends_it(self):
        self.load(intro=True)
        QMetaObject.invokeMethod(self.win, "bringToFront")
        self.assertTrue(self.ends_within(200))

    def test_the_checkbox_in_the_settings(self):
        self.load()
        QMetaObject.invokeMethod(self.find("AppHeader"), "globalSettingsRequested")
        QTest.qWait(300)
        dialog = next(o for o in self.win.findChildren(QObject)
                      if o.metaObject().className().startswith("SettingsDialog_QML"))
        row = next(i for i in below(dialog.property("contentItem")) if i.property("label") == "Startup animation")
        box = next(i for i in below(row) if i.metaObject().className().startswith("AppCheckBox_QML"))
        middle = box.mapToScene(box.boundingRect().center()).toPoint()
        QTest.mouseClick(self.win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(middle))
        self.assertEqual((self.ctl.startupAnimation, box.property("checked")), (False, False))


if __name__ == "__main__":
    unittest.main()
