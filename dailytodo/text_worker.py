"""Reads the text of documents in a process of its own, so the window never waits for it.

Reading a page takes some 10 ms, so a book takes seconds. On a thread that would make the app
stutter (it is Python code, which runs on one thread at a time) and hold up the PDF pages being
drawn (the PDF library does one thing at a time). So a helper process
(``python -m dailytodo.text_worker``) reads them and writes the index (``storage/text_index.py``):
one path per line in, one line out when it is done. It only runs while there is something to read.
"""
from __future__ import annotations

import json
import os
import sqlite3
import sys
import threading
from pathlib import Path
from typing import Callable, Iterable, Iterator

from .core.flowchart import FlowchartError, parse_flowchart
from .helper_process import HelperProcess
from .storage.text_index import TextIndex


def _stamp(path: str) -> tuple[float, int] | None:
    try:
        stat = os.stat(path)
        return stat.st_mtime, stat.st_size
    except OSError:
        return None


class TextIndexer:
    """Keeps the index up to date with a set of files. ``sync`` returns at once;
    ``progress(done, total)`` is called on another thread as files are read (equal: all done)."""

    def __init__(self, path: Path, progress: Callable[[int, int], None]) -> None:
        self._path = path
        self._progress = progress
        self._changed = threading.Condition()
        self._wanted: list[str] | None = None
        self._forget: list[str] = []
        self._thread: threading.Thread | None = None
        self._process: HelperProcess | None = None
        self._stopping = False

    def sync(self, paths: Iterable[str]) -> None:
        self._ask(list(paths), [])

    def forget(self, paths: Iterable[str]) -> None:
        self._ask(None, list(paths))

    def stop(self) -> None:
        """The app is closing: the helper finishes the document it is in, and ends."""
        with self._changed:
            self._stopping = True
            self._changed.notify()
        process = self._process
        if process is not None:
            process.hang_up()

    def _ask(self, wanted: list[str] | None, forget: list[str]) -> None:
        with self._changed:
            if wanted is not None:
                self._wanted = wanted
            self._forget += forget
            self._changed.notify()
            if self._thread is None:
                self._thread = threading.Thread(target=self._run, daemon=True)
                self._thread.start()

    def _run(self) -> None:
        while True:
            with self._changed:
                self._changed.wait_for(lambda: self._stopping or self._wanted is not None or self._forget)
                if self._stopping:
                    return
                wanted, self._wanted = self._wanted, None
                forget, self._forget = self._forget, []
            try:
                stale = self._look(wanted or [], forget)
                if stale:
                    self._read(stale)
            except (OSError, ValueError, sqlite3.Error):  # only a convenience: tried again on the next sync
                self._end()
            except RuntimeError:  # the app is closing: what wanted to know is gone
                self._end()
                return

    def _look(self, wanted: list[str], forget: list[str]) -> list[str]:
        index = TextIndex(self._path)
        try:
            files = {path: stamp for path in dict.fromkeys(wanted) if (stamp := _stamp(path))}
            if forget:
                index.forget(forget)
            return index.stale(files)
        finally:
            index.close()

    def _read(self, paths: list[str]) -> None:
        self._progress(0, len(paths))
        done = 0
        for _ in range(2):  # a file that brings the helper down: go on after it
            self._process = HelperProcess("dailytodo.text_worker", self._path)
            while done < len(paths) and not self._stopping:
                try:
                    answer = self._process.ask(paths[done])
                except (OSError, ValueError):
                    answer = ""
                done += 1
                self._progress(done, len(paths))
                if not answer:
                    break
            self._end()
            if done == len(paths) or self._stopping:
                break
        self._progress(len(paths), len(paths))

    def _end(self) -> None:
        process, self._process = self._process, None
        if process is not None:
            process.end(patience=10)


# ------------------------------------------------------------------ the helper process
def read_document(path: str) -> Iterator[tuple[int, str, str]]:
    """(page, anchor, text) of every page of a PDF, or of every node of a flowchart."""
    if path.lower().endswith(".canvas"):
        chart = parse_flowchart(Path(path).read_text(encoding="utf-8-sig"))
        for i, node in enumerate(chart.nodes, 1):
            yield i, node.id, f"{node.title}\n{node.body}"
        return
    from PySide6.QtPdf import QPdfDocument

    document = QPdfDocument()
    if document.load(path) != QPdfDocument.Error.None_:
        raise ValueError("not a PDF that can be read")
    for page in range(document.pageCount()):
        yield page + 1, "", document.getAllText(page).text()


def serve(index_path: Path) -> None:
    from PySide6.QtCore import QCoreApplication

    app = QCoreApplication([])  # noqa: F841 (Qt wants one)
    index = TextIndex(index_path)
    for line in sys.stdin:
        path = json.loads(line)
        stamp = _stamp(path)
        if stamp:
            try:
                index.store(index.start(path, *stamp), read_document(path))
            except (OSError, ValueError, FlowchartError, sqlite3.Error):
                pass  # noted by start(): not tried forever
        print("done", flush=True)
    index.close()


if __name__ == "__main__":
    serve(Path(sys.argv[1]))
