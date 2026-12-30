"""A helper process of the app: one JSON request per line in, one line out as the answer.

For work that would make the window stutter on a thread: Python code only runs on one thread at a
time. See formula_worker.py and text_worker.py, which are both sides of one: the app starts
``python -m dailytodo.<name>``, and the module's ``serve`` answers there.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

PROJECT_DIR = Path(__file__).resolve().parent.parent


class HelperProcess:
    def __init__(self, module: str, argument: Path) -> None:
        """Starts it. Raises OSError when it can't be."""
        flags = 0
        if sys.platform == "win32":  # no console window, and the app itself goes first
            flags = subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS
        self._process = subprocess.Popen(
            [sys.executable, "-m", module, str(argument)],
            cwd=PROJECT_DIR, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, encoding="utf-8", creationflags=flags,
        )

    def ask(self, request: object) -> str:
        """Its answer, or "" when it died. Raises OSError or ValueError when it was gone already."""
        self._process.stdin.write(json.dumps(request) + "\n")
        self._process.stdin.flush()
        return self._process.stdout.readline()

    def hang_up(self) -> None:
        """No more requests: it finishes what it is doing, and ends."""
        try:
            self._process.stdin.close()
        except OSError:
            pass

    def end(self, patience: float) -> None:
        """Wait until it has ended; after ``patience`` seconds it is made to."""
        self.hang_up()
        try:
            self._process.wait(timeout=patience)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait()
        self._process.stdout.close()
