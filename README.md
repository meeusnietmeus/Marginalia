# Marginalia

A study space: plan your days, keep a library of PDFs, links and books, and take notes and
questions in the margins. Built with PySide6 and Qt Quick. (The Python package and the QML
modules are still called `dailytodo` / `DailyTodo`; that is just the code's name.)

```
python main.py [--db PATH] [--title TEXT] [--open marginalia://...]
python -m unittest                # tests (set QT_QPA_PLATFORM=offscreen if there's no display)
```

## Dependencies

`requirements.txt` pins every package to an exact version (`pip install -r requirements.txt`).
Pinned versions don't update themselves, so check the packages for significant new releases and
security fixes every now and then (`pip list --outdated`, or the release notes of PySide6 and
matplotlib), then bump the pins deliberately and run the tests.

## Layout

```
main.py                      entry point (the desktop shortcut runs it with the venv's pythonw.exe)
create_shortcut.ps1          makes that shortcut (-ViaPowerShell: go through run_todo.ps1 instead)
dailytodo/
  app.py                     wiring: config -> storage -> controller -> QML engine
  config.py                  AppConfig + command-line parsing
  window_chrome.py           the app's header as the Windows title bar (Qt + Win32, no app logic)
  powerpoint.py              .pptx/.ppt -> PDF through PowerPoint (COM, via powerpoint_export.ps1)
  titles.py, thumbnails.py   fetching a web page's title / a video's preview picture
  helper_process.py          starting, asking and ending a helper process (for the two below)
  math_images.py             $formulas$ as pictures (matplotlib), cached in a folder
  formula_worker.py          draws them in a helper process, so the window never waits for it
  text_worker.py             reads the text of documents for the search, in a helper process too
  core/                      plain Python, no Qt, no storage: models, days, resources, labels (tags),
                             references (@{..} / !{..}), notes, open questions, video timestamps and
                             timeline, presentations (reading notes/comments), resource graph layout,
                             flowchart files (JSON Canvas), Markdown export, searching
                             (text_match.py: words, typos, snippets; search_index.py: ranking, filters;
                             document_matches.py: Ctrl+F in one document)
  storage/                   persistence, no Qt
    base.py                  TodoRepository contract, BackupCapable, RepositoryError
    sqlite_repository.py     SQLite implementation (the central data)
    schema.py                its tables, and how those of older versions become them
    text_index.py            the index of the text inside documents, in a file of its own
    client_state.py          per-machine UI state in its own SQLite file (last page, settings)
    factory.py               build_repository(): the one place that picks the storage
    backup.py, text_export.py
  ui/                        the Qt bridge
    keyed_list_model.py      reusable diffing list model over dataclass rows (+ one model per list)
    todo_controller.py       the object QML talks to (slots, models, notify / undo); hands work to:
      preferences.py           the settings of this machine (client_state.py, without the errors)
      presentations.py         the PDF and the notes of a presentation, made by PowerPoint in the background
      formula_pictures.py      formulas as pictures, drawn in the background
      file_moves.py            moving files so that it can be undone
    notes_session.py         the notes and highlights of one open tab
    open_questions.py        state of the "Open questions" page
    resource_graph.py        state of the "Resource graph" page: what is folded, and where the cards, rows
                             and links go (the data is prepared on a worker thread, see
                             core/resource_graph.py)
    document_search.py       Ctrl+F in a PDF, on a thread of its own as well
    workspace_search.py      state of the search overlay; the searching happens on a thread of its own
qml/
  Main.qml                   window shell: fixed pages, resource tabs, toasts
  DailyTodo/Style/           Theme singleton + icons/
  DailyTodo/Controls/        generic styled widgets (AppButton, FrostedGlass, AppToast, ...)
  DailyTodo/Views/           app-specific pages and pieces
tests/
```

Dependencies only point inwards: `core` <- `storage` <- `ui` <- `app.py`; the helpers at the top of
`dailytodo/` (PowerPoint, web lookups) are used by `ui` only.

Pages other than the Overview are made the first time they are shown, which keeps startup short.
Opening a resource always goes through `TodoController.openResourceById` / `openResourceAtPage`:
the controller decides which tab it gets (PDF, presentation, video, flowchart or notes tab) and tells
`Main.qml` with `pdfRequested`, `videoRequested`, `flowchartRequested` or `notesRequested`.

## Keeping it quick

Scrolling a list makes its rows, so what a row makes decides how smooth it is (on battery most of all).

- **Make things when they are needed.** Whatever only shows after a click or a hover (a menu, an editor,
  a tooltip, a dialog) goes in a `Controls/Lazy.qml`, which makes it on the first `get()`.
- **Draw with a shader** what would take many items or an offscreen layer: `Ruler`, `ProgressOutline` and
  the fade of a `SideColumn` are each one quad. The sources are in `Views/shaders/`; after changing one,
  compile it again (`pyside6-qsb` comes with PySide6):

  ```
  pyside6-qsb --glsl "100 es,120,150" --hlsl 50 --msl 12 -o x.frag.qsb x.frag
  ```
- **Name only fonts that exist.** A family that isn't installed, or a character Segoe UI doesn't have,
  makes Qt search all fonts once, which takes some 300 ms. Use an icon instead of a special character.
- **The database is not the slow part** (it answers in some tens of milliseconds at startup), so there are
  no loading placeholders. What takes long (PowerPoint, formulas, reading documents, searching) runs in a
  helper process or on a thread.
- `tests/test_todo_rows.py` and `tests/test_document_page.py` check that rows and pages stay this lazy.

## Search

Space opens the search over any page or tab; Esc or a click beside it closes it. It looks through
notes, questions and answers, highlights, the text inside documents, resources, tags, bookmarks and
todos of the open workspace, while you type. Opening a result goes to the exact place: the page with
the words lit up, the highlight, the moment of a video, the node of a flowchart, the day of a todo.

| Key | |
| --- | --- |
| Up / Down, PageUp / PageDown | choose a result |
| Enter | open it |
| Tab / Shift+Tab | next / previous filter |
| Alt+R / Alt+W | only what you can read / watch |
| Alt+F | only match full words |

The filter "Annotated" shows highlights with a note or question attached. Every word has to match (as a
word, the start of one, or part of one), but some may match the name or tags of the resource instead:
`algebra basis`. `"In quotes"` finds exactly that. When there is little to find, words that look like
what you typed are added below the real matches.

Space keeps its own meaning in a text field, on a control you reached with Tab (it presses it) and in an
open dialog or menu; see the `Shortcut` in `SearchOverlay.qml`. In a PDF's reading mode PageUp / PageDown
scroll.

The text of PDFs, presentations (once PowerPoint has made their PDF) and flowcharts is read in the
background by a helper process and kept in `todos.search.db`, next to the database: about 3 kB per page.
It is not backed up and can be deleted at any time; it is then made again. Scanned pages have no text to
find, and speaker notes and Word files are not searched.

### In one PDF (Ctrl+F)

Ctrl+F in the tab of a PDF or presentation finds exactly what you type (capitals, accents and line ends
don't matter), from the page you are on. Enter / Down / F3 go to the next match, Shift+Enter / Up /
Shift+F3 to the previous one, Alt+F only matches full words, and Alt+L or a click on "3 / 17" lists all
matches with the words around them. Marks along the scroll bar show where in the document they are.

`document_search.py` uses the text in `todos.search.db` when that is up to date, and reads the pages itself
otherwise. Where a match stands on its page is only worked out for the pages on screen.

## Presentations (PowerPoint)

A `.pptx` resource opens in the PDF viewer, as the PDF that PowerPoint itself makes of it (in the
background, needs Windows with PowerPoint). The PDF goes in the workspace's default resource folder
(or, without one, in the app's data folder) and has the name of the presentation. It is made when
there is none yet or when the presentation is newer than it, and deleted together with the
resource. The speaker notes and comments of the slide show next to it, read from the .pptx.
If PowerPoint can't be used you are told to export a PDF yourself and add it as a new resource.

Known limits: hidden slides are exported too (slide n is page n); animations and transitions are
gone (still pictures); ink is only there if PowerPoint draws it into the slide; comments are listed
but not pinned at their position; a hand-made PDF with the same name is trusted if it is newer, and
overwritten if it is older; two presentations with the same file name share one PDF per workspace.

## Flowcharts

A flowchart is a resource like any other, of the kind "flowchart": a `.canvas` file holding the
whole chart (nothing of it is in the database, only which document it is attached to). Make one from
a PDF's or presentation's tab (the flowchart button at the bottom left: it lists the flowcharts of
that document and makes a new one, attached to it), or add any `.canvas` file as a new resource
and attach it with the link button next to the flowchart's title.

Click the title to rename the flowchart. There is no separate edit mode. Double-click the grid for a
node and type its title in the card; Enter ends it, Tab goes on with a connected node. A dot on a node's side makes a connected node when
clicked and an arrow when dragged; an arrow keeps the sides it was drawn between when its nodes move
(drag one of its ends to change them, or right-click for "Straighten arrows"). Under a list there is
an "Add item"; Enter in a new item goes on to the next one, a node dropped there joins the list, and
an item dragged well away leaves it. Everything else is in the bar over the selection and the
right-click menus; the "?" at the bottom lists the mouse gestures and keys. `FlowchartPage.qml`
holds the chart and its geometry, the `Flow*.qml` files next to it draw the parts.

The file is [JSON Canvas](https://jsoncanvas.org), the open format of Obsidian's canvases, so it
opens there too. A node's `text` is its title on the first line (`# Title`) and, after that, the
body that only shows on hover. Three fields are added: `page`, a page of the attached document
(click the "p. 12" on the node to open the document there); `note: true`, a free-floating note
(its title is optional, its text always shows, on a lighter card; a note with neither is dropped);
and `collapsed: true`, a node whose arrows' targets (and theirs, on down) are folded away. On an
edge, `list: true` shows its end as an item of a list under its start (stacked, joined by a bracket
line, like the cases of a `switch`) instead of with an arrow; list items are laid out by themselves.
An edge with `kind: "relation"` is a relation ("x belongs to y", drawn dashed with an open head)
instead of a sequence ("first x, then y"). Sections, the titled rectangles behind nodes that belong
together, are JSON Canvas's own `group` nodes; a node is in one by being on it.
Reading is forgiving, for files written by hand or by an AI: `title`/`body` instead of `text`,
`from`/`to` on edges, and nodes without a position are laid out left to right along the arrows.
See `core/flowchart.py`.

To have an AI make one: the sparkles menu (or the buttons on an empty chart) copies a prompt that
explains the format; give it to a chat together with the document, copy the answer, and use
"Replace with the AI's answer (paste)".

Drag with the right or middle mouse button (or Shift and the left one) to move around, scroll to zoom,
hover a node to read its body. Under a node with arrows going out, a button folds away what they lead to
and shows it again; the node's right-click menu can also show only the next level, or everything. Every
change is written to the file a moment later; the file is read again whenever the tab is shown, so changes made
elsewhere come through.

## Notes from YouTube (browser extension)

On a YouTube video, press **N** (note) or **Q** (question): the video pauses and Marginalia comes up
on that video's tab with its note box open at that moment, the cursor in the text. A video that
isn't a resource yet opens the "New resource" dialog first (link and title filled in); once it is
created, the box opens the same way. A video in another workspace switches to that workspace.

Set it up once:

1. `powershell -ExecutionPolicy Bypass -File .\register_protocol.ps1` teaches Windows that
   `marginalia://` links open the app (your user only; `-Unregister` undoes it; run it again after
   moving the folder).
2. In Chrome: `chrome://extensions`, turn on *Developer mode*, *Load unpacked*, pick the
   `browser-extension` folder.
3. The first time you press N or Q, Chrome asks whether youtube.com may open Marginalia: tick
   *Always allow*.

How it works: the extension opens `marginalia://capture?kind=note&url=...&t=754&title=...`;
Windows starts `main.py --open <link>`. That start finds the app already running on the same
database through a local socket (`dailytodo/instance.py`), hands it the link and quits; with no app
running, it becomes the app. The link is read in `core/capture.py` (strictly: any web page could
open one) and acted on by `TodoController.capture`. Starting the app twice on the same database now
brings the running window to the front instead of opening a second one.

## Extending

- **New storage (e.g. an HTTP API):** implement `TodoRepository` in `dailytodo/storage/`,
  return it from `factory.py`, add its option to `config.py`.
- **New list in the UI:** subclass `KeyedListModel` with `ROLES` and `KEY`, expose it as a
  `Property(QObject)` on a controller.
- **New action:** add a `@Slot` to `TodoController` (or to the page's own object, e.g.
  `NotesSession`), emit a signal from the QML component and call the slot where the controller is
  known (e.g. `DayDelegate.qml` for todos).
- **Look and feel:** everything visual is in `qml/DailyTodo/Style/Theme.qml`. Depth comes from
  two controls used everywhere: `Controls/Surface.qml` (a raised panel: gradient, light top edge,
  soft shadow; cards, menus, dialogs) and `Controls/Well.qml` (an inset field with a focus ring).
  Reuse the shared pieces rather than styling one by hand: `AppDialog` + `DialogHeader` +
  `DialogButtons` (every modal), `AppPopup` (a small panel at a button), `AppMenu` (`toggleBelow`: the
  menu of a button), `QuietCard` (an entry in a list), `GlassPanel` (a box floating over the page),
  `SectionTitle` (a serif heading with an optional count), `EntryCard` (a note, question or
  answer, on every notes page), `NoteBox` (the box notes are written in) and `GlobalNotes`
  (a resource's global notes and Q&A, on the PDF and video tabs), `EntryMenu` (the right-click menu of a
  note or question), `Dock` + `DockTool` (the toolbar of a canvas: flowchart and Resource graph),
  `DocumentTool` (a button of a document's tab and the panel it opens), `ResourceActions` (a
  resource's right-click menu and its edit / delete dialogs: one instance in `Main.qml`, handed
  to the library, "Jump back in" and the resource tabs), `NumberField` and `LazyPage` (a page that
  unloads itself 5 minutes after it was left: Resource graph and Open questions).
- **Text:** everything that can hold something a person wrote goes through the same layers, in this
  order: references and links, then code and `$formulas$` (taken out whole, so a `*` in one means
  nothing), then bullets, headings, bold and italic, then what a search marked, then the screen. They
  are described in `Controls/TextLayers.qml`; `core/references.py` and `core/markdown.py` do the work.
  Use `ContentText { content: ... }` for any label and `ReferenceText` for text with links to click; a bare
  `Text` is only for fixed words (a test checks this). New markup is a layer there, and then works
  everywhere. Text out of a document is `literal`: only its search marks are drawn.
- **Startup animation:** `Views/GrowthRings.qml`, one shader (`shaders/growthrings.frag`): tree rings grow
  out of a spark while the name is written, then they burst open and the app shows through. It lies over
  the finished window, so any key or click can skip straight to the app. `app.py`
  decides whether it plays: not when the app is started by a link, when it is switched off in Global
  settings > Appearance, or when Windows' own animation effects are off. Its `UniformAnimator`s run on the
  render thread, so it stays smooth while the app is busy, and it is unloaded when it is over.
- **Holiday look:** a seasonal layer over all of this, switched in Global settings > Appearance: its
  colours are in `Style/Holiday.qml` (`Theme` takes them while it is on), its lights, trees and snow
  in `Views/HolidayDecor.qml`. It came in one commit, so reverting that commit removes it.
- **Todo flags:** a todo can be a *priority* (an ember flag before its text) and *in progress* (a
  half-filled amber checkbox), both switched from its right-click menu
  (`Controls/AppMenuToggle.qml`). Done and in progress rule each other out (the repository sees
  to it); a done todo keeps its priority.
- **Resource graph:** a board with a card per top tag. A card is an outline of its sub-tags (they
  fold) and resources, and the links run between the cards. A link ends at the row that is shown for
  its resource, so a folded tag stands for everything in it; with many links only one band per pair
  of cards is drawn, and hovering a resource lights up its own lines. Everything starts
  folded, so opening the page only shows the titles of the cards. A click on a resource's link count
  pins them and unfolds what they lead to. Long cards go on in more columns and long lists end in
  "12 more", so a card is never a long strip. The button on an unfolded tag sorts its own resources:
  newest first, oldest first, or A to Z (remembered per workspace). A flowchart that belongs to a document hangs
  right under it, or is joined to it by a dashed line when they are under different tags. Flowcharts have no
  status: they are stored as finished, always. The layout is `core/resource_graph.py`; the page is
  `ResourceGraphPage` with `GraphCard`, `GraphRow`, `GraphTagPanel` (the tag tree and the progress
  filter) and `GraphDock` (the toolbar). To keep it quick: moving around only moves and scales one
  item (nothing on the board may depend on the pan or the zoom), hover is worked out in one place,
  and rows are filled in when they come near the view.
- **Clicks and hover:** anything clicked uses `Controls/ClickHandler.qml` (not a plain
  `TapHandler`, which lets the click through to whatever is underneath, even through a popup), and
  anything that floats over the page as a plain item puts `Controls/InputBlocker.qml` at its back
  (so its empty parts stop clicks and hover too). Popups already stop both on their empty parts.
  `tests/test_click_through.py` checks this. `Backdrop` is the
  page background (`Theme.backdrop`: "ambient" or "dots"). The Overview adds `CapsLabel`,
  `PillLabel`, `ProgressOutline` and `KindTile` (in `Views/`); its timeline is a ruler with a date
  dial per day (`GraphSlice.qml`).
