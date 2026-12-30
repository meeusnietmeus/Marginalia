"""Moving files so that it can be undone when a later step fails."""
from __future__ import annotations

import shutil
from pathlib import Path


class FileMoves:
    """The files moved so far; ``undo`` puts them all back."""

    def __init__(self) -> None:
        self._done: list[tuple[str, str]] = []

    def __len__(self) -> int:
        return len(self._done)

    def move(self, source: str, target: str) -> None:
        """Also across drives. Raises OSError."""
        Path(target).parent.mkdir(parents=True, exist_ok=True)
        shutil.move(source, target)
        self._done.append((source, target))

    def undo(self) -> None:
        """As far as it goes: a file that can't go back stays where it is now."""
        for source, target in reversed(self._done):
            try:
                Path(source).parent.mkdir(parents=True, exist_ok=True)
                shutil.move(target, source)
            except OSError:
                pass
        self._done.clear()
