"""Draws `$formulas$` in a process of its own, so the window never waits for them.

Loading matplotlib takes seconds and drawing a formula some 20 ms. On a thread that would still make
the app stutter: it is Python code, which only runs on one thread at a time. So a helper process
(``python -m dailytodo.formula_worker``) does it: one JSON request per line in, one JSON answer per
line out. It is started for the first formula that isn't in the cache folder, and ends when there has
been nothing to draw for a while (it takes a good deal of memory) or when the app does.
"""
from __future__ import annotations

import json
import queue
import sys
import threading
from pathlib import Path
from typing import Callable

from .helper_process import HelperProcess
from .math_images import render_formula

IDLE_SECONDS = 60.0

Formula = tuple[str, str, float, tuple[float, int]]  # latex, colour, pixel size, line (see math_images.py)


class FormulaWorker:
    """``draw(formula)`` returns at once; ``done(formula, drawn)`` is called later, on another
    thread, with what ``render_formula`` gives (None: it can't be drawn)."""

    def __init__(self, folder: Path, done: Callable[[Formula, dict | None], None],
                 idle_seconds: float = IDLE_SECONDS) -> None:
        self._folder = folder
        self._done = done
        self._idle_seconds = idle_seconds
        self._queue: queue.Queue[Formula] = queue.Queue()
        self._thread: threading.Thread | None = None
        self._process: HelperProcess | None = None

    def draw(self, formula: Formula) -> None:
        self._queue.put(formula)
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

    def _run(self) -> None:
        while True:
            try:
                formula = self._queue.get(timeout=self._idle_seconds if self._process else None)
            except queue.Empty:
                self._stop()
                continue
            try:
                drawn = self._ask(formula)
            except (OSError, ValueError):  # it could not be started, or it died
                self._stop()
                drawn = None
            try:
                self._done(formula, drawn)
            except RuntimeError:  # the app is closing: what wanted it is gone
                self._stop()
                return

    def _ask(self, formula: Formula) -> dict | None:
        if self._process is None:
            self._process = HelperProcess("dailytodo.formula_worker", self._folder)
        return json.loads(self._process.ask(formula))  # (nothing, when it died: a ValueError)

    def _stop(self) -> None:
        process, self._process = self._process, None
        if process is not None:
            process.end(patience=5)


def serve(folder: Path) -> None:
    """The helper process: answer requests until the input ends."""
    for request in sys.stdin:
        latex, colour, pixel_size, line = json.loads(request)
        print(json.dumps(render_formula(latex, colour, pixel_size, line, folder)), flush=True)


if __name__ == "__main__":
    serve(Path(sys.argv[1]))
