"""Formulas in texts: drawn in the background, each once, and handed to QML as pictures.

From a file, Qt first makes a picture as small as it is shown. A label (Text.StyledText) has it in
between two pixels more often than not, which then blurs it. FormulaPictures gives it the picture at
the size it was drawn, which stays sharp, also on a graph that is zoomed in.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, QSize, QTimer, QUrl, Signal
from PySide6.QtGui import QFont, QFontMetrics, QImage
from PySide6.QtQml import QQmlEngine
from PySide6.QtQuick import QQuickImageProvider

from ..formula_worker import Formula, FormulaWorker
from ..math_images import cached_formula

NAME = "formula"


class FormulaPictures(QQuickImageProvider):
    def __init__(self, folder: Path) -> None:
        super().__init__(QQuickImageProvider.ImageType.Image)
        self._folder = folder

    def requestImage(self, name: str, size: QSize, requested: QSize) -> QImage:
        return QImage(str(self._folder / Path(name).name))


class Formulas(QObject):
    drawn = Signal()  # formulas that picture() said were "waiting" can be shown now
    _finished = Signal(object, object)  # (its key, what render_formula gave), from the worker's thread

    def __init__(self, folder: Path, parent: QObject | None = None):
        super().__init__(parent)
        self._folder = folder
        self._views: dict[Formula, dict] = {}
        self._provided = False  # an engine has FormulaPictures
        self._lines: dict[tuple[str, float], tuple[float, int]] = {}
        self.worker = FormulaWorker(folder, lambda key, drawn: self._finished.emit(key, drawn))
        self._finished.connect(self._keep)
        # a text with several formulas is laid out again once for those drawn shortly after another
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(60)
        self._timer.timeout.connect(self.drawn)

    def provide_to(self, engine: QQmlEngine) -> None:
        """Labels get their formulas from FormulaPictures from now on."""
        engine.addImageProvider(NAME, FormulaPictures(self._folder))
        self._provided = True

    def picture(self, latex: str, colour: str, pixel_size: float, family: str) -> dict:
        """See TodoController.formulaImage."""
        key = (latex, colour, pixel_size, self._line(family, pixel_size))
        if key not in self._views:
            drawn = cached_formula(*key, self._folder)
            if drawn is None:
                self._views[key] = {"waiting": True}
                self.worker.draw(key)
            else:
                self._views[key] = self._view(drawn)
        return self._views[key]

    def _line(self, family: str, pixel_size: float) -> tuple[float, int]:
        """Where the text centres a picture, for math_images.py."""
        if family == "":
            return round(pixel_size * 0.26, 2), 0  # half an x above the line the letters stand on
        if (family, pixel_size) not in self._lines:
            font = QFont(family)
            font.setPixelSize(max(1, round(pixel_size)))
            metrics = QFontMetrics(font)
            height = metrics.ascent() + metrics.descent()  # half a line up from the bottom of it
            self._lines[family, pixel_size] = (height / 2 - metrics.descent(), height)
        return self._lines[family, pixel_size]

    def _view(self, drawn: dict | None) -> dict:
        if drawn is None:
            return {}
        path = drawn["path"]
        url = QUrl.fromLocalFile(path).toString()
        label = f"image://{NAME}/{Path(path).name}" if self._provided else url
        return {"url": url, "label": label, "width": drawn["width"], "height": drawn["height"]}

    def _keep(self, key: Formula, drawn: dict | None) -> None:
        self._views[key] = self._view(drawn)
        if not self._timer.isActive():
            self._timer.start()
