"""The object QML talks to: exposes the day model and the actions on todos."""
from __future__ import annotations

from dataclasses import replace
import itertools
import os
import shutil
import sys
import tempfile
import threading
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Callable

from PySide6.QtCore import Property, QDir, QObject, QProcess, QStandardPaths, QTimer, QUrl, Signal, Slot
from PySide6.QtGui import QDesktopServices, QFont, QFontMetrics, QGuiApplication, QTextCharFormat, QTextCursor
from PySide6.QtQml import QQmlEngine
from PySide6.QtQuick import QQuickTextDocument

from ..core import (
    DOCUMENT_KINDS,
    FLOWCHART_AI_PROMPT,
    FLOWCHART_SUFFIX,
    Flowchart,
    FlowchartError,
    dump_flowchart,
    flowchart_from_view,
    parse_flowchart,
    SORT_CREATED,
    SORT_MODES,
    SORT_TAGS,
    SORTS,
    STATUSES,
    STATUS_LABELS,
    UNIFIED_FILTERS,
    sort_todos,
    BACKUPS,
    DUPLICATE,
    plan_import,
    folder_problem,
    plan_folder_move,
    DayPlanner,
    ResourceCard,
    ResourceId,
    Tag,
    TagId,
    Todo,
    TodoId,
    WorkspaceId,
    delete_warning,
    describe,
    filter_and_sort,
    is_inside,
    is_local_path,
    is_status,
    is_valid_uri,
    last_visible_day,
    pdf_markdown,
    safe_file_name,
    sanitize_name,
    search,
    segments,
    suggest_name,
    to_edit_text,
    to_storage_text,
    youtube_video_id,
    link_at,
    parse_capture,
    same_page,
    expand_filter,
    export_needed,
    format_timestamp,
    is_legacy_format,
    free_color,
    label_rows,
    tag_colors,
    valid_parents,
    with_ancestors,
    pdf_file_name,
    position_of,
    read_annotations,
    recently_used,
    time_ago,
    unified_rows,
)
from ..core.markdown import split_marks
from ..powerpoint import ExportResult, convert_to_pptx, export_pdf
from ..formula_worker import Formula, FormulaWorker
from ..math_images import cached_formula
from ..thumbnails import cached_thumbnail, fetch_thumbnail
from ..titles import fetch_html_title
from ..storage import (
    BackupCapable,
    ClientState,
    ClientStateError,
    RepositoryError,
    TodoRepository,
    export_backup,
    list_backups,
    prune_backups,
    write_text_unique,
)
from . import formula_pictures
from .backlog_list_model import BacklogListModel, BacklogTodo
from .day_list_model import DayListModel
from .notes_session import NotesSession
from .resource_graph import ResourceGraphModel
from .document_search import DocumentSearch
from .open_questions import OpenQuestions
from .resource_list_model import ResourceListModel
from .tag_list_model import TagListModel
from .workspace_search import Snapshot, WorkspaceSearch

DAY_CHECK_INTERVAL_MS = 30_000
RECENT_COUNT = 4  # how many resources "Jump back in" offers, unless chosen otherwise
RECENT_COUNT_RANGE = (1, 10)


def _ids(values: list | None) -> list[TagId]:
    """QML hands numbers over as floats sometimes."""
    return [int(v) for v in values or ()]


def _downloads_folder() -> Path:
    downloads = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
    return Path(downloads) if downloads else Path.home()


def _math_folder() -> Path:
    cache = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.TempLocation)
    return Path(cache or ".") / "marginalia-math"


def _thumbnail_folder() -> Path:
    cache = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.TempLocation)
    return Path(cache or ".") / "marginalia-thumbnails"


