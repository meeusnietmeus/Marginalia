"""Gives Text.StyledText the pictures of formulas at the size they were drawn.

From a file, Qt first makes a picture as small as it is shown. A label has it in between two pixels
more often than not, which then blurs it; the full picture stays sharp, also on a graph that is zoomed in.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSize
from PySide6.QtGui import QImage
from PySide6.QtQuick import QQuickImageProvider

NAME = "formula"


class FormulaPictures(QQuickImageProvider):
    def __init__(self, folder: Path) -> None:
        super().__init__(QQuickImageProvider.ImageType.Image)
        self._folder = folder

    def requestImage(self, name: str, size: QSize, requested: QSize) -> QImage:
        return QImage(str(self._folder / Path(name).name))
