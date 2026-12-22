"""Formulas are drawn by a helper process; the app only looks in the cache."""
import importlib.util
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from PySide6.QtCore import QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtTest import QTest

from dailytodo.formula_worker import FormulaWorker
from dailytodo.math_images import cached_formula
from dailytodo.storage import SqliteTodoRepository
from dailytodo.ui import TodoController

ROOT = Path(__file__).resolve().parent.parent
HAS_MATPLOTLIB = importlib.util.find_spec("matplotlib") is not None


@unittest.skipUnless(HAS_MATPLOTLIB, "matplotlib isn't installed")
class FormulaWorkerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.answers = {}
        self.arrived = threading.Condition()

    def done(self, formula, drawn):
        with self.arrived:
            self.answers[formula] = drawn
            self.arrived.notify_all()

    def wait_for(self, count):
        with self.arrived:
            self.assertTrue(self.arrived.wait_for(lambda: len(self.answers) >= count, timeout=60))

    def test_draws_into_the_cache_and_survives_a_bad_formula(self):
        worker = FormulaWorker(self.folder, self.done)
        self.addCleanup(worker._stop)
        good, bad, unicode = ("x^2", "#ffffffff", 13.0), (r"\frac{", "#ffffffff", 13.0), ("é+α", "#000000", 13.0)
        self.assertIsNone(cached_formula(*good, self.folder))
        for formula in (bad, good, unicode):
            worker.draw(formula)
        self.wait_for(3)
        self.assertIsNone(self.answers[bad])
        self.assertGreater(self.answers[good]["width"], 0)
        self.assertEqual(cached_formula(*good, self.folder), self.answers[good])
        self.assertIsNotNone(self.answers[unicode])
        self.assertEqual({p.suffix for p in self.folder.iterdir()}, {".png"})  # nothing half-written

    def test_starts_again_after_it_died_or_went_idle(self):
        worker = FormulaWorker(self.folder, self.done, idle_seconds=0.2)
        self.addCleanup(worker._stop)
        worker.draw(("a", "#000000", 13.0))
        self.wait_for(1)
        for _ in range(100):
            if worker._process is None:
                break
            threading.Event().wait(0.1)
        self.assertIsNone(worker._process)
        worker.draw(("b", "#000000", 13.0))
        self.wait_for(2)
        self.assertIsNotNone(self.answers[("b", "#000000", 13.0)])

    def test_a_text_shows_the_formula_as_typed_until_it_is_drawn(self):
        app = QGuiApplication.instance() or QGuiApplication([])
        with mock.patch("dailytodo.ui.todo_controller._math_folder", return_value=self.folder):
            ctl = TodoController(SqliteTodoRepository(":memory:"), data_dir=self.folder)
            self.addCleanup(ctl._formula_worker._stop)
            engine = QQmlEngine()
            engine.addImportPath(str(ROOT / "qml"))
            component = QQmlComponent(engine)
            component.setData(b"import DailyTodo.Views\nReferenceText { width: 400 }", QUrl())
            text = component.createWithInitialProperties(
                {"controller": ctl, "source": r"so $x^2$ but $\frac{$"})
            self.assertIsNotNone(text, component.errorString())
            self.assertIn("$x^2$", text.property("text"))
            for _ in range(600):
                if "<img" in text.property("text"):
                    break
                QTest.qWait(100)
            QTest.qWait(300)
            self.assertNotIn("$x^2$", text.property("text"))
            self.assertIn(r"$\frac{$", text.property("text"))  # can't be drawn: stays as typed
            text.deleteLater()
            engine.deleteLater()
            app.processEvents()


if __name__ == "__main__":
    unittest.main()
