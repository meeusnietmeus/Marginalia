"""Pieces that several pages and dialogs use: a menu that belongs to a button, and the "move this
file" row."""
import unittest
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, Qt, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtTest import QTest

from tests.search_support import pause, until

QML = Path(__file__).resolve().parent.parent / "qml"

WINDOW = b"""
import QtQuick
import QtQuick.Controls
import DailyTodo.Controls
import DailyTodo.Views
ApplicationWindow {
    width: 500; height: 400; visible: true
    property bool moving: true
    property int switches: 0
    AppButton {
        objectName: "button"; x: 300; y: 20; width: 120; text: "Menu"
        onClicked: menu.toggleBelow(this, 6, true)
        AppMenu {
            id: menu
            objectName: "menu"
            AppMenuItem { text: "Wider than it" }
        }
    }
    MoveFileRow {
        objectName: "row"; x: 20; y: 200; width: 300
        text: "Move the file"; folder: "C:/Somewhere"
        on: moving
        onSwitched: (on) => { moving = on; switches++ }
    }
}
"""


class SharedControlsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])
        QQuickStyle.setStyle("Basic")

    def setUp(self):
        self.engine = QQmlApplicationEngine()
        self.warnings = []
        self.engine.warnings.connect(lambda found: self.warnings.extend(w.toString() for w in found))
        self.engine.addImportPath(str(QML))
        self.engine.loadData(WINDOW, QUrl())
        self.win = self.engine.rootObjects()[0]
        self.addCleanup(self.win.close)
        QTest.qWaitForWindowExposed(self.win)

    def click(self, x, y):
        QTest.mouseClick(self.win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, QPoint(x, y))

    def test_the_button_of_a_menu_opens_and_closes_it(self):
        menu = self.win.findChild(QObject, "menu")
        self.click(350, 40)
        self.assertTrue(until(lambda: menu.property("opened")))
        # against the right edge of its button, also the first time, when it is wider than ever before
        self.assertAlmostEqual(menu.property("x") + menu.property("width"), 120, delta=1)
        self.click(350, 40)
        self.assertTrue(until(lambda: not menu.property("visible")))
        pause(200)
        self.assertFalse(menu.property("visible"))
        self.click(350, 40)
        self.assertTrue(until(lambda: menu.property("opened")))
        self.click(50, 350)  # anywhere else
        self.assertTrue(until(lambda: not menu.property("visible")))
        self.assertEqual(self.warnings, [])

    def test_a_click_anywhere_on_the_move_row_switches_it_once(self):
        row = self.win.findChild(QObject, "row")
        for x in (32, 100):  # the checkbox, its text
            before = self.win.property("moving")
            self.click(x, 200 + round(row.property("height") / 2))
            self.assertTrue(until(lambda: self.win.property("moving") != before))
            pause(100)
            self.assertNotEqual(self.win.property("moving"), before)
        self.assertEqual(self.win.property("switches"), 2)
        self.assertEqual(self.warnings, [])


if __name__ == "__main__":
    unittest.main()