class TodoController(QObject):
    """Actions on todos + the ``days`` model. Every write refreshes the model."""

    notify = Signal(str)  # short messages for the UI to show as a toast
    workspaceChanged = Signal()
    holidayLookChanged = Signal()
    backupSettingsChanged = Signal()
    workspaceFolderChanged = Signal()  # the active workspace's folder was moved
    todoOrderChanged = Signal()  # the sort order of the timeline or the backlog (or "done last")
    workspacesChanged = Signal()
    # Answer to fetchTitle: (url, page title or "", error message or "")
    titleLookup = Signal(str, str, str)
    resourceViewChanged = Signal()  # search text, tag filter, sort or the totals changed
    undoOffered = Signal(int, str)  # (token, message): show an "Undo" toast for something just deleted
    referencesChanged = Signal()  # resources or tags changed: rendered ``@{}`` / ``!{}`` text is stale
    # (resource id, name, path, page or 0 for where it was left): open this PDF in a tab
    pdfRequested = Signal(int, str, str, int)
    # (id, name, uri, page): open the notes tab of a resource that is not a PDF (no pages to scroll)
    notesRequested = Signal(int, str, str, int)
    videoRequested = Signal(int, str, str, int)  # (id, name, link, timestamp or 0)
    flowchartRequested = Signal(int, str, str)  # (id, name, path of its .canvas file)
    attachmentsChanged = Signal()  # a flowchart was made, attached or detached
    _presentationExported = Signal(int, str, str, str, int)  # (id, name, pdf, error, page)
    _annotationsConverted = Signal(int, str)  # (id, error)
    presentationAnnotationsReady = Signal(int)  # the notes and comments of this one can be read now
    _formulaDrawn = Signal(object, object)  # (its key, what render_formula gave), from the worker's thread
    formulasDrawn = Signal()  # formulas that formulaImage said were "waiting" can be shown now
    subTagsChanged = Signal()
    resourceTabsShouldClose = Signal(int)  # its PDF is about to be replaced: let go of the file
    thumbnailReady = Signal(str, str, str)  # (video link, picture file url or "", error)
    resourceStatusChanged = Signal(int, str)  # a resource was given a status by hand: (id, status)
    resourceRemoved = Signal(int)  # a resource is gone for good: close its PDF tab
    pdfScrollSpeedChanged = Signal()
    recentChanged = Signal()  # what was opened last, or where a PDF was left, changed
    tagRequested = Signal(int)  # a tag was clicked in some text: show it (the Resource graph)
    # A capture from outside (the browser extension, see ``handleLink``):
    captureReady = Signal(int, str, int)  # (resource id, note|question, seconds): its tab is open, open the box
    captureNeedsResource = Signal(str, str, str, int)  # (link, its title, note|question, seconds): nothing has that link yet

    def __init__(
        self,
        repo: TodoRepository,
        today: Callable[[], date] = date.today,  # injectable for tests
        parent: QObject | None = None,
        client_state: ClientState | None = None,  # local UI state; None = remember nothing
        data_dir: Path | None = None,  # where the PDFs of presentations go when a workspace has no folder
        export_presentation: Callable[[Path, Path], ExportResult] = export_pdf,  # injectable for tests
        convert_presentation: Callable[[Path, Path], ExportResult] = convert_to_pptx,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),  # injectable for tests
        text_index: Path | None = None,  # the index of the text inside documents; None = don't search in it
    ):
        super().__init__(parent)
        self._data_dir = data_dir
        self._export_presentation = export_presentation
        self._convert_presentation = convert_presentation
        self._converting: set[int] = set()  # old .ppt files being saved as .pptx right now
        self._annotation_state: dict[int, str] = {}  # for the debug info
        self._exporting: set[int] = set()  # presentations being turned into a PDF right now
        self._annotations_cache: dict[tuple[str, float], list[dict]] = {}
        self._formulas: dict[Formula, dict] = {}  # {"waiting": True}: being drawn
        self._formula_provider = False
        self._formula_lines: dict[tuple[str, float], tuple[float, int]] = {}
        self._formula_worker = FormulaWorker(
            _math_folder(), lambda key, drawn: self._formulaDrawn.emit(key, drawn))
        self._formulaDrawn.connect(self._keep_formula)
        # a text with several formulas is laid out again once for those drawn shortly after another
        self._formulas_timer = QTimer(self)
        self._formulas_timer.setSingleShot(True)
        self._formulas_timer.setInterval(60)
        self._formulas_timer.timeout.connect(self.formulasDrawn)
        self._repo = repo
        self._today = today
        self._now = now
        self._client = client_state
        self._removed_resources: set[int] = set()  # ids are never reused (AUTOINCREMENT)
        self._pdf_scroll_speed = self._load_pdf_scroll_speed()
        self._recent_count = self._load_recent_count()

        # Failures here abort startup (see app.py).
        self._workspaces = self._repo.list_workspaces()
        self._workspace_id: WorkspaceId = self._workspaces[0].id
        todos = self._repo.list_todos(self._workspace_id)
        # One planner per workspace, so a workspace remembers its pinned (missed) days
        # when you switch away and back.
        self._planners = {self._workspace_id: DayPlanner(self._today(), todos)}
        self._days = DayListModel(self)
        self._backlog = BacklogListModel(self)
        self._orders: dict[WorkspaceId, tuple[str, str, bool]] = {}  # see _todo_order
        self._show(todos)
        self._resources = ResourceListModel(self)
        self._tags = TagListModel(self)
        self._cards: dict[ResourceId, ResourceCard] = {}  # every resource, whatever the filter hides
        self._presentationExported.connect(self._on_presentation_exported)
        self._annotationsConverted.connect(self._on_annotations_converted)
        self._open_questions = OpenQuestions(
            repo,
            lambda: self._workspace_id,
            lambda: self._cards,
            self._offer_undo,
            parent=self,
            to_storage=self._to_storage,
        )
        self._open_questions.error.connect(self.notify)
        self._resource_graph = ResourceGraphModel(
            repo,
            lambda: self._workspace_id,
            lambda: self._cards,
            lambda: self._all_tags,
            parent=self,
            load_sorts=self._graph_sorts,
            save_sorts=self._save_graph_sorts,
        )
        self._resource_graph.error.connect(self.notify)
        self._text_index = text_index
        self._search = WorkspaceSearch(
            self._search_snapshot, self.openResourceAtPage, self.tagRequested.emit, text_index, parent=self)
        self._search.error.connect(self.notify)
        self._searchable: dict[ResourceId, str] = {}  # resource -> file, as last told to the search
        self._resource_names: dict[int, str] = {}  # for inline references in todo text
        self._tag_names: dict[int, str] = {}
        self._all_tags: list[Tag] = []  # with their parents (the model only has the tree order)
        self._references_revision = 0
        # Things that were just deleted and can still come back: token -> restore function. The UI
        # shows a toast per token and calls expireUndo() when it goes away, which forgets it.
        self._undo: dict[int, Callable[[], None]] = {}
        self._undo_ids = itertools.count(1)
        self._resource_query = ""  # library: filter by name
        self._resource_tag_filter: set[int] = set()  # library: only resources with one of these tags
        self._resource_sort = "recent"
        self._resource_total = 0  # resources in the workspace, before filtering
        self._refresh_resources()
        self._refresh_tags()

        # Handles the app being left open past midnight.
        self._day_timer = QTimer(self)
        self._day_timer.setInterval(DAY_CHECK_INTERVAL_MS)
        self._day_timer.timeout.connect(self.checkNewDay)
        self._day_timer.start()

    # ------------------------------------------------------------ properties
    @Property(QObject, constant=True)
    def days(self) -> DayListModel:
        return self._days

    @Property(QObject, constant=True)
    def backlog(self) -> BacklogListModel:
        """Todos without a date."""
        return self._backlog

    @Property(QObject, constant=True)
    def resources(self) -> ResourceListModel:
        return self._resources

    @Property(QObject, constant=True)
    def tags(self) -> TagListModel:
        return self._tags

    @Property(str, notify=resourceViewChanged)
    def resourceSort(self) -> str:
        return self._resource_sort

    @Property("QVariantList", notify=resourceViewChanged)
    def resourceTagFilter(self) -> list[int]:
        return sorted(self._resource_tag_filter)

    @Property(int, notify=resourceViewChanged)
    def resourceTotal(self) -> int:
        """How many resources the workspace has, whatever the filter hides."""
        return self._resource_total

    @Property(bool, notify=resourceViewChanged)
    def resourceFilterActive(self) -> bool:
        return bool(self._resource_query.strip() or self._resource_tag_filter)

    @Property(int, notify=referencesChanged)
    def referencesRevision(self) -> int:
        """Changes whenever a resource or tag name may have changed; bind rendered text to it."""
        return self._references_revision

    @Property("QVariantList", notify=workspacesChanged)
    def workspaces(self) -> list[dict]:
        return [{"id": w.id, "name": w.name} for w in self._workspaces]

    @Property(int, notify=workspaceChanged)
    def currentWorkspaceId(self) -> WorkspaceId:
        return self._workspace_id

    @Property("QVariantList", notify=recentChanged)
    def recentResources(self) -> list[dict]:
        """The resources opened last ("Jump back in"): id, name, kind, the page a PDF was left on
        (0: none) and when it was opened ("2 h ago")."""
        now = self._now()
        rows = []
        for card in recently_used(list(self._cards.values()), self._recent_count):
            page = self.lastPdfPage(card.id) if card.kind in ("pdf", "powerpoint") else 0
            rows.append({"id": card.id, "name": card.name, "kind": card.kind,
                         "page": page if page > 1 else 0, "when": time_ago(card.last_used_at, now)})
        return rows

    @Property(bool, constant=True)
    def canBackup(self) -> bool:
        """Lets QML hide the Export button for storage that can't be backed up."""
        return isinstance(self._repo, BackupCapable)

    # ------------------------------------------------------ workspace actions
    @Slot(int)
    def setWorkspace(self, workspace_id: WorkspaceId) -> None:
        """Switch the active workspace and load its todos."""
        if workspace_id == self._workspace_id or not any(
            w.id == workspace_id for w in self._workspaces
        ):
            return
        todos = self._fetch(workspace_id)
        if todos is None:
            return  # stay on the current workspace
        today = self._today()
        planner = self._planners.get(workspace_id)
        if planner is None:
            planner = self._planners[workspace_id] = DayPlanner(today, todos)
        elif planner.today != today:
            planner.roll_over(today, todos)  # the day changed while this workspace was inactive
        self._workspace_id = workspace_id
        self._show(todos, planner)
        self._resource_query = ""
        self._resource_tag_filter.clear()
        self._refresh_resources()
        self._refresh_tags()
        self._open_questions.select(-1)
        self._open_questions.refresh()
        self.workspaceChanged.emit()
        self.todoOrderChanged.emit()  # every workspace has its own

    @Slot(str, str)
    def createWorkspace(self, name: str, folder: str = "") -> None:
        """Add a workspace and switch to it. A workspace needs a folder (made if it isn't there):
        the files of its resources live there (see ``retargetWorkspaceFolder`` for changing it)."""
        name = name.strip()
        folder = folder.strip()
        if not name:
            return
        if not folder:
            self.notify.emit("Choose a folder for the workspace")
            return
        if any(w.name.casefold() == name.casefold() for w in self._workspaces):
            self.notify.emit(f"A workspace named \"{name}\" already exists")
            return
        try:
            Path(folder).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self.notify.emit(f"Couldn't use that folder: {exc}")
            return
        try:
            workspace = self._repo.create_workspace(name)
        except RepositoryError as exc:
            self.notify.emit(f"Couldn't create workspace: {exc}")
            return
        if self._client is not None:
            try:
                self._client.set_workspace_setting(workspace.id, self.RESOURCE_FOLDER_KEY, folder)
            except ClientStateError as exc:
                self.notify.emit(f"Couldn't save the workspace folder: {exc}")
        self._workspaces.append(workspace)
        self.workspacesChanged.emit()
        self.setWorkspace(workspace.id)

    @Slot(str)
    def renameWorkspace(self, name: str) -> None:
        """Rename the active workspace."""
        name = name.strip()
        current = self._workspace_id
        if not name or any(w.id == current and w.name == name for w in self._workspaces):
            return
        if any(w.id != current and w.name.casefold() == name.casefold() for w in self._workspaces):
            self.notify.emit(f"A workspace named \"{name}\" already exists")
            return
        try:
            self._repo.rename_workspace(current, name)
        except RepositoryError as exc:
            self.notify.emit(f"Couldn't rename workspace: {exc}")
            return
        self._workspaces = [replace(w, name=name) if w.id == current else w for w in self._workspaces]
        self.workspacesChanged.emit()

    @Slot()
    def deleteWorkspace(self) -> None:
        """Delete the active workspace and all its todos, then open another one."""
        if len(self._workspaces) <= 1:
            self.notify.emit("You can't delete the only workspace")
            return
        doomed = self._workspace_id
        target = next(w for w in self._workspaces if w.id != doomed)
        if self._fetch(target.id) is None:
            return  # can't open the next workspace, so don't delete this one
        doomed_resources = list(self._cards)  # the active workspace's resources go with it
        doomed_pdfs = [(c, doomed) for c in self._cards.values() if c.kind == "powerpoint"]
        try:
            self._repo.delete_workspace(doomed)
        except RepositoryError as exc:
            self.notify.emit(f"Couldn't delete workspace: {exc}")
            return
        self._workspaces = [w for w in self._workspaces if w.id != doomed]
        self._planners.pop(doomed, None)
        self._orders.pop(doomed, None)
        for card, workspace_id in doomed_pdfs:  # (before its folder setting is forgotten below)
            self._delete_presentation_pdf(card, workspace_id)
        if self._client is not None:
            try:
                self._client.forget_workspace(doomed)
            except ClientStateError:
                pass
        self.setWorkspace(target.id)
        self.workspacesChanged.emit()
        for resource_id in doomed_resources:
            self._forget_resource(resource_id)
            self.resourceRemoved.emit(resource_id)

    # ------------------------------------------------------ resource actions
    @Slot(str)
    def setResourceQuery(self, query: str) -> None:
        """Library search: keep resources whose name contains ``query``."""
        self._resource_query = query
        self._refresh_resources()

    @Slot(str)
    def setResourceSort(self, sort: str) -> None:
        if sort in SORTS:
            self._resource_sort = sort
            self._refresh_resources()

    @Slot(int)
    def toggleResourceTag(self, tag_id: TagId) -> None:
        """Library filter: select / unselect a tag."""
        self._resource_tag_filter ^= {tag_id}
        self._refresh_resources()

    @Slot()
    def clearResourceTagFilter(self) -> None:
        self._resource_tag_filter.clear()
        self._refresh_resources()

    @Property(bool, notify=subTagsChanged)
    def hasSubTags(self) -> bool:
        """At least one tag of the workspace is a sub-tag."""
        return any(t.parent_id is not None for t in self._all_tags)

    @Slot(str, int, int, result=int)
    def createTag(self, name: str, parent_id: int = -1, color: int = -1) -> int:
        """A new tag; ``parent_id`` >= 0 makes it a sub-tag of that tag. A top-level tag gets
        ``color`` (a palette index), or the first colour not taken yet when that is -1. Returns its
        id, or -1 when nothing was made (no name, the name is taken, the database refused)."""
        name = name.strip()
        if not name:
            return -1
        if any(t.name.casefold() == name.casefold() for t in self._tags.rows):
            self.notify.emit(f"A tag named \"{name}\" already exists")
            return -1
        try:
            own = (color if color >= 0 else free_color(self._all_tags)) if parent_id < 0 else None
            tag = self._repo.create_tag(self._workspace_id, name, parent_id if parent_id >= 0 else None, own)
        except RepositoryError as exc:
            self.notify.emit(f"Couldn't create tag: {exc}")
            return -1
        self._refresh_tags()
        return tag.id

    @Slot(result=int)
    def suggestTagColor(self) -> int:
        """The colour a new top-level tag starts with: the first one no top-level tag has yet."""
        return free_color(self._all_tags)

    @Slot(int, result=int)
    def tagColor(self, tag_id: TagId) -> int:
        """The colour (palette index) a tag is shown in; a sub-tag's is its top tag's."""
        return tag_colors(self._all_tags).get(tag_id, 0)

    @Slot(int, result="QVariantList")
    def tagChoicesIn(self, workspace_id: WorkspaceId) -> list[dict]:
        """Every tag of a workspace (any, not only the open one), in tree order: for picking tags
        for a resource that is about to be made there."""
        if workspace_id == self._workspace_id:
            return self.tagParentChoices(-1)
        try:
            tags = self._repo.list_tags(workspace_id)
        except RepositoryError as exc:
            self.notify.emit(f"Couldn't load the tags: {exc}")
            return []
        return [{"id": r.id, "name": r.name, "depth": r.depth, "path": r.path, "family": r.family}
                for r in label_rows(tags)]

    @Slot(int, str, result=int)
    def createTagIn(self, workspace_id: WorkspaceId, name: str) -> int:
        """A new top-level tag in a workspace (any, not only the open one). Returns its id, or -1."""
        if workspace_id == self._workspace_id:
            return self.createTag(name, -1)
        name = name.strip()
        if not name:
            return -1
        try:
            if any(t.name.casefold() == name.casefold() for t in self._repo.list_tags(workspace_id)):
                self.notify.emit(f"A tag named \"{name}\" already exists")
                return -1
            return self._repo.create_tag(workspace_id, name, None, free_color(self._repo.list_tags(workspace_id))).id
        except RepositoryError as exc:
            self.notify.emit(f"Couldn't create tag: {exc}")
            return -1

    @Slot(int, str, int)
    def updateTag(self, tag_id: TagId, name: str, parent_id: int = -1, color: int = -1) -> None:
        """Rename a tag, put it below ``parent_id`` (-1: top level) and give a top-level tag
        ``color`` (-1: leave it), as one change."""
        name = name.strip()
        current = next((t for t in self._all_tags if t.id == tag_id), None)
        if not name or current is None:
            return
        if any(t.id != tag_id and t.name.casefold() == name.casefold() for t in self._tags.rows):
            self.notify.emit(f"A tag named \"{name}\" already exists")
            return
        parent = parent_id if parent_id >= 0 else None
        try:
            if name != current.name:
                self._repo.rename_tag(tag_id, name)
            if parent != current.parent_id:
                self._repo.set_tag_parent(tag_id, parent)
            if parent is None and color >= 0 and color != current.color:
                self._repo.set_tag_color(tag_id, color)
        except RepositoryError as exc:
            self.notify.emit(f"Couldn't save tag: {exc}")
            self._refresh_tags()
            return
        self._refresh_tags()
        self._refresh_resources()

    @Slot(int, result="QVariantList")
    def tagParentChoices(self, tag_id: TagId = -1) -> list[dict]:
        """Where a tag may go, in tree order: every tag but itself and its own sub-tags
        (-1: a tag that is not made yet)."""
        rows = valid_parents(self._all_tags, tag_id if tag_id >= 0 else None)
        return [{"id": r.id, "name": r.name, "depth": r.depth, "path": r.path, "family": r.family}
                for r in rows]

    @Slot(int)
    def deleteTag(self, tag_id: TagId) -> None:
        self._resource_tag_filter.discard(tag_id)
        try:
            self._repo.delete_tag(tag_id)
        except RepositoryError as exc:
            self.notify.emit(f"Couldn't delete tag: {exc}")
            return
        self._refresh_tags()
        self._refresh_resources()  # cards carry their tag ids

    @Slot(str, result=str)
    def suggestName(self, uri: str) -> str:
        """A name taken from the link or path itself (instant, no network)."""
        return suggest_name(uri)

    @Slot(str)
    def fetchTitle(self, url: str) -> None:
        """Look up a web page title in the background; the answer arrives as ``titleLookup``."""
        threading.Thread(target=self._fetch_title, args=(url,), daemon=True).start()

    @Slot(str, result=int)
    def timestampOf(self, text: str) -> int:
        """What was typed as a timestamp, in seconds (at least 1), or -1 when it is none."""
        position = position_of(text)
        return -1 if position is None else position

    @Slot(int, result=str)
    def timestampLabel(self, seconds: int) -> str:
        return format_timestamp(seconds)

    @Slot(str, int)
    def openVideoAt(self, uri: str, seconds: int) -> None:
        """Watch a video from ``seconds`` on (a YouTube video; any other link just opens)."""
        self.openResource(link_at(uri, seconds))

    @Slot(str, result=str)
    def thumbnailFor(self, uri: str) -> str:
        """The preview picture of a video as a file url when it is already downloaded, else ""
        and it is fetched in the background: the answer arrives as ``thumbnailReady``."""
        video_id = youtube_video_id(uri)
        if video_id is None:
            QTimer.singleShot(0, lambda: self.thumbnailReady.emit(uri, "", "no preview for this link"))
            return ""
        hit = cached_thumbnail(video_id, _thumbnail_folder())
        if hit is not None:
            return QUrl.fromLocalFile(str(hit)).toString()
        threading.Thread(target=self._fetch_thumbnail, args=(uri, video_id), daemon=True).start()
        return ""

    def _fetch_thumbnail(self, uri: str, video_id: str) -> None:
        result = fetch_thumbnail(video_id, _thumbnail_folder())
        url = QUrl.fromLocalFile(str(result.path)).toString() if result.path else ""
        self.thumbnailReady.emit(uri, url, result.error)

    def _fetch_title(self, url: str) -> None:
        result = fetch_html_title(url)
        self.titleLookup.emit(url, result.title or "", result.error or "")

    @Slot(str, result=bool)
    def isInWorkspaceFolder(self, path: str) -> bool:
        """Is this file inside the active workspace's folder? (Without a folder: yes, there is
        nowhere to move it to.)"""
        folder = self.defaultResourceFolder()
        return not folder or is_inside(path, folder)

    def _move_into_workspace_folder(self, path: str, quiet: bool = False) -> str | None:
        """Cut the file and paste it in the workspace's folder. Returns its new path, or None when
        it stayed where it was (with a message why, unless ``quiet``)."""
        folder = self.defaultResourceFolder()
        source = Path(path)
        if not folder or not source.is_file() or is_inside(path, folder):
            return None
        target = Path(folder) / source.name
        if target.exists():
            if not quiet:
                self.notify.emit(
                    f"\"{source.name}\" is already in the workspace folder: the file was left where it was"
                )
            return None
        try:
            Path(folder).mkdir(parents=True, exist_ok=True)
            shutil.move(str(source), str(target))  # also across drives
        except OSError as exc:
            if not quiet:
                self.notify.emit(f"Couldn't move the file to the workspace folder: {exc}")
            return None
        return str(target)

    # ---- importing many files at once ----
    @staticmethod
    def _as_path(value: str) -> str:
        """A path from QML: a ``file:///`` url (a drop, a file dialog) or a native path."""
        value = str(value).strip()
        if value.lower().startswith("file:"):
            return QDir.toNativeSeparators(QUrl(value).toLocalFile())
        return value

    @Slot("QVariantList", "QVariantList", result="QVariantList")
    def previewImport(self, paths: list, already_listed: list) -> list:
        """The rows of the import list for these files and folders (a folder brings the files in
        it): {path, name, kind, folder, duplicate}. ``duplicate``: already a resource of this
        workspace, or already in the list."""
        existing = [c.uri for c in self._cards.values() if c.is_path]
        items = plan_import(
            [self._as_path(p) for p in paths], existing, [self._as_path(p) for p in already_listed]
        )
        return [{"path": i.path, "name": i.name, "kind": i.kind, "folder": i.folder,
                 "duplicate": i.status == DUPLICATE} for i in items]

    @Slot("QVariantList", "QVariantList", bool, result="QVariantMap")
    def importResources(self, items: list, tag_ids: list | None = None, move_file: bool = False) -> dict:
        """Make a resource of every item ({path, name}) with the same tags. With ``move_file``
        the files outside the workspace's folder are moved into it (one that can't be, because
        of a file with that name there, stays where it is). Returns {added, failed, moved}."""
        tags = _ids(tag_ids)
        added = failed = moved = 0
        for item in items:
            path = self._as_path(item.get("path", ""))
            name = str(item.get("name", "")).strip() or suggest_name(path)
            if not path or not is_local_path(path) or not Path(path).is_file():
                failed += 1
                continue
            uri = path
            if move_file:
                target = self._move_into_workspace_folder(path, quiet=True)
                if target is not None:
                    uri = target
                    moved += 1
            try:
                self._repo.add_resource(self._workspace_id, uri, name, tags)
            except RepositoryError:
                failed += 1
                if uri != path:  # nothing was added: put the file back
                    try:
                        shutil.move(uri, path)
                        moved -= 1
                    except OSError:
                        pass
                continue
            added += 1
        self._refresh_resources()
        text = f"Imported {added} resource{'s' if added != 1 else ''}"
        self.notify.emit(text + (f" ({failed} failed)" if failed else ""))
        return {"added": added, "failed": failed, "moved": moved}

    @Slot(str, str, "QVariantList", bool, result=str)
    def addResource(
        self, uri: str, name: str, tag_ids: list | None = None, move_file: bool = False
    ) -> str:
        """Create a resource. With ``move_file`` a file outside the workspace's folder is moved
        into it. Returns the name to use for it in ``@{...}`` references, or "" when nothing was
        created."""
        uri = uri.strip()
        if not self._valid_resource(uri, name):
            return ""
        original = uri
        if move_file and is_local_path(uri):
            moved = self._move_into_workspace_folder(uri)
            if moved is not None:
                uri = moved
        try:
            self._repo.add_resource(self._workspace_id, uri, name.strip(), _ids(tag_ids))
        except RepositoryError as exc:
            if uri != original:  # nothing was added: put the file back
                try:
                    shutil.move(uri, original)
                except OSError:
                    pass
            self.notify.emit(f"Couldn't add resource: {exc}")
            return ""
        self._refresh_resources()
        return sanitize_name(name.strip())

    @Slot(int, str, str, "QVariantList")
    def updateResource(
        self, resource_id: ResourceId, uri: str, name: str, tag_ids: list | None = None
    ) -> None:
        uri = uri.strip()
        if not self._valid_resource(uri, name):
            return
        try:
            self._repo.update_resource(resource_id, uri, name.strip(), _ids(tag_ids))
        except RepositoryError as exc:
            self.notify.emit(f"Couldn't update resource: {exc}")
            return
        self._refresh_resources()

    @Slot(int, str, result=bool)
    def renameResource(self, resource_id: ResourceId, name: str) -> bool:
        """Only another name: what it points at and its tags stay as they are."""
        card = self._cards.get(resource_id)
        name = name.strip()
        if card is None or not name:
            return False
        try:
            self._repo.update_resource(resource_id, card.uri, name, list(card.tag_ids))
        except RepositoryError as exc:
            self.notify.emit(f"Couldn't rename it: {exc}")
            return False
        self._refresh_resources()
        return True

    @Property(QObject, constant=True)
    def resourceGraph(self) -> ResourceGraphModel:
        return self._resource_graph

    @Property(QObject, constant=True)
    def openQuestions(self) -> OpenQuestions:
        return self._open_questions

    # ------------------------------------------------------------ presentations
    @Property(QObject, constant=True)
    def search(self) -> WorkspaceSearch:
        """State of the search overlay (Space)."""
        return self._search

    def _search_snapshot(self) -> Snapshot:
        resources, tags = self._resource_names, self._tag_names  # (replaced when they change, never edited)
        return Snapshot(
            self._repo.search_source(self._workspace_id), self._cards, self._all_tags,
            lambda kind, ref_id: (resources if kind == "resource" else tags).get(ref_id),
            self._searchable_files())

    def _searchable_files(self) -> dict[ResourceId, str]:
        """The file with the text of each document: a PDF, the PDF of a presentation, a flowchart."""
        return {c.id: str(self._presentation_pdf(c)) if c.kind == "powerpoint" else c.uri
                for c in self._cards.values() if c.kind in ("pdf", "powerpoint", "flowchart") and not c.missing}

    @Slot(int, result="QVariantMap")
    def todoPlace(self, todo_id: TodoId) -> dict:
        """Where a todo is on the Overview: {"list": "timeline" | "backlog", "row"}. {} (and a message
        saying why) when it isn't there: done long ago, or further ahead than the timeline goes."""
        row = self._days.index_of(lambda day: any(t["id"] == todo_id for t in day.todos))
        if row >= 0:
            return {"list": "timeline", "row": row}
        row = self._backlog.index_of(lambda todo: todo.id == todo_id)
        if row >= 0:
            return {"list": "backlog", "row": row}
        todo = next((t for t in self._fetch(self._workspace_id) or [] if t.id == todo_id), None)
        if todo is None:
            self.notify.emit("That todo is not there any more")
        else:
            when = "in the backlog" if todo.day is None else f"on {todo.day.day} {todo.day:%b %Y}"
            self.notify.emit(f"That todo is {'done' if todo.done else 'planned'} {when}, which the Overview doesn't show")
        return {}

    def _presentation_pdf(self, card: ResourceCard, workspace_id: WorkspaceId | None = None) -> Path:
        """Where the PDF of a presentation lives: in the folder of its workspace (the default
        resource folder), else in the app's data folder; named like the presentation."""
        workspace_id = self._workspace_id if workspace_id is None else workspace_id
        name = pdf_file_name(card.uri)
        folder = self._resource_folder_of(workspace_id)
        if folder:
            try:
                Path(folder).mkdir(parents=True, exist_ok=True)
                return Path(folder) / name
            except OSError:
                pass  # a folder that can't be used: fall back to the data folder
        base = self._data_dir if self._data_dir is not None else Path(tempfile.gettempdir())
        return base / "presentations" / f"workspace-{workspace_id}" / name

    def _open_presentation(self, card: ResourceCard, page: int = 0) -> None:
        """Show a presentation as the PDF PowerPoint makes of it: made now when there is none yet
        or the presentation is newer, else the one that is there."""
        if card.id in self._exporting:
            self.notify.emit(f"Still preparing \"{card.name}\"...")
            return
        pdf = self._presentation_pdf(card)
        try:
            presentation_modified = os.path.getmtime(card.uri)
            pdf_modified = os.path.getmtime(pdf) if pdf.is_file() else None
        except OSError:
            self.notify.emit(f"File not found: {card.name}")
            return
        if not export_needed(pdf_modified, presentation_modified):
            self._show_presentation(card.id, card.name, str(pdf), page)
            return
        self._exporting.add(card.id)
        self.resourceTabsShouldClose.emit(card.id)  # an open tab keeps the old PDF locked
        self.notify.emit(f"Preparing \"{card.name}\" with PowerPoint...")
        threading.Thread(target=self._export, args=(card, pdf, page), daemon=True).start()

    def _export(self, card: ResourceCard, pdf: Path, page: int) -> None:
        result = self._export_presentation(Path(card.uri), pdf)
        self._presentationExported.emit(card.id, card.name, str(pdf), result.error, page)

    def _on_presentation_exported(self, resource_id: int, name: str, pdf: str, error: str, page: int) -> None:
        self._exporting.discard(resource_id)
        if error:
            self.notify.emit(
                f"Couldn't export \"{name}\" with PowerPoint ({error}). Export it to PDF yourself "
                "(File > Export > PDF) and add that PDF as a new resource."
            )
        elif resource_id in self._removed_resources:  # deleted while it was being made
            Path(pdf).unlink(missing_ok=True)
        elif resource_id in self._cards:  # (not: another workspace is open by now)
            self._show_presentation(resource_id, name, pdf, page)

    def _show_presentation(self, resource_id: int, name: str, pdf: str, page: int) -> None:
        # The tab is the PDF viewer on the PDF, but its notes belong to the presentation.
        self.pdfRequested.emit(resource_id, name, pdf, page)

    def _delete_presentation_pdf(self, card: ResourceCard, workspace_id: WorkspaceId | None = None) -> None:
        if card.kind == "powerpoint":
            self._delete_file_soon(self._presentation_pdf(card, workspace_id), card.name)

    def _delete_file_soon(self, path: Path, name: str, tries: int = 20) -> None:
        """Delete a file; if a viewer tab that is just closing still has it open, try again shortly."""
        try:
            path.unlink(missing_ok=True)
        except OSError as exc:
            if tries > 0:
                QTimer.singleShot(300, lambda: self._delete_file_soon(path, name, tries - 1))
            else:
                self.notify.emit(f"Couldn't delete the PDF of \"{name}\": {exc}")

    # --- speaker notes and comments of a presentation
    def _converted_pptx(self, card: ResourceCard) -> Path:
        """Where the .pptx copy of an old .ppt lives (made by PowerPoint, see below)."""
        base = self._data_dir if self._data_dir is not None else Path(tempfile.gettempdir())
        return base / "presentations" / "converted" / f"{card.id}.pptx"

    @staticmethod
    def _modified(path: Path) -> float | None:
        try:
            return os.path.getmtime(path)
        except OSError:
            return None

    def _annotation_file(self, card: ResourceCard) -> Path | None:
        """The file the notes and comments are read from: the presentation itself, or for an old
        .ppt (a binary format) the .pptx copy PowerPoint made of it. None until that copy exists."""
        if not is_legacy_format(card.uri):
            return Path(card.uri)
        copy, original = self._converted_pptx(card), self._modified(Path(card.uri))
        modified = self._modified(copy)
        if original is not None and modified is not None and modified >= original:
            return copy
        return None

    def _convert_for_annotations(self, card: ResourceCard) -> None:
        if card.id in self._converting:
            return
        self._converting.add(card.id)
        self._annotation_state[card.id] = "converting the old .ppt with PowerPoint..."
        threading.Thread(target=self._convert, args=(card,), daemon=True).start()

    def _convert(self, card: ResourceCard) -> None:
        result = self._convert_presentation(Path(card.uri), self._converted_pptx(card))
        self._annotationsConverted.emit(card.id, result.error)

    def _on_annotations_converted(self, resource_id: int, error: str) -> None:
        self._converting.discard(resource_id)
        if error:
            self._annotation_state[resource_id] = f"conversion failed: {error}"
            card = self._cards.get(resource_id)
            name = card.name if card else "the presentation"
            self.notify.emit(f"Couldn't read the notes and comments of \"{name}\": {error}")
        else:
            self._annotation_state[resource_id] = "converted"
            self.presentationAnnotationsReady.emit(resource_id)

    def _slide_annotations(self, card: ResourceCard) -> list[dict]:
        source = self._annotation_file(card)
        modified = self._modified(source) if source is not None else None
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

    @Slot(int, result="QVariantList")
    def presentationAnnotations(self, resource_id: ResourceId) -> list[dict]:
        """The speaker notes and comments of a presentation, per slide that has some:
        {slide, notes, comments: [{author, text, created, isReply}]}. [] for anything else.

        An old .ppt can only be read by PowerPoint: it is saved as a .pptx copy in the background,
        and ``presentationAnnotationsReady`` says when to ask again."""
        card = self._cards.get(resource_id)
        if card is None or card.kind != "powerpoint" or self._modified(Path(card.uri)) is None:
            return []
        if self._annotation_file(card) is None:
            self._convert_for_annotations(card)
            return []
        return self._slide_annotations(card)

    @Slot(int, result=bool)
    def isPresentation(self, resource_id: ResourceId) -> bool:
        card = self._cards.get(resource_id)
        return card is not None and card.kind == "powerpoint"

    @Slot(int, result=str)
    def presentationDebugInfo(self, resource_id: ResourceId) -> str:
        """Everything about how a presentation is shown, as text for a "what is going on" dialog."""
        card = self._cards.get(resource_id)
        if card is None or card.kind != "powerpoint":
            return "This resource is not a presentation."
        source = Path(card.uri)
        pdf = self._presentation_pdf(card)

        def stamp(path: Path) -> str:
            modified = self._modified(path)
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
            f"  {'up to date' if not export_needed(self._modified(pdf), self._modified(source) or 0) else 'older than the presentation (it is made again on the next open)'}",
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

    # ------------------------------------------------------------ opening resources
    # ------------------------------------------------------------ captures from outside
    @Slot(str)
    def handleLink(self, link: str) -> None:
        """A ``marginalia://`` link the app was asked to open (by the browser extension, through
        Windows): a note or question to write about a page, at a moment of it."""
        capture = parse_capture(link)
        if capture is None:
            self.notify.emit("Marginalia was asked to open a link it doesn't understand")
            return
        self.capture(capture.kind, capture.url, capture.seconds, capture.title)

    @Slot(str, str, int)
    @Slot(str, str, int, str)
    def capture(self, kind: str, url: str, seconds: int, title: str = "") -> None:
        """Write a note (or ask a question) about ``url`` at ``seconds``: open the tab of the
        resource with that link, in whatever workspace it is (``captureReady``), or ask for the
        resource to be made first when there is none (``captureNeedsResource``, with ``title`` as
        the name to suggest)."""
        found = self._find_resource_by_link(url)
        if found is None:
            self.captureNeedsResource.emit(url, title, kind, seconds)
            return
        workspace_id, resource_id = found
        if workspace_id != self._workspace_id:
            self.setWorkspace(workspace_id)
        card = self._cards.get(resource_id)
        if card is None:
            return
        self._open(resource_id, seconds if card.kind == "video" else 0, launch=False)
        self.captureReady.emit(resource_id, kind, seconds if card.kind == "video" else 0)

    def _find_resource_by_link(self, url: str) -> tuple[WorkspaceId, ResourceId] | None:
        """The resource with this link (the same video, for YouTube): in the active workspace
        first, then in the others."""
        for card in self._cards.values():
            if same_page(card.uri, url):
                return self._workspace_id, card.id
        for workspace in self._workspaces:
            if workspace.id == self._workspace_id:
                continue
            try:
                resources = self._repo.list_resources(workspace.id)
            except RepositoryError:
                continue
            for resource in resources:
                if same_page(resource.uri, url):
                    return workspace.id, resource.id
        return None

    @Slot(int, result="QVariantMap")
    def resourceInfo(self, resource_id: ResourceId) -> dict:
        """One resource of the active workspace, for its context menu wherever it is shown (the
        library, "Jump back in", its own tab): {} when it isn't there (any more)."""
        card = self._cards.get(resource_id)
        if card is None:
            return {}
        return {"id": card.id, "name": card.name, "uri": card.uri, "kind": card.kind,
                "isPath": card.is_path, "missing": card.missing, "tagIds": list(card.tag_ids),
                "status": card.status,
                "attachedTo": card.attached_to if card.attached_to in self._cards else -1}

    @Slot(int)
    def openResourceById(self, resource_id: ResourceId) -> None:
        """Open a resource like clicking its card in the library: its tab, and a file the app
        cannot show (a Word file...) also in its own program. A web link only gets its tab: that
        has an "Open link" button, so the page isn't opened before you ask for it."""
        self._open(resource_id, 0, launch=True)

    @Slot(int, int)
    def openResourceAtPage(self, resource_id: ResourceId, page: int) -> None:
        """Open a resource's tab at ``page`` (0: wherever it was left). Nothing is launched outside
        the app."""
        self._open(resource_id, page, launch=False)

    def _open(self, resource_id: ResourceId, page: int, launch: bool) -> None:
        """The one place that decides which tab a resource opens in. A PDF shows its pages, a
        presentation the PDF PowerPoint makes of it, a video its own page, anything else a notes
        tab (where the page of a note is typed in)."""
        card = self._cards.get(resource_id)  # not the library's rows: a search may hide it there
        if card is None:
            self.notify.emit("That resource is not in this workspace any more")
            return
        if card.missing:
            self.notify.emit(f"File not found: {card.name}")
            return
        self.touchResource(card.id)  # re-sorts the library; `card` is already in hand
        if card.kind == "pdf":
            self.pdfRequested.emit(card.id, card.name, card.uri, page)
        elif card.kind == "powerpoint":
            self._open_presentation(card, page)
        elif card.kind == "video":
            self.videoRequested.emit(card.id, card.name, card.uri, page)
        elif card.kind == "flowchart":
            self.flowchartRequested.emit(card.id, card.name, card.uri)
        else:
            self.notesRequested.emit(card.id, card.name, card.uri, page)
            if launch and card.is_path:
                self.openResource(card.uri)

    # ------------------------------------------------------------ flowcharts
    # A flowchart is a resource whose file (.canvas, JSON Canvas) holds the whole chart; the
    # database only knows the file and which document it is attached to. See core/flowchart.py.
    def _flowchart_folder(self) -> Path:
        """Where new flowcharts go: the workspace's folder, else the app's data folder."""
        folder = self._resource_folder_of(self._workspace_id)
        if folder:
            return Path(folder)
        base = self._data_dir if self._data_dir is not None else Path(tempfile.gettempdir())
        return base / "flowcharts" / f"workspace-{self._workspace_id}"

    @Slot(int, result="QVariantMap")
    def loadFlowchart(self, resource_id: ResourceId) -> dict:
        """{"ok", "error", "nodes", "edges"} of a flowchart resource (see Flowchart.to_view)."""
        card = self._cards.get(resource_id)
        if card is None or card.kind != "flowchart":
            return {"ok": False, "error": "This flowchart is not in this workspace any more"}
        try:
            text = Path(card.uri).read_text(encoding="utf-8-sig")
            chart = parse_flowchart(text)
        except OSError as exc:
            return {"ok": False, "error": f"Couldn't read the file: {exc.strerror or exc}"}
        except FlowchartError as exc:
            return {"ok": False, "error": f"The file is not a flowchart: {exc}"}
        return {"ok": True, "error": "", **chart.to_view()}

    @Slot(int, "QVariantMap", result=bool)
    def saveFlowchart(self, resource_id: ResourceId, data: dict) -> bool:
        """Write the chart as the view has it. Written to a file next to it first and then moved
        over it, so a crash halfway never leaves half a file."""
        card = self._cards.get(resource_id)
        if card is None or card.kind != "flowchart":
            return False
        try:
            text = dump_flowchart(flowchart_from_view(data))
        except FlowchartError as exc:
            self.notify.emit(f"Couldn't save the flowchart: {exc}")
            return False
        target = Path(card.uri)
        temporary = target.with_name(target.name + ".saving")
        try:
            temporary.write_text(text, encoding="utf-8", newline="\n")
            os.replace(temporary, target)
        except OSError as exc:
            temporary.unlink(missing_ok=True)
            self.notify.emit(f"Couldn't save the flowchart: {exc.strerror or exc}")
            return False
        return True

    @Slot()
    def copyFlowchartPrompt(self) -> None:
        """Put the instructions for an AI on the clipboard: paste them with the document's text
        into a chat, then paste its answer back with pasteFlowchart."""
        QGuiApplication.clipboard().setText(FLOWCHART_AI_PROMPT)
        self.notify.emit("Copied: give this to an AI together with the document")

    @Slot(result="QVariantMap")
    def pasteFlowchart(self) -> dict:
        """The flowchart on the clipboard (what an AI answered), as loadFlowchart gives it. An
        answer with text or a code fence around the JSON is fine too."""
        text = QGuiApplication.clipboard().text().strip()
        start, end = text.find("{"), text.rfind("}")
        if start < 0 or end < start:
            self.notify.emit("The clipboard has no flowchart (JSON Canvas) in it")
            return {"ok": False}
        try:
            chart = parse_flowchart(text[start : end + 1])
        except FlowchartError as exc:
            self.notify.emit(f"The clipboard has no flowchart in it: {exc}")
            return {"ok": False}
        if not chart.nodes:
            self.notify.emit("The flowchart on the clipboard has no nodes")
            return {"ok": False}
        return {"ok": True, **chart.to_view()}

    @Slot(str, int, result=int)
    def createFlowchart(self, name: str, attach_to: int = -1) -> int:
        """Make an empty flowchart (its file in the workspace's folder), attached to a document
        when ``attach_to`` is one (it starts with that document's tags), and open it. Returns its
        id, or -1."""
        document = self._cards.get(attach_to)
        name = name.strip() or "Flowchart"
        try:
            path = write_text_unique(
                self._flowchart_folder(), safe_file_name(name, FLOWCHART_SUFFIX),
                dump_flowchart(Flowchart()),
            )
        except OSError as exc:
            self.notify.emit(f"Couldn't make the flowchart file: {exc.strerror or exc}")
            return -1
        try:
            resource = self._repo.add_resource(
                self._workspace_id, str(path), name, list(document.tag_ids) if document else [])
            if document is not None:
                self._repo.set_resource_attachment(resource.id, attach_to)
        except RepositoryError as exc:
            path.unlink(missing_ok=True)
            self.notify.emit(f"Couldn't add the flowchart: {exc}")
            return -1
        self._refresh_resources()
        self.attachmentsChanged.emit()
        self._open(resource.id, 0, launch=False)
        return resource.id

    @Slot(int, result="QVariantList")
    def flowchartsOf(self, resource_id: ResourceId) -> list[dict]:
        """The flowcharts attached to a document: [{"id", "name", "missing"}], by name."""
        charts = [c for c in self._cards.values()
                  if c.kind == "flowchart" and c.attached_to == resource_id]
        charts.sort(key=lambda c: c.name.casefold())
        return [{"id": c.id, "name": c.name, "missing": c.missing} for c in charts]

    @Slot(result="QVariantList")
    def documentChoices(self) -> list[dict]:
        """What a flowchart can be attached to: the PDFs and presentations, by name."""
        docs = [c for c in self._cards.values() if c.kind in DOCUMENT_KINDS]
        docs.sort(key=lambda c: c.name.casefold())
        return [{"id": c.id, "name": c.name, "kind": c.kind} for c in docs]

    @Slot(int, int)
    def setAttachment(self, resource_id: ResourceId, document_id: int) -> None:
        """Attach a flowchart to a document, or detach it (-1)."""
        if resource_id not in self._cards:
            return
        try:
            self._repo.set_resource_attachment(
                resource_id, document_id if document_id >= 0 else None
            )
        except RepositoryError as exc:
            self.notify.emit(f"Couldn't attach the flowchart: {exc}")
            return
        self._refresh_resources()
        self.attachmentsChanged.emit()

    @Slot(int, result=QObject)
    def createNotesSession(self, resource_id: ResourceId) -> NotesSession:
        """Notes of one open PDF. The caller (the PDF tab) calls ``dispose()`` when done."""
        session = NotesSession(
            self._repo,
            resource_id,
            parent=self,
            undo_sink=self._offer_undo,
            to_storage=self._to_storage,
            connections=self._connections_for,
            describe=self._describe_resource,
        )
        session.error.connect(self.notify)
        return session

    @Slot(str, result=QObject)
    def createDocumentSearch(self, path: str) -> DocumentSearch:
        """Ctrl+F of one open PDF. The caller (its tab) calls ``dispose()`` when done."""
        return DocumentSearch(path, self._text_index, parent=self)

    def _to_storage(self, text: str) -> str:
        return to_storage_text(text, self._resolve_reference)

    def _describe_resource(self, resource_id: ResourceId) -> dict | None:
        """Name, kind and state of a resource of the current workspace, for lists of links."""
        card = self._cards.get(resource_id)
        if card is None:
            return None
        return {"name": card.name, "kind": card.kind, "missing": card.missing}

    def _connections_for(self, resource_id: ResourceId) -> list[dict]:
        """The resources linked to this one in either direction (the graph of its tab): only
        those of the current workspace, which is where names can be shown."""
        links: dict[int, dict] = {}
        for source, target in self._repo.list_resource_links(resource_id):
            other, outgoing = (target, True) if source == resource_id else (source, False)
            card = self._cards.get(other)
            if card is None:
                continue
            entry = links.setdefault(
                other,
                {"id": other, "name": card.name, "kind": card.kind, "missing": card.missing,
                 "outgoing": False, "incoming": False},
            )
            entry["outgoing" if outgoing else "incoming"] = True
        return sorted(links.values(), key=lambda e: e["name"].casefold())

    @Slot(int, result=int)
    def lastPdfPage(self, resource_id: ResourceId) -> int:
        """The page this PDF was left on, or 1."""
        if self._client is None:
            return 1
        try:
            return self._client.pdf_page(resource_id) or 1
        except ClientStateError:
            return 1  # only a convenience: never bother the user with it

    @Slot(int, int)
    def savePdfPage(self, resource_id: ResourceId, page: int) -> None:
        """Remember where a PDF tab was closed (create or update)."""
        if self._client is None or page < 1 or resource_id in self._removed_resources:
            return
        try:
            self._client.set_pdf_page(resource_id, page)
        except ClientStateError:
            return
        self.recentChanged.emit()

    # ---- app settings (client side) ----
    PDF_SCROLL_SPEED_KEY = "pdf_scroll_speed"
    PDF_SCROLL_SPEED_DEFAULT = 1.5  # times Qt's default wheel step
    PDF_SCROLL_SPEED_RANGE = (0.5, 4.0)

    def _load_pdf_scroll_speed(self) -> float:
        if self._client is not None:
            try:
                saved = self._client.app_setting(self.PDF_SCROLL_SPEED_KEY)
                if saved is not None:
                    return self._clamp_speed(float(saved))
            except (ClientStateError, ValueError):
                pass
        return self.PDF_SCROLL_SPEED_DEFAULT

    def _clamp_speed(self, speed: float) -> float:
        low, high = self.PDF_SCROLL_SPEED_RANGE
        return round(max(low, min(high, speed)), 2)

    @Property(float, notify=pdfScrollSpeedChanged)
    def pdfScrollSpeed(self) -> float:
        """How fast the mouse wheel scrolls the PDF viewer, as a multiple of the default step."""
        return self._pdf_scroll_speed

    @Slot(float)
    def setPdfScrollSpeed(self, speed: float) -> None:
        speed = self._clamp_speed(speed)
        if speed == self._pdf_scroll_speed:
            return
        self._pdf_scroll_speed = speed
        self.pdfScrollSpeedChanged.emit()
        if self._client is not None:
            try:
                self._client.set_app_setting(self.PDF_SCROLL_SPEED_KEY, str(speed))
            except ClientStateError as exc:
                self.notify.emit(f"Couldn't save the setting: {exc}")

    RECENT_COUNT_KEY = "recent_count"

    def _load_recent_count(self) -> int:
        if self._client is not None:
            try:
                saved = self._client.app_setting(self.RECENT_COUNT_KEY)
                if saved is not None:
                    return self._clamp_recent(int(saved))
            except (ClientStateError, ValueError):
                pass
        return RECENT_COUNT

    @staticmethod
    def _clamp_recent(count: int) -> int:
        low, high = RECENT_COUNT_RANGE
        return max(low, min(high, int(count)))

    @Property(int, notify=recentChanged)
    def recentCount(self) -> int:
        """How many resources "Jump back in" shows (1 to 10)."""
        return self._recent_count

    @Slot(int)
    def setRecentCount(self, count: int) -> None:
        count = self._clamp_recent(count)
        if count == self._recent_count:
            return
        self._recent_count = count
        self.recentChanged.emit()
        if self._client is not None:
            try:
                self._client.set_app_setting(self.RECENT_COUNT_KEY, str(count))
            except ClientStateError as exc:
                self.notify.emit(f"Couldn't save the setting: {exc}")

    # ---- workspace settings (client side) ----
    RESOURCE_FOLDER_KEY = "resource_folder"
    TIMELINE_SORT_KEY = "timeline_sort"
    BACKLOG_SORT_KEY = "backlog_sort"
    DONE_LAST_KEY = "timeline_done_last"

    def _todo_order(self) -> tuple[str, str, bool]:
        """(timeline sort, backlog sort, done last) of the active workspace."""
        if self._workspace_id not in self._orders:
            timeline, backlog, done_last = SORT_CREATED, SORT_CREATED, False
            if self._client is not None:
                try:
                    get = lambda key: self._client.workspace_setting(self._workspace_id, key)
                    timeline = get(self.TIMELINE_SORT_KEY) or timeline
                    backlog = get(self.BACKLOG_SORT_KEY) or backlog
                    done_last = get(self.DONE_LAST_KEY) == "1"
                except ClientStateError:
                    pass
            if timeline not in SORT_MODES:
                timeline = SORT_CREATED
            if backlog not in SORT_MODES:
                backlog = SORT_CREATED
            self._orders[self._workspace_id] = (timeline, backlog, done_last)
        return self._orders[self._workspace_id]

    def _set_todo_order(self, key: str, value: str, index: int) -> None:
        order = list(self._todo_order())
        order[index] = value == "1" if index == 2 else value
        self._orders[self._workspace_id] = tuple(order)  # type: ignore[assignment]
        if self._client is not None:
            try:
                self._client.set_workspace_setting(self._workspace_id, key, value)
            except ClientStateError as exc:
                self.notify.emit(f"Couldn't save the setting: {exc}")
        self.todoOrderChanged.emit()
        self._refresh()

    @Property(str, notify=todoOrderChanged)
    def timelineSort(self) -> str:
        return self._todo_order()[0]

    @Property(str, notify=todoOrderChanged)
    def backlogSort(self) -> str:
        return self._todo_order()[1]

    @Property(bool, notify=todoOrderChanged)
    def doneLast(self) -> bool:
        return self._todo_order()[2]

    @Slot(str)
    def setTimelineSort(self, mode: str) -> None:
        if mode in SORT_MODES:
            self._set_todo_order(self.TIMELINE_SORT_KEY, mode, 0)

    @Slot(str)
    def setBacklogSort(self, mode: str) -> None:
        if mode in SORT_MODES:
            self._set_todo_order(self.BACKLOG_SORT_KEY, mode, 1)

    @Slot(bool)
    def setDoneLast(self, done_last: bool) -> None:
        self._set_todo_order(self.DONE_LAST_KEY, "1" if done_last else "0", 2)

    @Slot(result=str)
    def defaultResourceFolder(self) -> str:
        """Where "pick file" starts for the active workspace (a native path), or ""."""
        return self._resource_folder_of(self._workspace_id)

    def _resource_folder_of(self, workspace_id: WorkspaceId) -> str:
        if self._client is None:
            return ""
        try:
            return self._client.workspace_setting(workspace_id, self.RESOURCE_FOLDER_KEY) or ""
        except ClientStateError:
            return ""

    # ---- moving the workspace folder ----
    def _folder_plan(self, new_folder: str):
        old = self.defaultResourceFolder()
        resources = [(c.id, c.uri, c.is_path, c.kind) for c in self._cards.values()]
        backups = [str(p) for p in list_backups(Path(old) / BACKUPS, self._backup_suffix())] if old else []
        return old, plan_folder_move(old, new_folder, resources, backups)

    @Slot(str, result="QVariantMap")
    def previewFolderRetarget(self, new_folder: str) -> dict:
        """What moving the workspace folder to ``new_folder`` would do, for the confirmation:
        {"ok", "error", "count" (files that move), "missing" (links whose file isn't there)}."""
        new_folder = new_folder.strip()
        old = self.defaultResourceFolder()
        problem = folder_problem(old, new_folder)
        if problem:
            return {"ok": False, "error": problem, "count": 0, "missing": 0, "backups": 0}
        if self._exporting:
            return {"ok": False, "error": "A presentation is still being prepared: try again in a moment",
                    "count": 0, "missing": 0, "backups": 0}
        _, plan = self._folder_plan(new_folder)
        clashes = [Path(i.target).name for i in plan.items
                   if Path(i.source).is_file() and Path(i.target).exists()]
        if clashes:
            more = f" (and {len(clashes) - 1} more)" if len(clashes) > 1 else ""
            return {"ok": False, "error": f"\"{clashes[0]}\"{more} already exists in the new folder",
                    "count": 0, "missing": 0, "backups": 0}
        present = [i for i in plan.items if i.resource_id >= 0 and Path(i.source).is_file()]
        return {"ok": True, "error": "", "count": len(present),
                "missing": sum(1 for i in plan.items if i.resource_id >= 0) - len(present),
                "backups": sum(1 for i in plan.items if i.resource_id < 0)}

    @Slot(str)
    def retargetWorkspaceFolder(self, new_folder: str) -> None:
        """Make ``new_folder`` the workspace's folder: every file of a resource inside the old one
        (and the PDFs made from presentations) is moved there, keeping its place in the folder,
        and the links of those resources are updated. All or nothing: if a file can't be moved, or
        the database refuses, what was done is undone and everything stays where it was."""
        new_folder = new_folder.strip()
        preview = self.previewFolderRetarget(new_folder)
        if not preview["ok"]:
            self.notify.emit(preview["error"])
            return
        old, plan = self._folder_plan(new_folder)
        workspace_id = self._workspace_id  # another one may be open by the time the files are moved
        try:
            Path(new_folder).mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            self.notify.emit(f"Couldn't use that folder: {exc}")
            return
        for item in plan.items:  # an open tab keeps its file locked
            if item.resource_id >= 0:
                self.resourceTabsShouldClose.emit(item.resource_id)
        # Give the tabs a moment to let go of their files (the same wait as deleting a PDF).
        QTimer.singleShot(400, lambda: self._move_folder(workspace_id, old, new_folder, plan, 10))

    @staticmethod
    def _remove_if_empty(folder: Path) -> None:
        try:
            folder.rmdir()  # the old backup folder, once its backups have moved out
        except OSError:
            pass  # not empty (something else is in it), or already gone

    def _move_folder(self, workspace_id: WorkspaceId, old: str, new_folder: str, plan, tries: int) -> None:
        done: list[tuple[str, str]] = []

        def undo_moves() -> None:
            for source, target in reversed(done):
                try:
                    Path(source).parent.mkdir(parents=True, exist_ok=True)
                    shutil.move(target, source)
                except OSError:
                    pass
            done.clear()

        try:
            for item in plan.items:
                if not Path(item.source).is_file():
                    continue  # a link whose file is gone: only the link moves
                Path(item.target).parent.mkdir(parents=True, exist_ok=True)
                shutil.move(item.source, item.target)  # also across drives
                done.append((item.source, item.target))
        except OSError as exc:
            undo_moves()
            if tries > 0 and isinstance(exc, PermissionError):  # still locked by a closing tab
                QTimer.singleShot(300, lambda: self._move_folder(workspace_id, old, new_folder, plan, tries - 1))
                return
            self.notify.emit(f"Couldn't move the files, nothing was changed: {exc.strerror or exc}")
            return
        links = plan.link_updates
        try:
            self._repo.retarget_resources(links)
        except RepositoryError as exc:
            undo_moves()
            self.notify.emit(f"Couldn't update the links, nothing was changed: {exc}")
            return
        if self._client is not None:
            try:
                self._client.set_workspace_setting(workspace_id, self.RESOURCE_FOLDER_KEY, new_folder)
            except ClientStateError as exc:
                undo = {i.resource_id: i.source for i in plan.items if i.link}
                try:
                    self._repo.retarget_resources(undo)
                except RepositoryError:
                    pass
                undo_moves()
                self.notify.emit(f"Couldn't save the new folder, nothing was changed: {exc}")
                return
        self._refresh_resources()
        self.workspaceFolderChanged.emit()
        moved = len(done)
        self.notify.emit(f"Workspace folder moved ({moved} file{'s' if moved != 1 else ''})")
        self._remove_if_empty(Path(old) / BACKUPS)

    @Slot(str)
    def setDefaultResourceFolder(self, path: str) -> None:
        """Empty clears it."""
        if self._client is None:
            return
        try:
            self._client.set_workspace_setting(
                self._workspace_id, self.RESOURCE_FOLDER_KEY, path.strip() or None
            )
        except ClientStateError as exc:
            self.notify.emit(f"Couldn't save the setting: {exc}")

    def _forget_resource(self, resource_id: ResourceId) -> None:
        self._removed_resources.add(resource_id)
        self._search.forget(resource_id)
        if self._client is not None:
            try:
                self._client.forget_pdf(resource_id)
            except ClientStateError:
                pass

    @Slot(result=str)
    def downloadsFolder(self) -> str:
        """The user's Downloads folder (where "pick file" starts)."""
        return str(_downloads_folder())

    @Slot(str, result=QUrl)
    def fileUrl(self, path: str) -> QUrl:
        return QUrl.fromLocalFile(path)

    @Slot(int)
    def touchResource(self, resource_id: ResourceId) -> None:
        """Record that a resource was opened; the library re-sorts right away ("recently used")."""
        try:
            self._repo.touch_resource(resource_id)
        except RepositoryError as exc:
            self.notify.emit(f"Couldn't update resource: {exc}")
            return
        self._refresh_resources()

    @Slot(result="QVariantList")
    def statuses(self) -> list[dict]:
        """The statuses a resource can have, in order: [{"key", "label"}]."""
        return [{"key": key, "label": STATUS_LABELS[key]} for key in STATUSES]

    @Slot(int, str)
    def setResourceStatus(self, resource_id: ResourceId, status: str) -> None:
        """How far along a resource is: one of STATUSES (opening an unopened one sets "opened" by
        itself, see touchResource)."""
        if not is_status(status) or resource_id not in self._cards:
            return
        if self._cards[resource_id].kind == "flowchart":  # always finished
            return
        try:
            self._repo.set_resource_status(resource_id, status)
        except RepositoryError as exc:
            self.notify.emit(f"Couldn't set the status: {exc}")
            return
        self._refresh_resources()
        self.resourceStatusChanged.emit(resource_id, status)

    @Slot(int, str, result=str)
    def deleteResourceWarning(self, resource_id: ResourceId, name: str) -> str:
        """Text for the "delete this resource?" dialog: says what is attached to it, if anything."""
        try:
            notes, questions = self._repo.count_notes(resource_id)
            marker = f"@{{{resource_id}|"  # how a todo's stored text refers to it
            todos = sum(marker in t.text for t in self._repo.list_todos(self._workspace_id))
        except RepositoryError:
            notes = questions = todos = 0  # the delete itself will report a broken database
        return delete_warning(name, notes, questions, todos)

    @Slot(int)
    def deleteResource(self, resource_id: ResourceId) -> None:
        card = self._cards.get(resource_id)
        try:
            self._repo.delete_resource(resource_id)
        except RepositoryError as exc:
            self.notify.emit(f"Couldn't delete resource: {exc}")
            return
        self._refresh_resources()
        self._forget_resource(resource_id)
        if card is not None:
            self._delete_presentation_pdf(card)  # the PDF made from a presentation goes with it
        self.resourceRemoved.emit(resource_id)

    @Slot(str)
    def openResource(self, uri: str) -> None:
        """Let the OS open a file with its default app, or a link with the protocol's handler."""
        url = QUrl.fromLocalFile(uri) if is_local_path(uri) else QUrl(uri)
        if not QDesktopServices.openUrl(url):
            self.notify.emit(f"Couldn't open {uri}")

    @Slot(str)
    def revealInExplorer(self, path: str) -> None:
        """Show a file in the file explorer, selected. If it is gone, open the nearest folder that
        still exists instead."""
        target = Path(path)
        if target.exists():
            if sys.platform == "win32":
                # the well-known explorer incantation: "/select," then the path (with backslashes)
                if QProcess.startDetached(
                    "explorer.exe", ["/select,", QDir.toNativeSeparators(str(target))]
                ):
                    return
            else:
                target = target.parent
        else:
            target = next((p for p in target.parents if p.exists()), None)
        if target is None or not QDesktopServices.openUrl(QUrl.fromLocalFile(str(target))):
            self.notify.emit(f"Couldn't open the folder of {path}")

    @Slot()
    def refreshResources(self) -> None:
        """Re-check which local files still exist (e.g. when the window regains focus)."""
        self._refresh_resources()

    @Slot(str, result=bool)
    def pathExists(self, path: str) -> bool:
        return bool(path) and os.path.exists(path)

    @Slot(QUrl, result=str)
    def localPath(self, url: QUrl) -> str:
        """A file dialog's result as a native path (C:\\...)."""
        return QDir.toNativeSeparators(url.toLocalFile())

    # ---------------------------------------------------------- todo actions
    @Slot(str, str)
    def addTodo(self, date_iso: str, text: str) -> None:
        text = to_storage_text(text.strip(), self._resolve_reference)
        if not text:
            return
        day = date.fromisoformat(date_iso)  # raises on garbage input
        self._mutate(lambda: self._repo.add(self._workspace_id, day, text))

    @Slot(int, bool)
    def setDone(self, todo_id: TodoId, done: bool) -> None:
        """Done or not; a todo that is done is no longer in progress."""
        # A done backlog todo leaves the backlog at once, so offer to bring it back.
        row = next((r for r in self._backlog.rows if r.id == todo_id), None) if done else None
        if not self._mutate(lambda: self._repo.set_done(todo_id, done)) or row is None:
            return
        shown = to_edit_text(row.text, self._name_of).replace("\n", " ")
        shown = shown if len(shown) <= 28 else shown[:27] + "..."
        self._offer_undo(
            f"Completed \"{shown}\"",
            lambda: self._mutate(lambda: self._repo.set_done(todo_id, False)),
        )

    @Slot(int, bool)
    def setPriority(self, todo_id: TodoId, priority: bool) -> None:
        """Flag a todo as a priority (or not)."""
        self._mutate(lambda: self._repo.set_priority(todo_id, priority))

    @Slot(int, bool)
    def setInProgress(self, todo_id: TodoId, in_progress: bool) -> None:
        """Mark a todo as being worked on (or not); one that was done is open again."""
        self._mutate(lambda: self._repo.set_in_progress(todo_id, in_progress))

    @Slot(str)
    def addBacklogTodo(self, text: str) -> None:
        """Jot a todo down without a date."""
        text = to_storage_text(text.strip(), self._resolve_reference)
        if not text:
            return
        self._mutate(lambda: self._repo.add(self._workspace_id, None, text))

    @Slot(int)
    def moveToBacklog(self, todo_id: TodoId) -> None:
        """Take a todo off the timeline: it keeps its text and done state but loses its date."""
        self._mutate(lambda: self._repo.move_to_day(todo_id, None))

    @Slot(int, str)
    def moveToTimeline(self, todo_id: TodoId, date_iso: str) -> None:
        """Give a backlog todo a day. Only days the timeline shows are accepted, otherwise the todo
        would simply disappear from both lists."""
        day = date.fromisoformat(date_iso)
        today = self._planner.today
        if not today <= day <= last_visible_day(today):
            self.notify.emit("Pick a day from today to the end of next week")
            return
        self._mutate(lambda: self._repo.move_to_day(todo_id, day))

    @Slot(result="QVariantMap")
    def timelineRange(self) -> dict:
        """The first and last day the timeline shows (ISO dates), for the date picker."""
        today = self._planner.today
        return {"min": today.isoformat(), "max": last_visible_day(today).isoformat()}

    @Slot(int)
    def moveToToday(self, todo_id: TodoId) -> None:
        self._mutate(lambda: self._repo.move_to_day(todo_id, self._planner.today))

    @Slot(int)
    def deleteTodo(self, todo_id: TodoId) -> None:
        workspace = self._workspace_id
        todo = next((t for t in self._fetch(workspace) or [] if t.id == todo_id), None)
        if not self._mutate(lambda: self._repo.delete(todo_id)) or todo is None:
            return
        shown = to_edit_text(todo.text, self._name_of).replace("\n", " ")
        shown = shown if len(shown) <= 28 else shown[:27] + "..."
        self._offer_undo(f"Deleted \"{shown}\"", lambda: self._restore_todo(workspace, todo))

    def _restore_todo(self, workspace: WorkspaceId, todo: Todo) -> None:
        self._repo.restore_todo(workspace, todo)
        if workspace == self._workspace_id:
            self._refresh()

    # ----------------------------------------------------------------------- undo
    def _offer_undo(self, message: str, restore: Callable[[], None]) -> None:
        token = next(self._undo_ids)
        self._undo[token] = restore
        self.undoOffered.emit(token, message)

    @Slot(int)
    def undo(self, token: int) -> None:
        """Bring back what the toast with this token was about."""
        restore = self._undo.pop(token, None)
        if restore is None:
            return
        try:
            restore()
        except RepositoryError as exc:
            self.notify.emit(f"Couldn't undo: {exc}")

    @Slot(int)
    def expireUndo(self, token: int) -> None:
        """The toast went away: the deletion is final, forget what was kept for undoing it."""
        self._undo.pop(token, None)

    @Slot(int, str)
    def editTodo(self, todo_id: TodoId, text: str) -> None:
        text = to_storage_text(text.strip(), self._resolve_reference)
        if not text:
            return
        self._mutate(lambda: self._repo.update_text(todo_id, text))

    # ---------------------------------------------- inline references in todo text
    @Slot(str, str, result="QVariantList")
    def searchReferences(self, activator: str, query: str) -> list[dict]:
        """The best matches for ``@{query}`` (resources) or ``!{query}`` (tags), at most five."""
        names = self._resource_names if activator == "@" else self._tag_names
        candidates = [(i, sanitize_name(n)) for i, n in names.items()]
        found = search(candidates, query, limit=5)
        hints = {r.id: r.path.rpartition(" › ")[0] for r in label_rows(self._all_tags)} if activator == "!" else {}
        return [{"id": i, "name": n, "hint": hints.get(i, "")} for i, n in found]

    @Slot(str, int, result="QVariantList")
    def segments(self, text: str, revision: int = 0) -> list[dict]:
        """Todo text split into plain / resource / tag pieces for rendering. ``revision`` only
        exists so QML can bind to ``referencesRevision`` and re-render after renames."""
        return segments(text, self._name_of)

    @Slot(str, result="QVariantList")
    def markedPieces(self, text: str) -> list[dict]:
        """Text that is shown as it is, but for what a search marked in it (see core/markdown.py)."""
        return split_marks([{"type": "text", "text": text}])

    @Slot(str, str, float, str, result="QVariantMap")
    def formulaImage(self, latex: str, colour: str, pixel_size: float, family: str) -> dict:
        """A ``$formula$`` as a picture: {"url", "label" (its url in a StyledText), "width", "height"}, or {} when it
        can't be drawn (the text then shows the formula as typed). One that was never drawn before
        is {"waiting": True} for now: it is drawn in the background, then formulasDrawn fires.
        ``family``: the font of a Text.StyledText, or "" for rich text; they centre pictures differently."""
        key = (latex, colour, pixel_size, self._formula_line(family, pixel_size))
        if key not in self._formulas:
            drawn = cached_formula(*key, _math_folder())
            if drawn is None:
                self._formulas[key] = {"waiting": True}
                self._formula_worker.draw(key)
            else:
                self._formulas[key] = self._formula_view(drawn)
        return self._formulas[key]

    def _formula_line(self, family: str, pixel_size: float) -> tuple[float, int]:
        """Where the text centres a picture, for math_images.py."""
        if family == "":
            return round(pixel_size * 0.26, 2), 0  # half an x above the line the letters stand on
        if (family, pixel_size) not in self._formula_lines:
            font = QFont(family)
            font.setPixelSize(max(1, round(pixel_size)))
            metrics = QFontMetrics(font)
            height = metrics.ascent() + metrics.descent()  # half a line up from the bottom of it
            self._formula_lines[family, pixel_size] = (height / 2 - metrics.descent(), height)
        return self._formula_lines[family, pixel_size]

    def show_formulas_in(self, engine: QQmlEngine) -> None:
        """Labels get their formulas from formula_pictures.py from now on, which is sharper."""
        engine.addImageProvider(formula_pictures.NAME, formula_pictures.FormulaPictures(_math_folder()))
        self._formula_provider = True

    def _formula_view(self, drawn: dict | None) -> dict:
        if drawn is None:
            return {}
        path = drawn["path"]
        url = QUrl.fromLocalFile(path).toString()
        label = f"image://{formula_pictures.NAME}/{Path(path).name}" if self._formula_provider else url
        return {"url": url, "label": label, "width": drawn["width"], "height": drawn["height"]}

    def _keep_formula(self, key: Formula, drawn: dict | None) -> None:
        self._formulas[key] = self._formula_view(drawn)
        if not self._formulas_timer.isActive():
            self._formulas_timer.start()

    @Slot(QQuickTextDocument)
    def styleLinks(self, quick_document: QQuickTextDocument) -> None:
        """Switch off the built-in underline of the links in a rich text document.

        Qt Quick can only draw solid underlines (a dotted one is simply not drawn), so
        ReferenceText.qml draws its own dotted lines under the links and needs the default
        underline gone."""
        document = quick_document.textDocument()
        spans: list[tuple[int, int]] = []
        block = document.begin()
        while block.isValid():
            fragments = block.begin()
            while not fragments.atEnd():
                fragment = fragments.fragment()
                if fragment.isValid() and fragment.charFormat().isAnchor():
                    spans.append((fragment.position(), fragment.length()))
                fragments += 1
            block = block.next()
        cursor = QTextCursor(document)
        plain = QTextCharFormat()
        plain.setFontUnderline(False)
        plain.setUnderlineStyle(QTextCharFormat.UnderlineStyle.NoUnderline)
        for position, length in spans:
            cursor.setPosition(position)
            cursor.setPosition(position + length, QTextCursor.MoveMode.KeepAnchor)
            cursor.mergeCharFormat(plain)

    @Slot(str, result=str)
    def toEditText(self, stored: str) -> str:
        """Stored todo text -> what to show in a text box (``@{Name}`` instead of ``@{id|Name}``)."""
        return to_edit_text(stored, self._name_of)

    @Slot(str)
    def openLink(self, link: str) -> None:
        """A link in note text: ``resource:<id>`` opens that resource, ``tag:<id>`` shows that tag
        (``tagRequested``: the Resource graph goes to it), anything else is a web address."""
        if link.startswith("resource:") and link[9:].isdigit():
            self.openResourceById(int(link[9:]))
        elif link.startswith("tag:") and link[4:].isdigit():
            self.tagRequested.emit(int(link[4:]))
        else:
            self.openResource(link)

    # --------------------------------------------------------- app actions
    @Slot(str)
    def copyText(self, text: str) -> None:
        QGuiApplication.clipboard().setText(text)
        self.notify.emit("Copied to clipboard")

    LLM_QUESTION_INSTRUCTIONS = (
        "Answer the question below. If a <reference> is given, it is a passage from the source "
        "the question is about: use it as extra context on the topic, but do not just repeat it. "
        "Make the answer concise but dense with domain knowledge: define key terms, give the "
        "underlying mechanism or reasoning, and mention caveats or common misconceptions only "
        "when they matter. No filler or preamble."
    )

    @Slot(str, str)
    def copyQuestionForLlm(self, question: str, reference: str = "") -> None:
        """Put a question on the clipboard as a prompt for an LLM: the instructions, the passage it
        is about (when there is one) as <reference>, and the question as <question>."""
        parts = ["<instructions>", self.LLM_QUESTION_INSTRUCTIONS, "</instructions>"]
        reference = " ".join(reference.split())
        if reference:
            parts += ["", "<reference>", reference, "</reference>"]
        parts += ["", "<question>", self.toEditText(question).strip(), "</question>"]
        QGuiApplication.clipboard().setText("\n".join(parts))
        self.notify.emit("Question copied for an LLM")

    # ---- backups: <workspace folder>/.backups/, the oldest go when there are more than `keep` ----
    BACKUP_KEEP_KEY = "backup_keep"
    BACKUP_ON_CLOSE_KEY = "backup_on_close"
    BACKUP_KEEP_DEFAULT = 10
    BACKUP_KEEP_MAX = 999

    def _backup_suffix(self) -> str:
        return getattr(self._repo, "backup_suffix", ".db")

    def _backup_folder(self) -> Path:
        """The backup folder of the active workspace: inside its folder, else in the data folder."""
        folder = self.defaultResourceFolder()
        base = Path(folder) if folder else (self._data_dir if self._data_dir is not None
                                            else Path(tempfile.gettempdir()))
        return base / BACKUPS

    def _app_setting(self, key: str) -> str | None:
        if self._client is None:
            return None
        try:
            return self._client.app_setting(key)
        except ClientStateError:
            return None

    def _save_app_setting(self, key: str, value: str) -> None:
        if self._client is None:
            return
        try:
            self._client.set_app_setting(key, value)
        except ClientStateError as exc:
            self.notify.emit(f"Couldn't save the setting: {exc}")

    GRAPH_SORTS_KEY = "graph_sorted_by_name"  # (also holds the ones sorted oldest first)

    def _graph_sorts(self) -> str:
        """The tags of this workspace that the Resource graph doesn't sort newest first."""
        if self._client is None:
            return ""
        try:
            return self._client.workspace_setting(self._workspace_id, self.GRAPH_SORTS_KEY) or ""
        except ClientStateError:
            return ""

    def _save_graph_sorts(self, sorts: str) -> None:
        if self._client is None:
            return
        try:
            self._client.set_workspace_setting(self._workspace_id, self.GRAPH_SORTS_KEY, sorts or None)
        except ClientStateError as exc:
            self.notify.emit(f"Couldn't save the setting: {exc}")

    @Property(int, notify=backupSettingsChanged)
    def backupKeep(self) -> int:
        """How many backups to keep (0: all of them)."""
        try:
            return max(0, min(self.BACKUP_KEEP_MAX, int(self._app_setting(self.BACKUP_KEEP_KEY))))
        except (TypeError, ValueError):
            return self.BACKUP_KEEP_DEFAULT

    @Slot(int)
    def setBackupKeep(self, keep: int) -> None:
        keep = max(0, min(self.BACKUP_KEEP_MAX, int(keep)))
        if keep != self.backupKeep:
            self._save_app_setting(self.BACKUP_KEEP_KEY, str(keep))
            self.backupSettingsChanged.emit()

    @Property(bool, notify=backupSettingsChanged)
    def backupOnClose(self) -> bool:
        return self._app_setting(self.BACKUP_ON_CLOSE_KEY) == "1"

    @Slot(bool)
    def setBackupOnClose(self, on: bool) -> None:
        if on != self.backupOnClose:
            self._save_app_setting(self.BACKUP_ON_CLOSE_KEY, "1" if on else "0")
            self.backupSettingsChanged.emit()

    # ---- the holiday look (qml/DailyTodo/Style/Holiday.qml): on until it is switched off ----
    HOLIDAY_LOOK_KEY = "holiday_look"
    _holiday_look: bool | None = None  # as switched in this run: also works when nothing can be saved

    @Property(bool, notify=holidayLookChanged)
    def holidayLook(self) -> bool:
        if self._holiday_look is None:
            self._holiday_look = self._app_setting(self.HOLIDAY_LOOK_KEY) != "0"
        return self._holiday_look

    @Slot(bool)
    def setHolidayLook(self, on: bool) -> None:
        if on != self.holidayLook:
            self._holiday_look = on
            self._save_app_setting(self.HOLIDAY_LOOK_KEY, "1" if on else "0")
            self.holidayLookChanged.emit()

    def _make_backup(self) -> Path:
        """Back up into the backup folder, then drop the oldest ones. Raises RepositoryError / OSError."""
        folder = self._backup_folder()
        dest = export_backup(self._repo, folder)
        prune_backups(folder, self.backupKeep, self._backup_suffix())
        return dest

    @Slot()
    def exportBackup(self) -> None:
        """Back up now, into the workspace's backup folder."""
        if not isinstance(self._repo, BackupCapable):
            self.notify.emit("Backup isn't available for this storage")
            return
        try:
            dest = self._make_backup()
        except (RepositoryError, OSError) as exc:
            self.notify.emit(f"Backup failed: {exc}")
            return
        self.notify.emit(f"Backup saved to {dest}")

    @Slot()
    def backupOnQuit(self) -> None:
        """Called as the app closes: a backup when the setting asks for one (silently)."""
        if not self.backupOnClose or not isinstance(self._repo, BackupCapable):
            return
        try:
            self._make_backup()
        except (RepositoryError, OSError):
            pass  # closing must never be held up by it

    @Slot(int, str)
    def exportPdfMarkdown(self, resource_id: ResourceId, title: str) -> None:
        """Write a PDF's notes, questions and highlights, grouped by page, as a Markdown file in
        the Downloads folder."""
        try:
            notes = self._repo.list_all_notes(resource_id)
            highlights = self._repo.list_highlights(resource_id)
        except RepositoryError as exc:
            self.notify.emit(f"Export failed: {exc}")
            return
        if not notes and not highlights:
            self.notify.emit("Nothing to export yet: no notes, questions or highlights")
            return
        title = title.strip() or "PDF"
        notes = [replace(n, body=to_edit_text(n.body, self._name_of)) for n in notes]
        card = self._cards.get(resource_id)
        text = pdf_markdown(
            title, notes, highlights, self._today(), timestamps=card is not None and card.kind == "video"
        )
        try:
            dest = write_text_unique(_downloads_folder(), safe_file_name(title), text)
        except OSError as exc:
            self.notify.emit(f"Export failed: {exc}")
            return
        self.notify.emit(f"Exported to {dest}")

    @Slot(int, str, result="QVariantMap")
    def unifiedNotes(self, resource_id: ResourceId, mode: str = "all") -> dict:
        """Everything written about a PDF / presentation as one ordered list (see
        core.unified_rows) for its unified view; ``mode`` is all | notes | questions | unanswered."""
        try:
            notes = self._repo.list_all_notes(resource_id)
            highlights = self._repo.list_highlights(resource_id)
        except RepositoryError as exc:
            self.notify.emit(f"Couldn't load the notes: {exc}")
            return {"rows": [], "notes": 0, "questions": 0, "unanswered": 0}
        card = self._cards.get(resource_id)
        return unified_rows(
            notes, highlights, plain=lambda body: to_edit_text(body, self._name_of),
            mode=mode if mode in UNIFIED_FILTERS else "all",
            slides=card is not None and card.kind == "powerpoint",
        )

    @Slot()
    def checkNewDay(self) -> None:
        """Roll the list over when the date changed (runs on a timer)."""
        today = self._today()
        if today == self._planner.today:
            return
        todos = self._fetch(self._workspace_id)
        if todos is None:
            return  # keep the old day; we'll retry on the next tick
        self._planner.roll_over(today, todos)
        self._show(todos)

    # ------------------------------------------------------------ internals
    def _mutate(self, action: Callable[[], object]) -> bool:
        """Run a repository write, report failures as a toast, then refresh. True on success."""
        try:
            action()
        except RepositoryError as exc:
            self.notify.emit(f"Couldn't save change: {exc}")
            return False
        self._refresh()
        return True

    def _bump_references(self) -> None:
        """Every rendered todo re-renders on this, so only call it when a name really changed (not
        on every refresh, e.g. each time the window gets focus)."""
        self._references_revision += 1
        self.referencesChanged.emit()

    def _name_of(self, kind: str, ref_id: int) -> str | None:
        return (self._resource_names if kind == "resource" else self._tag_names).get(ref_id)

    def _resolve_reference(self, kind: str, typed: str) -> tuple[int, str] | None:
        """The resource / tag of this workspace whose name is ``typed`` (as it appears in text)."""
        names = self._resource_names if kind == "resource" else self._tag_names
        wanted = typed.casefold()
        for ref_id, name in names.items():
            if sanitize_name(name).casefold() == wanted:
                return ref_id, name
        return None

    def _valid_resource(self, uri: str, name: str) -> bool:
        if not name.strip():
            self.notify.emit("A resource needs a name")
            return False
        return self._valid_resource_uri(uri)

    def _valid_resource_uri(self, uri: str) -> bool:
        if is_valid_uri(uri):
            return True
        self.notify.emit("Enter a full link (e.g. https://...) or choose a file")
        return False

    def _refresh_resources(self) -> None:
        try:
            resources = self._repo.list_resources(self._workspace_id)
            tags = self._repo.list_resource_tags(self._workspace_id)
        except RepositoryError as exc:
            self.notify.emit(f"Couldn't load resources: {exc}")
            return
        cards = [describe(r, os.path.exists, tags.get(r.id, ())) for r in resources]
        self._cards = {c.id: c for c in cards}
        self._resource_total = len(cards)
        self._resources.set_rows(
            filter_and_sort(
                cards,
                self._resource_query,
                expand_filter(self._all_tags, self._resource_tag_filter),  # a tag brings its sub-tags
                self._resource_sort,
            )
        )
        self.resourceViewChanged.emit()
        self.recentChanged.emit()
        searchable = {c.id: c.uri for c in cards if c.kind in ("pdf", "powerpoint", "flowchart")}
        if searchable != self._searchable:
            self._searchable = searchable
            self._search.documents_changed()
        names = {r.id: r.name for r in resources}
        if names != self._resource_names:
            self._resource_names = names
            self._bump_references()

    def _refresh_tags(self) -> None:
        try:
            tags = self._repo.list_tags(self._workspace_id)
        except RepositoryError as exc:
            self.notify.emit(f"Couldn't load tags: {exc}")
            return
        had_sub_tags = self.hasSubTags
        self._all_tags = tags
        self._tags.set_rows(label_rows(tags))
        if had_sub_tags != self.hasSubTags:
            self.subTagsChanged.emit()
        names = {t.id: t.name for t in tags}
        if names != self._tag_names:
            self._tag_names = names
            self._bump_references()

    @property
    def _planner(self) -> DayPlanner:
        return self._planners[self._workspace_id]

    def _show(self, todos: list[Todo], planner: DayPlanner | None = None) -> None:
        """Fill the timeline and the backlog from one list of todos."""
        timeline_sort, backlog_sort, done_last = self._todo_order()
        rank = self._tag_rank() if SORT_TAGS in (timeline_sort, backlog_sort) else {}
        dated = sort_todos([t for t in todos if t.day is not None], timeline_sort, done_last, rank)
        backlog = sort_todos([t for t in todos if t.day is None and not t.done], backlog_sort, False, rank)
        self._days.set_rows((planner or self._planner).rows(dated))
        self._backlog.set_rows([BacklogTodo.from_todo(t) for t in backlog])

    def _tag_rank(self) -> dict[int, int]:
        """Where each tag of the active workspace stands in the tag list (parents before their
        sub-tags), for grouping todos by the tag they start with."""
        try:
            tags = self._repo.list_tags(self._workspace_id)
        except RepositoryError:
            return {}
        return {row.id: i for i, row in enumerate(label_rows(tags))}

    def _fetch(self, workspace_id: WorkspaceId) -> list[Todo] | None:
        try:
            return self._repo.list_todos(workspace_id)
        except RepositoryError as exc:
            self.notify.emit(f"Couldn't load todos: {exc}")
            return None

    def _refresh(self) -> None:
        todos = self._fetch(self._workspace_id)
        if todos is not None:
            self._show(todos)
