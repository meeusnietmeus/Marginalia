"""Presentations: shown as the PDF PowerPoint makes of them, with their speaker notes and comments.

PowerPoint is slow and can only be asked from outside, so both the PDF and the .pptx copy of an old
.ppt are made on a thread of their own.
"""
from __future__ import annotations

import os
import threading
from datetime import datetime
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QTimer, Signal

from ..core import (
    ResourceCard,
    ResourceId,
    WorkspaceId,
    export_needed,
    is_legacy_format,
    pdf_file_name,
    read_annotations,
)
from ..powerpoint import ExportResult


def _modified(path: str | Path) -> float | None:
    """None when there is no such file."""
    try:
        return os.path.getmtime(path)
    except OSError:
        return None


class Presentations(QObject):
    message = Signal(str)  # something to tell the user
    ready = Signal(int, str, str, int)  # (id, name, its PDF, page): it can be shown
    replacing = Signal(int)  # its PDF is about to be replaced: let go of the file
    annotationsReady = Signal(int)  # the notes and comments of this one can be read now
    _exported = Signal(int, str, str, str, int)  # (id, name, pdf, error, page), from a thread
    _converted = Signal(int, str)  # (id, error), from a thread

    def __init__(
        self,
        data_dir: Path,
        current_workspace: Callable[[], WorkspaceId],
        folder_of: Callable[[WorkspaceId], str],  # the folder of a workspace, or ""
        cards: Callable[[], dict[ResourceId, ResourceCard]],
        is_removed: Callable[[ResourceId], bool],
        export: Callable[[Path, Path], ExportResult],
        convert: Callable[[Path, Path], ExportResult],
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._made = data_dir / "presentations"
        self._current_workspace = current_workspace
        self._folder_of = folder_of
        self._cards = cards
        self._is_removed = is_removed
        self._export_presentation = export
        self._convert_presentation = convert
        self.exporting: set[ResourceId] = set()  # being turned into a PDF right now
        self.converting: set[ResourceId] = set()  # old .ppt files being saved as .pptx right now
        self._annotation_state: dict[ResourceId, str] = {}  # for the debug info
        self._annotations_cache: dict[tuple[str, float], list[dict]] = {}
        self._exported.connect(self._on_exported)
        self._converted.connect(self._on_converted)

    def pdf_path(self, card: ResourceCard, workspace_id: WorkspaceId | None = None) -> Path:
        """Where the PDF of a presentation lives: in the folder of its workspace (the open one, unless
        given), else in the app's data folder; named like the presentation."""
        workspace_id = self._current_workspace() if workspace_id is None else workspace_id
        name = pdf_file_name(card.uri)
        folder = self._folder_of(workspace_id)
        if folder:
            try:
                Path(folder).mkdir(parents=True, exist_ok=True)
                return Path(folder) / name
            except OSError:
                pass  # a folder that can't be used: fall back to the data folder
        return self._made / f"workspace-{workspace_id}" / name

    def open(self, card: ResourceCard, page: int = 0) -> None:
        """Show a presentation as the PDF PowerPoint makes of it: made now when there is none yet
        or the presentation is newer, else the one that is there."""
        if card.id in self.exporting:
            self.message.emit(f"Still preparing \"{card.name}\"...")
            return
        pdf = self.pdf_path(card)
        presentation_modified = _modified(card.uri)
        if presentation_modified is None:
            self.message.emit(f"File not found: {card.name}")
            return
        if not export_needed(_modified(pdf), presentation_modified):
            self.ready.emit(card.id, card.name, str(pdf), page)
            return
        self.exporting.add(card.id)
        self.replacing.emit(card.id)  # an open tab keeps the old PDF locked
        self.message.emit(f"Preparing \"{card.name}\" with PowerPoint...")
        threading.Thread(target=self._export, args=(card, pdf, page), daemon=True).start()

    def _export(self, card: ResourceCard, pdf: Path, page: int) -> None:
        result = self._export_presentation(Path(card.uri), pdf)
        self._exported.emit(card.id, card.name, str(pdf), result.error, page)

    def _on_exported(self, resource_id: int, name: str, pdf: str, error: str, page: int) -> None:
        self.exporting.discard(resource_id)
        if error:
            self.message.emit(
                f"Couldn't export \"{name}\" with PowerPoint ({error}). Export it to PDF yourself "
                "(File > Export > PDF) and add that PDF as a new resource."
            )
        elif self._is_removed(resource_id):  # deleted while it was being made
            Path(pdf).unlink(missing_ok=True)
        elif resource_id in self._cards():  # (not: another workspace is open by now)
            self.ready.emit(resource_id, name, pdf, page)

    def delete_pdf(self, card: ResourceCard, workspace_id: WorkspaceId | None = None) -> None:
        """What was made from a presentation goes with it."""
        if card.kind == "powerpoint":
            self._delete_file_soon(self.pdf_path(card, workspace_id), card.name)

    def _delete_file_soon(self, path: Path, name: str, tries: int = 20) -> None:
        """Delete a file; if a viewer tab that is just closing still has it open, try again shortly."""
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            if tries > 0:
                QTimer.singleShot(300, lambda: self._delete_file_soon(path, name, tries - 1))
            else:
                self.message.emit(f"Couldn't delete the PDF of \"{name}\": {exc}")

    # --- speaker notes and comments of a presentation
    def _converted_pptx(self, card: ResourceCard) -> Path:
        """Where the .pptx copy of an old .ppt lives (made by PowerPoint, see below)."""
        return self._made / "converted" / f"{card.id}.pptx"

    def _annotation_file(self, card: ResourceCard) -> Path | None:
        """The file the notes and comments are read from: the presentation itself, or for an old
        .ppt (a binary format) the .pptx copy PowerPoint made of it. None until that copy exists."""
        if not is_legacy_format(card.uri):
            return Path(card.uri)
        copy, original = self._converted_pptx(card), _modified(card.uri)
        modified = _modified(copy)
        if original is not None and modified is not None and modified >= original:
            return copy
        return None

    def _convert_for_annotations(self, card: ResourceCard) -> None:
        if card.id in self.converting:
            return
        self.converting.add(card.id)
        self._annotation_state[card.id] = "converting the old .ppt with PowerPoint..."
        threading.Thread(target=self._convert, args=(card,), daemon=True).start()

    def _convert(self, card: ResourceCard) -> None:
        result = self._convert_presentation(Path(card.uri), self._converted_pptx(card))
        self._converted.emit(card.id, result.error)

    def _on_converted(self, resource_id: int, error: str) -> None:
        self.converting.discard(resource_id)
        if error:
            self._annotation_state[resource_id] = f"conversion failed: {error}"
            card = self._cards().get(resource_id)
            name = card.name if card else "the presentation"
            self.message.emit(f"Couldn't read the notes and comments of \"{name}\": {error}")
        else:
            self._annotation_state[resource_id] = "converted"
            self.annotationsReady.emit(resource_id)

    def _slide_annotations(self, card: ResourceCard) -> list[dict]:
        source = self._annotation_file(card)
        modified = _modified(source) if source is not None else None
        if source is None or modified is None:
            return []
        key = (str(source), modified)
        if key not in self._annotations_cache:
            self._annotations_cache = {key: [
                {
                    "slide": a.slide,
                    "notes": a.notes,
                    "comments": [
                        {"author": c.author, "text": c.text, "created": c.created, "isReply": c.is_reply}
                        for c in a.comments
                    ],
                }
                for a in read_annotations(str(source))
            ]}
        return self._annotations_cache[key]

    def annotations(self, card: ResourceCard) -> list[dict]:
        """The speaker notes and comments of a presentation, per slide that has some:
        {slide, notes, comments: [{author, text, created, isReply}]}.

        An old .ppt can only be read by PowerPoint: it is saved as a .pptx copy in the background,
        and ``annotationsReady`` says when to ask again."""
        if _modified(card.uri) is None:
            return []
        if self._annotation_file(card) is None:
            self._convert_for_annotations(card)
            return []
        return self._slide_annotations(card)

    def debug_info(self, card: ResourceCard) -> str:
        """Everything about how a presentation is shown, as text for a "what is going on" dialog."""
        source = Path(card.uri)
        pdf = self.pdf_path(card)

        def stamp(path: Path) -> str:
            modified = _modified(path)
            if modified is None:
                return "not there"
            when = datetime.fromtimestamp(modified).strftime("%Y-%m-%d %H:%M:%S")
            return f"{path.stat().st_size:,} bytes, modified {when}"

        lines = [
            f"Presentation: {card.name}",
            f"File: {source}",
            f"  {stamp(source)}",
            f"  format: {'old binary (.ppt / .pps): only PowerPoint can read its notes' if is_legacy_format(card.uri) else 'OpenXML (zip)'}",
            "",
            f"PDF: {pdf}",
            f"  {stamp(pdf)}",
            f"  {'up to date' if not export_needed(_modified(pdf), _modified(source) or 0) else 'older than the presentation (it is made again on the next open)'}",
            "",
        ]
        annotation_file = self._annotation_file(card)
        if is_legacy_format(card.uri):
            copy = self._converted_pptx(card)
            lines += [f".pptx copy for the notes: {copy}", f"  {stamp(copy)}",
                      f"  state: {self._annotation_state.get(card.id, 'not made yet')}"]
        lines.append(f"Notes and comments are read from: {annotation_file if annotation_file else 'nothing yet'}")
        slides = self._slide_annotations(card) if annotation_file is not None else []
        notes = sum(1 for s in slides if s["notes"])
        comments = sum(len(s["comments"]) for s in slides)
        lines += ["", f"Slides with notes or comments: {len(slides)} (notes on {notes}, {comments} comments)"]
        for s in slides:
            first = s["notes"].splitlines()[0][:70] if s["notes"] else ""
            lines.append(f"  slide {s['slide']}: {'notes ' + repr(first) if first else 'no notes'}, {len(s['comments'])} comments")
        if annotation_file is not None and not slides:
            lines.append("  (the file was read, and has no speaker notes or comments)")
        return "\n".join(lines)
