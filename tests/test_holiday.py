"""The holiday look: its setting, its switch in the running app, and that it stays out of the way."""
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QMetaObject, QObject, Qt, QUrl
from PySide6.QtGui import QColor, QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

from dailytodo.storage import ClientState, SqliteTodoRepository
from dailytodo.ui import TodoController

QML = Path(__file__).resolve().parent.parent / "qml"
# the look of the app without it, which "off" has to give back exactly
PLAIN = {"toolbar": "#ff33261c", "accent": "#ff4f9d5d", "accentHover": "#ff5fb06d", "accentPressed": "#ff3f7a4d",
         "accentTop": "#ff5fae6c", "accentBottom": "#ff437f50", "hairline": "#14ffebd1", "hairlineStrong": "#2effebd1"}


def luminance(color: QColor) -> float:
    parts = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
             for c in (color.redF(), color.greenF(), color.blueF())]
    return 0.2126 * parts[0] + 0.7152 * parts[1] + 0.0722 * parts[2]


def contrast(a, b) -> float:
    high, low = sorted((luminance(QColor(a)), luminance(QColor(b))), reverse=True)
    return (high + 0.05) / (low + 0.05)


class HolidayTest(unittest.TestCase):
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

    def load(self):
        self.ctl = self.controller(self.client)
        self.engine = QQmlApplicationEngine()
        self.engine.addImportPath(str(QML))
        self.engine.setInitialProperties({"controller": self.ctl})
        self.engine.load(QUrl.fromLocalFile(str(QML / "Main.qml")))
        self.win = self.engine.rootObjects()[0]
        self.addCleanup(self.close)
        self.win.showNormal()
        self.win.resize(1100, 800)
        self.win.requestActivate()
        QTest.qWaitForWindowActive(self.win)
        QTest.qWait(50)
        self.theme = self.engine.singletonInstance("DailyTodo.Style", "Theme")
        self.decor = self.find("HolidayDecor")

    def close(self):
        self.win.close()
        self.engine.deleteLater()
        QTest.qWait(1)

    def find(self, kind):
        return next(o for o in self.win.findChildren(QObject) if o.metaObject().className().startswith(kind + "_QML"))

    def colors(self):
        return {n: self.theme.property(n).name(QColor.NameFormat.HexArgb) for n in PLAIN}

    # ---- the setting ----
    def test_on_until_switched_off_and_remembered(self):
        ctl = self.controller(self.client)
        self.assertTrue(ctl.holidayLook)
        changes = []
        ctl.holidayLookChanged.connect(lambda: changes.append(ctl.holidayLook))
        ctl.setHolidayLook(False)
        ctl.setHolidayLook(False)
        self.assertEqual(changes, [False])
        self.assertFalse(self.controller(self.client).holidayLook)
        ctl.setHolidayLook(True)
        self.assertTrue(self.controller(self.client).holidayLook)

    def test_switches_off_even_when_nothing_can_be_saved(self):
        ctl = self.controller()
        ctl.setHolidayLook(False)
        self.assertFalse(ctl.holidayLook)

    # ---- in the app ----
    def test_off_gives_the_plain_look_back(self):
        self.load()
        self.assertFalse(set(self.colors().values()) & set(PLAIN.values()))
        self.assertTrue(self.decor.property("snowing"))
        self.ctl.setHolidayLook(False)
        QTest.qWait(30)
        self.assertEqual(self.colors(), PLAIN)
        self.assertFalse(self.decor.property("live"))
        self.assertFalse(self.decor.property("snowing"))
        # nothing of it is left: only the two loaders, both empty
        self.assertTrue(all(not item.childItems() for item in self.decor.childItems()))
        self.ctl.setHolidayLook(True)
        QTest.qWait(30)
        self.assertNotEqual(self.colors(), PLAIN)
        self.assertTrue(self.decor.property("snowing"))

    def test_starts_plain_when_it_was_switched_off(self):
        self.controller(self.client).setHolidayLook(False)
        self.load()
        self.assertEqual(self.colors(), PLAIN)
        self.assertFalse(self.decor.property("snowing"))

    def test_the_checkbox_in_the_settings(self):
        self.load()
        QMetaObject.invokeMethod(self.find("AppHeader"), "globalSettingsRequested")
        dialog = self.find("SettingsDialog")
        QTest.qWait(300)
        items, box = [dialog.property("contentItem")], None
        while items:
            item = items.pop(0)
            if item.metaObject().className().startswith("SettingsRow_QML") and item.property("label") == "Holiday look":
                items, box = list(item.childItems()), item
            elif box and item.metaObject().className().startswith("AppCheckBox_QML"):
                box = item
                break
            else:
                items += item.childItems()
        for expected in (False, True):
            middle = box.mapToScene(box.boundingRect().center()).toPoint()
            QTest.mouseClick(self.win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, middle)
            QTest.qWait(50)
            self.assertEqual((self.ctl.holidayLook, box.property("checked")), (expected, expected))

    def test_holds_still_when_the_window_is_not_active_or_reading(self):
        self.load()
        self.assertTrue(self.decor.property("live"))
        header = self.win.property("header")
        header.setProperty("visible", False)            # what reading a PDF full screen does
        self.assertFalse(self.decor.property("live"))
        header.setProperty("visible", True)
        self.assertTrue(self.decor.property("live"))
        self.win.hide()
        QTest.qWait(50)
        self.assertFalse(self.decor.property("live"))

    def test_takes_no_mouse_and_lies_behind_the_pages(self):
        self.load()
        items = [self.decor]
        while items:
            item = items.pop()
            self.assertEqual(item.acceptedMouseButtons(), Qt.MouseButton.NoButton)
            self.assertFalse(item.acceptHoverEvents())
            self.assertFalse([o for o in item.children() if o.inherits("QQuickPointerHandler")])
            items += item.childItems()
        siblings = self.decor.parentItem().childItems()
        pages = next(i for i in siblings if i.inherits("QQuickStackLayout"))
        self.assertLess(siblings.index(self.decor), siblings.index(pages))

    def test_text_is_as_readable_as_without_it(self):
        self.load()
        holiday, t = self.colors(), self.theme.property
        for text, back in (("accent", "panel"), ("accent", "window"), ("accentHover", "panel")):
            self.assertGreaterEqual(contrast(holiday[text], t(back)), contrast(PLAIN[text], t(back)), (text, back))
        for back in ("accentTop", "accentBottom"):       # the label of a green button
            self.assertGreaterEqual(contrast("white", holiday[back]), contrast("white", PLAIN[back]), back)
        for text in ("text", "textMuted"):
            self.assertGreaterEqual(contrast(t(text), holiday["toolbar"]), 4.5, text)


if __name__ == "__main__":
    unittest.main()
