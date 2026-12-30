import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl  // IconImage
import QtQuick.Layouts
import QtQuick.Pdf
import QtQuick.Shapes
import QtQuick.Effects
import DailyTodo.Style
import DailyTodo.Controls

// A PDF in its own tab: three columns split 2/7 : 3/7 : 2/7.
//   left   - Global Notes / Global Q&A (top, nearly all the height), page + zoom indicator (bottom)
//   centre - the PDF itself: our own page list (PdfPageImage per page) with large gaps
//   right  - Notes and Q&A for the page being viewed
// Press N to write a note and Q to ask a question; the switch in the box makes it local (this
// page) or global (no page). A question without an answer shows a box to type the answer in.
Item {
    id: view
    readonly property Item page: view        // (for a component whose own property is called `view`)

    required property var controller
    required property var actions            // the resource menu and dialogs (ResourceActions)

    signal unifiedRequested()                // "Unified page view": every note on one page, in a tab of its own

    // Set by the tab that hosts this page.
    property string title
    property string uri                      // absolute path of the PDF
    property int resourceId: -1
    // False for a resource that is not a PDF (a web link, a Word file...): there are no pages to
    // scroll, so this is a notes tab where the page of a note is typed in.
    property bool hasDocument: true

    // How far along this document is (a resource status). The end of the pages offers to mark it
    // finished. Kept in step with the resource's menu and the graph through the controller.
    property string status: "unopened"
    function loadStatus() {
        const info = controller.resourceInfo(resourceId)
        if (info.id !== undefined) status = info.status
    }
    Connections {
        target: view.controller
        function onResourceStatusChanged(id, newStatus) {
            if (id === view.resourceId) view.status = newStatus
        }
    }

    property int selectionPage: -1           // the page (0-based) whose text selection is the live one
    // A text box (note, answer, page field...) has the keyboard: copy/paste belong to it.
    readonly property bool textBoxFocused: {
        const item = Window.window ? Window.window.activeFocusItem : null
        return item !== null && typeof item.selectAll === "function"
    }

    // ---- highlights ----
    // Every highlight of this PDF ({ id, page, text, rects }): the pages draw their own.
    readonly property var highlightList: session ? session.highlights : []
    property int glowHighlight: -1           // the highlight to pulse (its note is being hovered)
    // Green highlights are abbreviations: the list behind the button at the bottom left.
    readonly property var abbreviations: highlightList.filter(h => h.color === "green" && h.text.trim() !== "")
                                                       .sort((a, b) => a.page - b.page)
    // ---- bookmarks ----
    // Pages marked with a title ({ id, page, title }, by page): the list behind the button at the
    // bottom left, and a ribbon on the page itself.
    readonly property var bookmarkList: session ? session.bookmarks : []
    function bookmarksOn(page) { return bookmarkList.filter(b => b.page === page) }
    function pageBookmarked(page) { return bookmarkList.some(b => b.page === page) }
    property string lastHighlightColor: "yellow"   // new highlights get the colour picked last
    // The text selected on a page once the mouse is released: { page (1-based), text, rects }.
    // Highlighting, noting or copying act on it. null when nothing is selected.
    property var activeSelection: null

    // The selection is dropped (every page clears its own when it is no longer the live one).
    function clearSelection() {
        activeSelection = null
        selectionPage = -2
    }
    // Highlight the selected passage for good. Returns the highlight's id, or -1.
    function highlightSelection() {
        const s = activeSelection
        if (!s || !session) return -1
        const id = session.addHighlight(s.page, s.text, s.rects, lastHighlightColor)
        if (id >= 0) clearSelection()
        return id
    }
    // Highlight the selection and start a note/question about it.
    function noteOnSelection(kind) {
        const s = activeSelection
        const id = highlightSelection()
        if (id >= 0) openBox(kind, { highlightId: id, quote: s.text, page: s.page,
                                      quoteColor: lastHighlightColor })
    }
    // The bounding box of every polygon of a selection, as [x, y, w, h] in PDF points. (QML cannot
    // read the points of a polygon, so Python does the measuring.)
    function rectsOf(geometry) {
        return session ? session.boundingRects(geometry) : []
    }
    property int currentPage: 1              // 1-based: the page near the top of the viewport
    readonly property int pageCount: doc.pageCount
    readonly property int maxPage: hasDocument ? Math.max(1, doc.pageCount) : 99999
    property real zoom: 1                    // 1 = page fits the column
    property bool dark: false                // invert the pages (see shaders/invert.frag)
    property bool noteBoxOpen: false
    property string boxKind: "note"          // what the floating box is writing: note | question
    property int editingNoteId: -1           // >= 0: the box edits that entry instead of adding one
    property bool boxGlobal: false           // new note/question: global (no page) instead of local
    property int boxHighlightId: -1          // >= 0: the new note/question is about this highlight
    property string boxQuote: ""
    property string boxQuoteColor: "yellow"
    property int boxPage: 0                  // the page a highlight-bound note will live on
    // The box asks which page a new local note is for (a resource without pages to scroll).
    readonly property bool askForPage: !hasDocument && editingNoteId < 0 && !boxGlobal
                                       && boxHighlightId < 0
    property bool wide: false                // give the PDF column more room (3/5 of the page)

    // ---- reading mode ----
    // The window goes full screen and only the document stays: either its pages, or just its text
    // reflowed into a calm column. Everything below the pointer is hazed, so the eye knows where
    // the line being read is.
    property bool reading: false
    property bool readingText: false         // the text alone (reflowed) instead of the pages
    property bool readingHaze: true          // haze what is below the pointer
    property int readingSize: 21             // font size of the reflowed text
    property string readingTone: "dark"      // dark | sepia | light: the desk and the text
    readonly property bool textLayout: reading && readingText
    readonly property var tones: ({
        dark:  { desk: "#1a1410", text: "#e6dccd", faint: "#8f8272" },
        sepia: { desk: "#eadfc4", text: "#3b2f22", faint: "#8a7a62" },
        light: { desk: "#f3f0ea", text: "#201c18", faint: "#8a847a" }
    })
    readonly property var tone: tones[readingTone]
    property int visibilityBeforeReading: Window.AutomaticVisibility

    function setReading(on) {
        if (on === reading || (on && !hasDocument)) return
        const w = Window.window
        const page = currentPage
        if (on) {
            if (w) {
                visibilityBeforeReading = w.visibility
                w.visibility = Window.FullScreen
                if (w.header) w.header.visible = false
            }
        } else if (w) {
            if (w.header) w.header.visible = true
            w.visibility = visibilityBeforeReading === Window.FullScreen ? Window.Maximized
                                                                         : visibilityBeforeReading
        }
        reading = on
        Qt.callLater(() => goToPage(page))       // the pages changed size: stay where we were
        Qt.callLater(() => view.forceActiveFocus())
    }
    function setReadingText(on) {
        const page = currentPage
        readingText = on
        Qt.callLater(() => goToPage(page))
    }
    function cycleTone() {
        readingTone = readingTone === "dark" ? "sepia" : readingTone === "sepia" ? "light" : "dark"
    }
    function setReadingSize(size) { readingSize = Math.max(14, Math.min(40, size)) }

    // The list that scrolls right now, how far along it is (0 - 1), and a scroll by `dy` pixels.
    readonly property var scroller: textLayout ? reader : pages
    readonly property real readingProgress: {
        const span = scroller.contentHeight - scroller.height
        return span > 0 ? Math.max(0, Math.min(1, (scroller.contentY - scroller.originY) / span)) : 0
    }
    function scrollReadingBy(dy) {
        const l = scroller
        const maxY = Math.max(l.originY, l.originY + l.contentHeight - l.height)
        keyScroll.stop()
        keyScroll.target = l
        keyScroll.to = Math.max(l.originY, Math.min(maxY, (keyScroll.running ? keyScroll.to : l.contentY) + dy))
        keyScroll.start()
    }
    NumberAnimation { id: keyScroll; property: "contentY"; duration: 220; easing.type: Easing.OutCubic }

    // The text of a page as paragraphs. A PDF only knows lines: join them again, undo a word split
    // by a hyphen at the end of a line, and start a new paragraph after a short line that ends a
    // sentence (the last line of a paragraph is shorter than the rest).
    function paragraphsOf(raw) {
        const lines = raw.replace(/\r/g, "").split("\n").map(l => l.trim())
        const lengths = lines.filter(l => l.length > 0).map(l => l.length).sort((a, b) => a - b)
        const full = lengths.length > 0 ? lengths[Math.floor(lengths.length * 0.8)] : 0
        const out = []
        let cur = ""
        for (let i = 0; i < lines.length; i++) {
            const l = lines[i]
            if (l === "") {
                if (cur !== "") { out.push(cur); cur = "" }
                continue
            }
            if (cur === "") cur = l
            else if (/[A-Za-zÀ-ɏ]-$/.test(cur) && /^[a-zß-ɏ]/.test(l)) cur = cur.slice(0, -1) + l
            else cur += " " + l
            const next = lines[i + 1]
            if (next !== undefined && next !== "" && l.length < full * 0.75 && /[.!?:"”)]$/.test(l)) {
                out.push(cur)
                cur = ""
            }
        }
        if (cur !== "") out.push(cur)
        return out
    }

    readonly property real columnGap: 20
    readonly property real centerWidth: reading ? Math.min(Math.max(320, width - 40), textLayout ? 820 : 980)
                                                : Math.max(320, width * (wide ? 0.6 : 0.46))
    readonly property real sideWidth: Math.max(140, (width - centerWidth) / 2 - columnGap)
    readonly property real pageGap: 48       // empty space between two pages
    readonly property real pageMargin: 22    // room for the sheet's shadow
    readonly property real minZoom: 0.5
    readonly property real maxZoom: 4

    // The notes of this PDF; asks the database for a page's notes only once scrolling settles.
    property var session: null

    // A presentation shows its PDF, and what is written in it besides the slides (speaker notes
    // and comments, per slide; read-only: they belong to the .pptx).
    property var slideAnnotations: []
    readonly property bool isPresentation: resourceId >= 0 && controller.isPresentation(resourceId)
    readonly property var slideInfo: {
        for (const a of slideAnnotations) {
            if (a.slide === currentPage) return a
        }
        return null
    }
    onResourceIdChanged: {
        loadStatus()
        if (resourceId >= 0 && session === null) {
            session = controller.createNotesSession(resourceId)
            session.loadNow(currentPage)
            slideAnnotations = controller.presentationAnnotations(resourceId)
        }
        resumeIfReady()
    }
    onCurrentPageChanged: if (session) session.setPage(currentPage)
    onVisibleChanged: if (!visible && reading) setReading(false)     // another tab: leave full screen
    Component.onDestruction: {
        if (reading && Window.window) setReading(false)
        saveProgress()
        if (session) session.dispose()
        if (finder) finder.dispose()
    }

    // "Continue where you left off": the page this PDF was closed on is stored in the client-side
    // database. Jump back to it once, as soon as the document is loaded and we know which it is.
    property bool resumed: false
    property int startPage: 0                // > 0: opened to show this page, whatever was saved
    function resumeIfReady() {
        if (resumed || resourceId < 0) return
        if (hasDocument && doc.status !== PdfDocument.Ready) return
        resumed = true
        const page = startPage > 0 ? startPage : controller.lastPdfPage(resourceId)
        if (!hasDocument) currentPage = Math.max(1, page)       // nothing to scroll: just the page
        else if (page > 1) Qt.callLater(() => goToPage(page))
        if (placeToShow) Qt.callLater(() => reveal(placeToShow))
    }

    // ---- a place picked in the search ----
    // { page, noteId, highlightId, isGlobal, isQuestion, rects }: go there and light it up for a while.
    property var placeToShow: null           // asked for before the document was loaded
    property int markedNote: -1
    property var foundRects: []              // where the words searched for are, on foundPage
    property int foundPage: 0
    Timer {
        id: foundTimer
        interval: 4000
        onTriggered: { view.markedNote = -1; view.glowHighlight = -1; view.foundPage = 0 }
    }
    function reveal(place) {
        if (!resumed) { placeToShow = Object.assign({}, placeToShow, place); return }
        placeToShow = null
        foundTimer.restart()
        if (place.page > 0 && place.page !== currentPage) goToPage(place.page)
        if (place.noteId > 0) {
            if (place.isGlobal) globalNotes.qa = place.isQuestion
            markedNote = place.noteId
        }
        const highlight = place.highlightId > 0 ? highlightList.find(h => h.id === place.highlightId) : null
        if (highlight) {
            glowHighlight = highlight.id
            if (highlight.rects.length > 0) scrollToPoint(highlight.page - 1, highlight.rects[0][0], highlight.rects[0][1])
        }
        if (place.rects && place.rects.length > 0) {
            foundRects = place.rects
            foundPage = place.page
            scrollToPoint(place.page - 1, place.rects[0][0], place.rects[0][1])
        }
    }
    Connections {
        target: view.controller.search
        function onLocated(id, page, rects) {
            if (id === view.resourceId && view.hasDocument) view.reveal({ page: page, rects: rects })
        }
    }
    // Written when the tab is closed (or the app quits). Never before the jump above has
    // happened, or a tab closed while still loading would overwrite the saved page with 1.
    function saveProgress() {
        if (resumed && resourceId >= 0 && (!hasDocument || doc.status === PdfDocument.Ready))
            controller.savePdfPage(resourceId, currentPage)
    }
    Connections {
        target: Qt.application
        function onAboutToQuit() { view.saveProgress() }
    }
    // An old .ppt is read by PowerPoint in the background: its notes arrive a moment after the tab.
    Connections {
        target: view.controller
        function onPresentationAnnotationsReady(id) {
            if (id === view.resourceId)
                view.slideAnnotations = view.controller.presentationAnnotations(id)
        }
    }
    Lazy { id: presentationInfo; sourceComponent: PresentationInfoDialog { controller: view.controller } }

    function updateCurrentPage() {
        if (doc.pageCount === 0) return
        // The page at 30% of the viewport height: stable after jumping to a page (it sits at the
        // top), and it changes about when the next page has come well into view.
        const list = scroller
        let i = list.indexAt(list.contentX + list.width / 2, list.contentY + list.height * 0.3)
        if (list.atYEnd) i = doc.pageCount - 1     // the last page may never reach the middle
        if (i >= 0) currentPage = i + 1
    }

    function goToPage(page) {
        if (!hasDocument) {                      // no pages to scroll: only the page number changes
            currentPage = Math.max(1, Math.min(maxPage, page))
            return
        }
        const p = Math.max(1, Math.min(doc.pageCount, page))
        scroller.positionViewAtIndex(p - 1, ListView.Beginning)
        updateCurrentPage()
    }

    // Zoom by `factor`, keeping the point under (mx, my) (viewport coordinates) where it is.
    function zoomBy(factor, mx, my) {
        const next = Math.max(minZoom, Math.min(maxZoom, zoom * factor))
        if (next === zoom) return
        const fx = (pages.contentX - pages.originX + mx) / pages.contentWidth
        const fy = (pages.contentY - pages.originY + my) / pages.contentHeight
        zoom = next
        Qt.callLater(function () {        // after the pages have been laid out at the new size
            pages.contentX = pages.originX + fx * pages.contentWidth - mx
            pages.contentY = pages.originY + fy * pages.contentHeight - my
            pages.returnToBounds()
            updateCurrentPage()
        })
    }

    function resetZoom() { zoomBy(1 / zoom, pages.width / 2, pages.height / 2) }

    // ---- Autoscroll: hold the middle button, move the pointer away from the marker to scroll
    // (faster the further away); releasing the button stops it.
    property bool autoScrolling: false
    property point autoOrigin: Qt.point(0, 0)
    property point autoPointer: Qt.point(0, 0)

    function startAutoScroll(p) {
        autoOrigin = p
        autoPointer = p
        autoScrolling = true
    }
    function stopAutoScroll() { autoScrolling = false }

    function autoSpeed(distance) {       // pixels per tick; a small dead zone around the marker
        const beyond = Math.abs(distance) - 12
        return beyond > 0 ? Math.sign(distance) * beyond * 0.12 : 0
    }

    Timer {
        interval: 16
        repeat: true
        running: view.autoScrolling
        onTriggered: {
            const minY = pages.originY
            const maxY = pages.originY + Math.max(0, pages.contentHeight - pages.height)
            pages.contentY = Math.max(minY, Math.min(maxY,
                pages.contentY + view.autoSpeed(view.autoPointer.y - view.autoOrigin.y)))
            const maxX = pages.originX + Math.max(0, pages.contentWidth - pages.width)
            pages.contentX = Math.max(pages.originX, Math.min(maxX,
                pages.contentX + view.autoSpeed(view.autoPointer.x - view.autoOrigin.x)))
        }
    }

    // Open the floating box. kind: "note" | "question".
    // opts: { editId, text } to edit an existing entry.
    function openBox(kind, opts) {
        if (session === null) return
        const o = opts || {}
        boxKind = kind
        editingNoteId = o.editId !== undefined ? o.editId : -1
        boxGlobal = false
        boxHighlightId = o.highlightId !== undefined ? o.highlightId : -1
        boxQuote = o.quote || ""
        boxQuoteColor = o.quoteColor || "yellow"
        boxPageField.text = String(currentPage)
        boxPage = o.page || 0
        noteBoxOpen = true
        noteBox.input.text = o.text || ""
        Qt.callLater(function () { noteBox.input.grabFocus() })
    }

    function closeNoteBox() {
        noteBoxOpen = false
        editingNoteId = -1
        view.forceActiveFocus()
    }

    function saveNote() {
        const text = noteBox.input.text
        if (text.trim() === "") return
        if (askForPage) {                       // the typed page becomes the page being viewed
            const typed = parseInt(boxPageField.text)
            if (typed >= 1) currentPage = Math.min(typed, maxPage)
        }
        if (editingNoteId >= 0) session.editNote(editingNoteId, text)
        else if (boxHighlightId >= 0 && boxKind === "question") session.addQuestionTo(text, boxHighlightId)
        else if (boxHighlightId >= 0) session.addNoteTo(text, boxHighlightId)
        else if (boxKind === "question") session.addQuestion(text, boxGlobal)
        else session.addNote(text, boxGlobal)
        closeNoteBox()
    }

    // Plain letters never reach these while a text field has focus (it keeps them for typing).
    Shortcut {
        sequence: "N"
        enabled: view.visible && !view.noteBoxOpen
        onActivated: view.openBox("note")
    }
    Shortcut {
        sequence: "Q"
        enabled: view.visible && !view.noteBoxOpen
        onActivated: view.openBox("question")
    }
    // B bookmarks the page that is showing: the bookmarks list opens with its title field ready
    Shortcut {
        sequence: "B"
        enabled: view.visible && view.hasDocument && !view.noteBoxOpen && !view.reading
        onActivated: bookmarks.show()
    }
    // H highlights the selected text for good
    Shortcut {
        sequence: "H"
        enabled: view.visible && !view.noteBoxOpen && view.activeSelection !== null
        onActivated: view.highlightSelection()
    }

    // Reading mode: R toggles it. Inside it: Esc leaves, T pages / text, F the haze, PageUp /
    // PageDown scroll, the arrows turn the page. (Space is the search, here as everywhere.)
    readonly property bool readingKeys: visible && reading && !noteBoxOpen && !searchOpen && !textBoxFocused
    Shortcut {
        sequence: "R"
        enabled: view.visible && view.hasDocument && !view.noteBoxOpen && !view.textBoxFocused
        onActivated: view.setReading(!view.reading)
    }
    Shortcut {
        sequence: "Escape"
        enabled: view.readingKeys
        onActivated: view.setReading(false)
    }
    Shortcut {
        sequence: "T"
        enabled: view.readingKeys
        onActivated: view.setReadingText(!view.readingText)
    }
    Shortcut {
        sequence: "F"
        enabled: view.readingKeys
        onActivated: view.readingHaze = !view.readingHaze
    }
    Shortcut {
        sequence: "PgDown"
        enabled: view.readingKeys
        onActivated: view.scrollReadingBy(view.scroller.height * 0.85)
    }
    Shortcut {
        sequence: "PgUp"
        enabled: view.readingKeys
        onActivated: view.scrollReadingBy(-view.scroller.height * 0.85)
    }
    Shortcut {
        sequence: "Right"
        enabled: view.readingKeys
        onActivated: view.goToPage(view.currentPage + 1)
    }
    Shortcut {
        sequence: "Left"
        enabled: view.readingKeys
        onActivated: view.goToPage(view.currentPage - 1)
    }

    // ------------------------------------------------------------------ search (Ctrl+F)
    // Looks through the whole document (dailytodo/ui/document_search.py, off this thread), beginning
    // at the page that is showing. Every match is marked on its page and along the scroll bar, the
    // current one is outlined; see PdfSearchBar.qml for the keys.
    property bool searchOpen: false
    property var finder: null                        // made when the search is first opened
    property var currentMatchBoxes: []               // where the current match is, on its page
    property bool goToMatch: false                   // ... and it still has to be brought into view
    property real searchLeftAt: NaN                  // where the last jump to a match left the page

    function openSearch() {
        if (!hasDocument) return
        if (!finder) finder = controller.createDocumentSearch(uri)
        if (!searchOpen) {
            finder.open(currentPage)
            searchLeftAt = scroller.contentY
            searchOpen = true
            runSearch()                              // (what was typed the last time)
        }
        Qt.callLater(searchBar.focusField)
    }
    function closeSearch() {
        searchOpen = false
        if (finder) finder.close()
        view.forceActiveFocus()
    }
    function runSearch() {
        if (!searchOpen) return
        // Scrolled since the last jump: search on from here. Otherwise typing on starts from the
        // same place every time, so it doesn't wander off with every letter.
        const page = scroller.contentY === searchLeftAt ? 0 : currentPage
        typing.restart()
        finder.run(searchBar.text, searchBar.wholeWord, page)
    }
    function stepMatch(by) {
        typing.stop()
        if (finder) finder.step(by)
    }
    // The page only jumps once typing pauses: every letter can lead somewhere else.
    Timer { id: typing; interval: 140; onTriggered: view.showMatch() }
    function showMatch() {
        currentMatchBoxes = finder.currentBoxes()
        if (typing.running || !goToMatch || finder.currentPage < 1) return
        if (textLayout) {                            // just the text: the page is as close as it gets
            goToMatch = false
            goToPage(finder.currentPage)
        } else if (currentMatchBoxes.length > 0) {
            goToMatch = false
            const box = currentMatchBoxes[0]
            if (!pointInView(finder.currentPage - 1, box[0], box[1]))
                scrollToPoint(finder.currentPage - 1, box[0], box[1], searchBar.y + searchBar.covers + 40)
        }
        searchLeftAt = scroller.contentY
    }
    Connections {
        target: view.finder
        function onCurrentChanged() { view.goToMatch = true; view.showMatch() }
        function onMarksReady(page) { if (page === view.finder.currentPage) view.showMatch() }
    }
    // Whether a point of a page is well in view: not at the edges, not under the search bar or its list.
    function pointInView(index, px, py) {
        const item = pages.itemAtIndex(index)
        if (!item) return false
        const scale = (pages.contentWidth - 2 * pageMargin) / doc.pagePointSize(index).width
        const x = pageMargin + px * scale - pages.contentX
        const y = item.y + pageGap / 2 + py * scale - pages.contentY
        return y > searchBar.y + searchBar.covers + 10 && y < pages.height * 0.85 && x > 0 && x < pages.width - 40
    }
    // Scroll so that a point of a page (0-based; in PDF points) is a third of the way down, or as far
    // down as `below`.
    function scrollToPoint(index, px, py, below) {
        if (!hasDocument || textLayout) return       // (just the text: there is no such point)
        pages.positionViewAtIndex(index, ListView.Beginning)
        const item = pages.itemAtIndex(index)
        if (!item) return
        const points = doc.pagePointSize(index)
        const scale = (pages.contentWidth - 2 * pageMargin) / points.width
        const y = item.y + pageGap / 2 + py * scale
        const maxY = pages.originY + Math.max(0, pages.contentHeight - pages.height)
        pages.contentY = Math.max(pages.originY, Math.min(maxY, y - Math.max(below || 0, pages.height * 0.3)))
        if (zoom > 1) {
            const x = pageMargin + px * scale
            pages.contentX = Math.max(pages.originX, Math.min(pages.originX + pages.contentWidth - pages.width,
                                                              x - pages.width / 2))
        }
        updateCurrentPage()
    }

    Shortcut {
        sequence: "Ctrl+F"
        enabled: view.visible && view.hasDocument
        onActivated: view.openSearch()
    }
    Shortcut {
        sequence: "F3"
        enabled: view.visible && view.searchOpen
        onActivated: view.stepMatch(1)
    }
    Shortcut {
        sequence: "Shift+F3"
        enabled: view.visible && view.searchOpen
        onActivated: view.stepMatch(-1)
    }

    // ------------------------------------------------ list entries (shared by local and global)
    // Right-click on an entry: Edit / Delete / move between global and local.
    EntryMenu {
        id: localMenu
        parent: view
        controller: view.controller
        session: view.session
        readonly property bool canUseSelection: view.activeSelection !== null
                                                && view.activeSelection.page === view.currentPage
        // answers can't be tied to a highlight (only the note or question itself)
        readonly property bool linkable: entry !== null && entry.canLink

        AppMenuItem {
            text: "Move to global"
            onTriggered: view.session.moveToGlobal(localMenu.entry.noteId)
        }
        EntryMenu.ConvertItem { of: localMenu }
        AppMenuItem {
            shown: localMenu.linkable && localMenu.entry.highlightId < 0 && localMenu.canUseSelection
            text: "Link to selected text"
            onTriggered: {
                const id = view.highlightSelection()
                if (id >= 0) view.session.linkNote(localMenu.entry.noteId, id)
            }
        }
        AppMenuItem {
            shown: localMenu.linkable && localMenu.entry.highlightId >= 0
            text: "Unlink from highlight"
            onTriggered: view.session.unlinkNote(localMenu.entry.noteId)
        }
    }
    EntryMenu {
        id: globalMenu
        parent: view
        controller: view.controller
        session: view.session
        AppMenuItem {
            text: "To local (this page)"
            onTriggered: view.session.moveToPage(globalMenu.entry.noteId, view.currentPage)
        }
        AppMenuItem {
            text: "To local: choose a page..."
            onTriggered: pagePrompt.ask(globalMenu.entry.noteId)
        }
        EntryMenu.ConvertItem { of: globalMenu }
    }

    // Left-click on a highlight: pick its colour from a row of swatches.
    function showColorPopover(highlight, item, position) {
        const p = item.mapToItem(view, position.x, position.y)
        colorPopover.highlightId = highlight.id
        colorPopover.openAt(p.x, p.y, highlight.color)
    }
    ColorPopover {
        id: colorPopover
        parent: view
        property int highlightId: -1
        onPicked: (color) => {
            // new highlights get the colour picked last, but never "transparent": a new highlight
            // that you can't see would only be confusing
            if (color !== "none") view.lastHighlightColor = color
            view.session.setHighlightColor(highlightId, color)
        }
    }

    // Right-click on a highlight in the PDF.
    function showHighlightMenu(highlight, item, position) {
        const p = item.mapToItem(view, position.x, position.y)
        highlightMenu.highlight = highlight
        highlightMenu.popup(p.x, p.y)
    }
    CrudMenu {
        id: highlightMenu
        property var highlight: ({ id: -1, page: 0, text: "", color: "yellow" })
        canEdit: false
        onDeleteTriggered: view.session.deleteHighlight(highlight.id)
        topBefore: [
            MenuIconButton {
                text: "Copy"
                iconSource: Theme.iconCopy
                onTriggered: view.controller.copyText(highlightMenu.highlight.text)
            }
        ]
        AppMenuItem {
            text: "Add note"
            onTriggered: view.openBox("note", { highlightId: highlightMenu.highlight.id,
                                               quote: highlightMenu.highlight.text,
                                               quoteColor: highlightMenu.highlight.color,
                                               page: highlightMenu.highlight.page })
        }
        AppMenuItem {
            text: "Add question"
            onTriggered: view.openBox("question", { highlightId: highlightMenu.highlight.id,
                                                   quote: highlightMenu.highlight.text,
                                                   quoteColor: highlightMenu.highlight.color,
                                                   page: highlightMenu.highlight.page })
        }
    }

    // One entry of any of the lists: a note, or a question or one of its answers (EntryCard).
    // Hovering one that is tied to a highlight makes that highlight pulse in the PDF.
    Component {
        id: entryDelegate

        EntryCard {
            id: entry
            required isGlobal
            required highlightId
            required quote
            required quoteColor
            width: ListView.view.width
            controller: view.controller
            session: view.session
            marked: noteId === view.markedNote
            onEditRequested: (kind, text) => view.openBox(kind, { editId: noteId, text: text })
            onMenuRequested: (position) => (isGlobal ? globalMenu : localMenu).openFor(entry, position)
            onHoveredChanged: if (highlightId >= 0) view.glowHighlight = hovered ? highlightId : -1
            Component.onDestruction: if (view.glowHighlight === highlightId) view.glowHighlight = -1
        }
    }
    // Asks for the page a global note / question should become local to.
    AppDialog {
        id: pagePrompt
        property int noteId: -1

        function ask(id) {
            noteId = id
            pageInput.text = view.currentPage
            open()
        }
        function confirm() {
            if (!pageInput.acceptableInput) return
            view.session.moveToPage(noteId, parseInt(pageInput.text))
            close()
        }

        width: 300
        onOpened: {
            pageInput.forceActiveFocus()
            pageInput.selectAll()
        }

        contentItem: ColumnLayout {
            spacing: 14

            DialogTitle { text: "Move to which page?" }
            AppTextField {
                id: pageInput
                Layout.fillWidth: true
                placeholderText: view.hasDocument ? "1 - " + view.pageCount : "page"
                validator: IntValidator { bottom: 1; top: view.maxPage }
                inputMethodHints: Qt.ImhDigitsOnly
                onAccepted: pagePrompt.confirm()
            }
            DialogButtons {
                acceptText: "Move"
                acceptEnabled: pageInput.acceptableInput
                onAccepted: pagePrompt.confirm()
                onCancelled: pagePrompt.close()
            }
        }
    }
    PdfDocument {
        id: doc
        source: view.hasDocument && view.uri !== "" ? view.controller.fileUrl(view.uri) : ""
        onStatusChanged: view.resumeIfReady()
    }


    // ------------------------------------------------------------------ left column
    ColumnLayout {
        visible: !view.reading
        anchors.left: parent.left
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.margins: 12
        width: view.sideWidth
        spacing: 14

        // Top part: global notes and global Q&A share one list; the switch picks which it shows.
        GlobalNotes {
            id: globalNotes
            markedNote: view.markedNote
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredHeight: 1
            session: view.session
            delegate: entryDelegate
        }

        // What the page links to, and what links back to this document.
        ConnectionsPanel {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredHeight: 1
            session: view.session
            controller: view.controller
            actions: view.actions
            currentPage: view.currentPage
            onPageRequested: (page) => view.goToPage(page)
        }

        // Bottom part: the flowcharts of this document (and a new one) and export, as plain icons.
        // (The page number and the view controls float over the PDF, see `viewBar`.) A Flow, so
        // they wrap when the column is narrow.
        Flow {
            Layout.fillWidth: true
            Layout.leftMargin: 14
            spacing: 18

            // The flowcharts attached to this document, and a new one.
            DocumentTool {
                id: flowcharts
                visible: view.hasDocument               // a PDF or a presentation
                property var charts: []
                function refresh() { charts = view.resourceId >= 0 ? view.controller.flowchartsOf(view.resourceId) : [] }
                Component.onCompleted: refresh()
                Connections {
                    target: view
                    function onResourceIdChanged() { flowcharts.refresh() }
                }
                Connections {
                    target: view.controller
                    function onAttachmentsChanged() { flowcharts.refresh() }
                    function onResourceViewChanged() { flowcharts.refresh() }
                }
                label: "Flowcharts"
                iconSource: Theme.iconFlowchart
                count: charts.length
                countTint: Theme.resourceFlowchart
                panel: AppMenu {
                    Repeater {
                        model: flowcharts.charts
                        AppMenuItem {
                            required property var modelData
                            text: modelData.name
                            iconSource: Theme.iconFlowchart
                            tint: modelData.missing ? Theme.textFaint : Theme.text
                            onTriggered: view.controller.openResourceById(modelData.id)
                        }
                    }
                    AppMenuSeparator { shown: flowcharts.charts.length > 0 }
                    AppMenuItem {
                        text: "New flowchart"
                        iconSource: Theme.iconPlus
                        onTriggered: view.controller.createFlowchart(view.title + " - flowchart", view.resourceId)
                    }
                }
            }
            // Pages marked with a title. B opens the list with the field ready to name this page.
            DocumentTool {
                id: bookmarks
                visible: view.hasDocument
                label: "Bookmarks (B)"
                iconSource: view.pageBookmarked(view.currentPage) ? Theme.iconBookmarkFilled : Theme.iconBookmark
                count: view.bookmarkList.length
                panel: BookmarksPopup { view: page }
            }
            DocumentTool {
                visible: view.hasDocument
                label: "Abbreviations"
                iconSource: Theme.iconAbbreviations
                count: view.abbreviations.length
                countTint: Theme.highlightColor("green")
                panel: AbbreviationsPopup { view: page }
            }
            // Export what was written about this PDF.
            DocumentTool {
                label: "Export"
                iconSource: Theme.iconExport
                panel: AppMenu {
                    AppMenuItem {
                        text: "Unified page view"
                        iconSource: Theme.iconGrid
                        onTriggered: view.unifiedRequested()
                    }
                    AppMenuItem {
                        shown: view.isPresentation
                        text: "Presentation info..."
                        iconSource: Theme.iconInfo
                        onTriggered: presentationInfo.get().show(view.resourceId)
                    }
                    AppMenuItem {
                        text: "To Markdown"
                        iconSource: Theme.iconDocument
                        onTriggered: view.controller.exportPdfMarkdown(view.resourceId, view.title)
                    }
                }
            }
        }
    }
    // ------------------------------------------------------- page and view controls
    PdfViewBar {
        view: page
        z: 8
        width: view.centerWidth
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
    }

    // ----------------------------------------------------------------- centre column
    // The PDF stands in front of the side columns: a raised panel behind it, throwing a wide
    // shadow onto them, and drawn above them (the side columns are at z 0).
    // Reading mode: the whole window is the desk.
    Rectangle {
        visible: view.reading
        anchors.fill: parent
        z: 0.5
        color: view.tone.desk
    }
    Item {
        id: stage
        visible: view.hasDocument && !view.reading
        z: 1
        width: view.centerWidth
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        anchors.bottom: parent.bottom

        RectangularShadow {
            anchors.fill: parent
            blur: 56
            spread: 4
            color: Qt.rgba(0, 0, 0, 0.55)
        }
        Rectangle {
            anchors.fill: parent
            gradient: Gradient {
                orientation: Gradient.Horizontal
                GradientStop { position: 0; color: Theme.panelRaised }
                GradientStop { position: 0.5; color: Theme.panel }
                GradientStop { position: 1; color: Theme.panelRaised }
            }
            // light edges, like the top edge of a Surface
            Rectangle { width: 1; height: parent.height; color: Theme.hairlineStrong }
            Rectangle { x: parent.width - 1; width: 1; height: parent.height; color: Theme.hairlineStrong }
        }
    }
    ListView {
        id: pages
        visible: view.hasDocument && !view.textLayout
        z: 2
        width: view.centerWidth
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        clip: true                                   // zoomed pages never leave the column
        model: doc.pageCount
        boundsBehavior: Flickable.StopAtBounds
        flickableDirection: Flickable.HorizontalAndVerticalFlick
        contentWidth: width * view.zoom
        onContentYChanged: view.updateCurrentPage()
        onHeightChanged: view.updateCurrentPage()

        ScrollBar.vertical: AppScrollBar { z: 6 }
        ScrollBar.horizontal: AppScrollBar { z: 6 }      // only appears when zoomed in

        footer: Item {
            width: pages.contentWidth
            height: 150

            EndOfDocument {
                x: Math.min(pages.contentWidth, pages.width) / 2 - width / 2
                y: 8
                controller: view.controller
                resourceId: view.resourceId
                status: view.status
            }
        }

        delegate: Item {
            id: pageItem
            required property int index
            readonly property size points: doc.pagePointSize(index)

            width: pages.contentWidth
            height: paper.height + view.pageGap

            // The sheet lies on the desk: a soft shadow under it.
            RectangularShadow {
                anchors.fill: paper
                radius: 3
                offset.y: 6
                blur: 22
                spread: -2
                color: Qt.rgba(0, 0, 0, 0.5)
            }

            // White paper under the (transparent) page rendering. In dark mode the whole sheet
            // is inverted by a shader.
            Item {
                id: paper
                x: view.pageMargin
                y: view.pageGap / 2
                width: pageItem.width - 2 * view.pageMargin
                height: pageItem.points.width > 0
                        ? width * pageItem.points.height / pageItem.points.width : width * 1.4

                layer.enabled: view.dark
                layer.effect: ShaderEffect {
                    fragmentShader: Qt.resolvedUrl("shaders/invert.frag.qsb")
                }

                Rectangle {
                    anchors.fill: parent
                    radius: 3
                    color: "white"
                }
                PdfPageImage {
                    anchors.fill: parent
                    z: 1
                    document: doc
                    source: doc.source              // (the same, or it warns that they differ)
                    currentFrame: pageItem.index
                    asynchronous: true
                    fillMode: Image.PreserveAspectFit
                    sourceSize.width: width * Screen.devicePixelRatio
                }
            }

            // A bookmarked page wears a ribbon at its top right corner (its titles on hover).
            IconImage {
                id: ribbon
                readonly property var marks: view.bookmarksOn(pageItem.index + 1)
                visible: marks.length > 0
                z: 3
                x: paper.x + paper.width - width - 18
                y: paper.y - 3
                source: Theme.iconBookmarkFilled
                sourceSize: Qt.size(22, 28)
                color: Theme.accentHover
                HoverHandler { id: ribbonHover }
                AppToolTip {
                    text: ribbon.marks.map(b => b.title).join("\n")
                    shown: ribbonHover.hovered
                }
            }

            // ---- text selection and highlights ----
            // Left-drag over the page selects text (it no longer pans the page: use the wheel,
            // the scroll bars or the middle button). Sits over the paper, in its coordinates, and
            // outside the paper's layer so dark mode doesn't invert the handlers' geometry.
            Item {
                id: selectionLayer
                x: paper.x
                y: paper.y
                width: paper.width
                height: paper.height
                // pixels per PDF point
                readonly property real pageScale: pageItem.points.width > 0
                                                  ? width / pageItem.points.width : 1
                // the permanent highlights of this page
                readonly property var pageHighlights:
                    view.highlightList.filter(h => h.page === pageItem.index + 1)

                function highlightAt(position) {
                    const px = position.x / pageScale
                    const py = position.y / pageScale
                    for (const h of pageHighlights)
                        for (const r of h.rects)
                            if (px >= r[0] && px <= r[0] + r[2] && py >= r[1] && py <= r[1] + r[3])
                                return h
                    return null
                }

                PdfSelection {
                    id: selection
                    document: doc
                    page: pageItem.index
                    from: Qt.point(selectDrag.centroid.pressPosition.x / selectionLayer.pageScale,
                                   selectDrag.centroid.pressPosition.y / selectionLayer.pageScale)
                    to: Qt.point(selectDrag.centroid.position.x / selectionLayer.pageScale,
                                 selectDrag.centroid.position.y / selectionLayer.pageScale)
                    hold: !selectDrag.active && !selectTap.pressed
                }

                // Once the mouse is released with text selected, the viewer knows what is selected
                // (the toolbar below, "H", and the note menus work on it).
                function syncSelection() {
                    if (selection.text !== "" && selection.hold) {
                        view.activeSelection = {
                            page: pageItem.index + 1,
                            text: selection.text.replace(/\s+/g, " ").trim(),
                            rects: view.rectsOf(selection.geometry)
                        }
                    } else if (selection.text === "" && view.selectionPage === pageItem.index) {
                        view.activeSelection = null
                    }
                }
                Connections {
                    target: selection
                    function onTextChanged() { selectionLayer.syncSelection() }
                    function onHoldChanged() { selectionLayer.syncSelection() }
                }

                // Everything below is drawn OVER the page image (z > 1), see-through, like the
                // search matches. Under it would look nicer (black text on the marker), but a page
                // that paints its own opaque background (slides exported from PowerPoint) would
                // hide it completely. Being inside the paper it is inverted with it in dark mode.
                // The transient selection:
                Shape {
                    parent: paper
                    anchors.fill: parent
                    z: 1.5
                    ShapePath {
                        strokeWidth: 0
                        fillColor: Qt.alpha(Theme.selection, 0.35)
                        scale: Qt.size(selectionLayer.pageScale, selectionLayer.pageScale)
                        PathMultiline { paths: selection.geometry }
                    }
                }
                // The permanent highlights. One whose note is hovered pulses and glows.
                Item {
                    parent: paper
                    anchors.fill: parent
                    z: 1.4
                    Repeater {
                        model: selectionLayer.pageHighlights
                        delegate: Item {
                            id: marker
                            required property var modelData
                            readonly property bool glowing: view.glowHighlight === modelData.id
                            property real pulse: 0
                            anchors.fill: parent

                            SequentialAnimation on pulse {
                                running: marker.glowing
                                loops: Animation.Infinite
                                NumberAnimation { to: 1; duration: 500; easing.type: Easing.InOutSine }
                                NumberAnimation { to: 0.15; duration: 500; easing.type: Easing.InOutSine }
                            }
                            onGlowingChanged: if (!glowing) pulse = 0

                            Repeater {
                                model: marker.modelData.rects
                                delegate: Item {
                                    required property var modelData
                                    x: modelData[0] * selectionLayer.pageScale
                                    y: modelData[1] * selectionLayer.pageScale
                                    width: modelData[2] * selectionLayer.pageScale
                                    height: modelData[3] * selectionLayer.pageScale

                                    Rectangle {          // the glow around the marker
                                        anchors.fill: parent
                                        anchors.margins: -4
                                        radius: 5
                                        color: Qt.alpha("#ff9a1f", 0.45 * marker.pulse)
                                        border.width: 2
                                        border.color: Qt.alpha("#ff9a1f", marker.pulse)
                                        visible: marker.glowing
                                    }
                                    Rectangle {
                                        anchors.fill: parent
                                        radius: 2
                                        // a transparent highlight has no marker at all (its halo still shows)
                                        color: marker.modelData.color === "none" ? "transparent"
                                             : Qt.alpha(Theme.highlightColor(marker.modelData.color),
                                                        0.4 + 0.3 * marker.pulse)
                                    }
                                }
                            }
                        }
                    }
                }

                // The words that were searched for, when this page was opened from the search.
                Repeater {
                    parent: paper
                    model: view.foundPage === pageItem.index + 1 ? view.foundRects : []
                    Rectangle {
                        required property var modelData
                        parent: paper
                        z: 2
                        x: modelData[0] * selectionLayer.pageScale - 3
                        y: modelData[1] * selectionLayer.pageScale - 2
                        width: modelData[2] * selectionLayer.pageScale + 6
                        height: modelData[3] * selectionLayer.pageScale + 4
                        radius: 4
                        color: Qt.alpha("#ff9a1f", 0.30)
                        border.width: 2
                        border.color: "#ff7a1a"
                        NumberAnimation on opacity { from: 0; to: 1; duration: 260 }
                    }
                }

                // The search matches: every one marked (as one shape, there can be hundreds), the
                // current one outlined and stronger. Over the page like the highlights, above them.
                Item {
                    id: matchLayer
                    parent: paper
                    anchors.fill: parent
                    z: 2
                    visible: view.searchOpen
                    property string marks: ""
                    function refresh() { marks = view.finder ? view.finder.marksOn(pageItem.index + 1) : "" }
                    Connections {
                        target: view.finder
                        function onMarksReady(page) { if (page === 0 || page === pageItem.index + 1) matchLayer.refresh() }
                        function onChanged() { if (matchLayer.marks === "") matchLayer.refresh() }
                    }
                    Component.onCompleted: refresh()

                    Shape {
                        anchors.fill: parent
                        visible: matchLayer.marks !== ""
                        ShapePath {
                            strokeWidth: -1
                            fillColor: Qt.alpha("#ffd23f", 0.42)
                            fillRule: ShapePath.WindingFill
                            scale: Qt.size(selectionLayer.pageScale, selectionLayer.pageScale)
                            PathSvg { path: matchLayer.marks }
                        }
                    }
                    Repeater {                               // the current match
                        model: view.searchOpen && view.finder && view.finder.currentPage === pageItem.index + 1
                               ? view.currentMatchBoxes : []
                        Rectangle {
                            required property var modelData
                            x: modelData[0] * selectionLayer.pageScale - 3
                            y: modelData[1] * selectionLayer.pageScale - 3
                            width: modelData[2] * selectionLayer.pageScale + 6
                            height: modelData[3] * selectionLayer.pageScale + 6
                            radius: 3
                            color: Qt.alpha("#ff9a1f", 0.32)
                            border.width: 2
                            border.color: "#ff7a1a"
                        }
                    }
                }
                DragHandler {
                    id: selectDrag
                    target: null
                    acceptedButtons: Qt.LeftButton
                    acceptedDevices: PointerDevice.Mouse | PointerDevice.Stylus
                    onActiveChanged: if (active) {
                        view.selectionPage = pageItem.index
                        view.activeSelection = null
                    }
                }
                TapHandler {
                    id: selectTap
                    acceptedButtons: Qt.LeftButton
                    acceptedDevices: PointerDevice.Mouse | PointerDevice.Stylus
                    onPressedChanged: if (pressed) {
                        view.selectionPage = pageItem.index
                        view.activeSelection = null
                    }
                    // a click (not a drag) on a highlight: choose its colour
                    onTapped: (eventPoint) => {
                        const hit = selectionLayer.highlightAt(eventPoint.position)
                        if (hit) view.showColorPopover(hit, selectionLayer, eventPoint.position)
                    }
                }
                // Right-click on a highlight: copy it, add a note or question, remove it.
                TapHandler {
                    acceptedButtons: Qt.RightButton
                    onTapped: (eventPoint) => {
                        const hit = selectionLayer.highlightAt(eventPoint.position)
                        if (hit) view.showHighlightMenu(hit, selectionLayer, eventPoint.position)
                    }
                }

                // only one page keeps a selection, so Ctrl+C is never ambiguous
                Connections {
                    target: view
                    function onSelectionPageChanged() {
                        if (view.selectionPage !== pageItem.index) selection.clear()
                    }
                }
                // Ctrl+C copies the selection, unless a text box has the keyboard (it copies its own)
                Shortcut {
                    sequences: [StandardKey.Copy]
                    enabled: view.visible && selection.text !== "" && !view.textBoxFocused
                    onActivated: view.controller.copyText(selection.text)
                }
            }

            // What to do with the selected text, right under it: highlight it, write a note or a
            // question about it (which highlights it too), or copy it.
            Item {
                id: toolbar
                readonly property var sel: view.activeSelection
                readonly property bool mine: sel !== null && sel.page === pageItem.index + 1
                readonly property var last: mine && sel.rects.length > 0 ? sel.rects[sel.rects.length - 1] : null
                visible: mine && last !== null
                z: 5
                x: last ? Math.max(paper.x, Math.min(paper.x + last[0] * selectionLayer.pageScale,
                                                     pageItem.width - width - 8)) : 0
                y: last ? paper.y + (last[1] + last[3]) * selectionLayer.pageScale + 6 : 0
                width: toolbarRow.implicitWidth + 10
                height: 38

                Surface {
                    anchors.fill: parent
                    elevation: 2
                    radius: height / 2
                }
                InputBlocker {}                             // clicks here are not clicks on the page

                Row {
                    id: toolbarRow
                    anchors.centerIn: parent
                    spacing: 2
                    AppButton {
                        compact: true
                        text: "Highlight"
                        filled: true
                        onClicked: view.highlightSelection()
                    }
                    AppButton {
                        compact: true
                        text: "Note"
                        onClicked: view.noteOnSelection("note")
                    }
                    AppButton {
                        compact: true
                        text: "Question"
                        onClicked: view.noteOnSelection("question")
                    }
                    AppButton {
                        compact: true
                        text: "Copy"
                        onClicked: {
                            view.controller.copyText(toolbar.sel.text)
                            view.clearSelection()
                        }
                    }
                }
            }
        }
    }

    // Pointer input for the PDF column, in viewport coordinates (a sibling above the list so the
    // coordinates do not scroll with the content). The handlers are passive: normal scrolling and
    // dragging still reach the list.
    Item {
        id: inputLayer
        visible: view.hasDocument && !view.textLayout
        anchors.fill: pages
        z: 5

        // Ctrl + wheel zooms.
        WheelHandler {
            enabled: !(view.noteBoxOpen && noteBox.hovered)
            acceptedModifiers: Qt.ControlModifier
            onWheel: (event) => view.zoomBy(event.angleDelta.y > 0 ? 1.1 : 1 / 1.1,
                                            point.position.x, point.position.y)
        }

        SmoothWheel {
            enabled: !(view.noteBoxOpen && noteBox.hovered)
            acceptedModifiers: Qt.NoModifier
            list: pages
            speed: view.controller.pdfScrollSpeed
        }

        // Middle button held = autoscrolling. WithinBounds keeps `pressed` true while the pointer
        // moves (the default policy would call it a drag and cancel the press).
        TapHandler {
            acceptedButtons: Qt.MiddleButton
            gesturePolicy: TapHandler.WithinBounds
            onPressedChanged: {
                if (pressed) view.startAutoScroll(point.position)
                else view.stopAutoScroll()
            }
            onPointChanged: if (pressed) view.autoPointer = point.position
        }
        HoverHandler {
            acceptedButtons: Qt.MiddleButton
            cursorShape: view.autoScrolling ? Qt.SizeAllCursor : Qt.ArrowCursor
        }

        // Marker where the autoscroll started.
        Surface {
            visible: view.autoScrolling
            x: view.autoOrigin.x - width / 2
            y: view.autoOrigin.y - height / 2
            width: 26
            height: 26
            radius: 13
            elevation: 2
            Rectangle {
                anchors.centerIn: parent
                width: 6
                height: 6
                radius: 3
                color: Theme.text
            }
        }
    }

    // ----------------------------------------------- centre column of a resource without pages
    Loader {
        active: !view.hasDocument
        width: view.centerWidth
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        sourceComponent: PagelessDocument { view: page }
    }

    Text {
        visible: doc.status === PdfDocument.Error
        anchors.centerIn: pages
        width: pages.width - 40
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
        text: "This PDF couldn't be opened."
        font.family: Theme.serifFont
        font.pixelSize: 20
        color: Theme.danger
    }

    // ----------------------------------------------------------------- right column
    ColumnLayout {
        visible: !view.reading
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        anchors.margins: 12
        width: view.sideWidth
        spacing: 14

        // Notes of the page being viewed (add them with the N key).
        SectionList {
            title: "Notes"
            markedNote: view.markedNote
            badge: "p. " + view.currentPage
            loading: view.session ? view.session.loading : false
            model: view.session ? view.session.notes : null
            delegate: entryDelegate
            emptyText: "Press N to write a note on this page"
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredHeight: 1
        }

        // Questions of the page (Q key), each followed by its answers.
        SectionList {
            title: "Q&A"
            markedNote: view.markedNote
            loading: view.session ? view.session.loading : false
            model: view.session ? view.session.questions : null
            delegate: entryDelegate
            emptyText: "Press Q to ask a question about this page"
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredHeight: 1
        }

        // The speaker notes and comments of the slide (presentations only).
        Loader {
            active: view.isPresentation
            visible: active
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredHeight: 1
            sourceComponent: SlideNotes { slide: view.slideInfo; page: view.currentPage }
        }
    }

    // ---------------------------------------------- reading mode: the text alone, reflowed
    // Every page's text as paragraphs in one calm column (Ctrl + wheel or A- / A+ for the size).
    // Notes still belong to the page that is showing; highlights are only drawn on the pages.
    ListView {
        id: reader
        visible: view.textLayout
        z: 2
        anchors.fill: parent
        clip: true
        model: view.textLayout ? doc.pageCount : 0
        boundsBehavior: Flickable.StopAtBounds
        onContentYChanged: if (view.textLayout) view.updateCurrentPage()
        onHeightChanged: if (view.textLayout) view.updateCurrentPage()
        ScrollBar.vertical: AppScrollBar { z: 6 }

        WheelHandler {
            acceptedModifiers: Qt.ControlModifier
            onWheel: (event) => view.setReadingSize(view.readingSize + (event.angleDelta.y > 0 ? 2 : -2))
        }

        footer: Item {
            width: reader.width
            height: 180
            EndOfDocument {
                anchors.horizontalCenter: parent.horizontalCenter
                y: 24
                controller: view.controller
                resourceId: view.resourceId
                status: view.status
                faint: view.tone.faint
            }
        }

        delegate: Item {
            id: sheet
            required property int index
            readonly property var paragraphs: view.paragraphsOf(wholePage.text)

            width: reader.width
            height: column.height + 72

            // (doc.getAllText(index) would do, but QML can't read what it returns)
            PdfSelection {
                id: wholePage
                document: doc
                page: sheet.index
                Component.onCompleted: selectAll()
            }

            Column {
                id: column
                y: 36
                x: (parent.width - width) / 2
                width: Math.min(reader.width - 48, view.readingSize * 32)
                spacing: view.readingSize * 0.8

                CapsLabel {
                    content: "Page " + (sheet.index + 1)
                    color: view.tone.faint
                }
                Repeater {
                    model: sheet.paragraphs
                    TextEdit {
                        required property string modelData
                        width: column.width
                        readOnly: true
                        selectByMouse: true
                        wrapMode: TextEdit.Wrap
                        textFormat: TextEdit.RichText
                        font.family: Theme.serifFont
                        font.pixelSize: view.readingSize
                        color: view.tone.text
                        selectionColor: Theme.selection
                        selectedTextColor: "white"
                        text: "<div style='line-height:150%'>"
                              + modelData.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
                              + "</div>"
                    }
                }
                Text {
                    visible: sheet.paragraphs.length === 0
                    text: "No text on this page"
                    font.italic: true
                    font.pixelSize: 14
                    color: view.tone.faint
                }
            }
        }
    }

    // ----------------------------------------------------- reading mode: the haze and the progress
    // Everything below the pointer is hazed, so it is clear which line is being read. Passive: the
    // pointer goes through to the page.
    HoverHandler {
        enabled: view.reading
        onPointChanged: haze.pointerY = point.position.y
    }
    Loader {
        id: haze
        property real pointerY: view.height * 0.35
        active: view.reading
        visible: view.readingHaze && view.hasDocument && view.activeSelection === null
                 && !view.searchOpen             // (it would lie over what was found)
        z: 7
        anchors.fill: parent
        sourceComponent: ReadingHaze {
            over: view.scroller
            desk: view.tone.desk
            pointerY: haze.pointerY
            lineHeight: view.textLayout ? view.readingSize * 1.5 : 28 * view.zoom
        }
    }
    Rectangle {                                  // how far through the document (reading mode)
        visible: view.reading
        z: 9
        anchors.bottom: parent.bottom
        width: view.width * view.readingProgress
        height: 3
        color: Theme.accent
    }

    // ------------------------------------------------------------ search bar (Ctrl+F)
    PdfSearchBar {
        id: searchBar
        visible: view.searchOpen
        z: 11
        width: Math.min(560, view.centerWidth - 40)
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        anchors.topMargin: 12
        listRoom: view.height * 0.45                 // (the match itself has to fit under it)
        finder: view.finder
        onAsked: view.runSearch()
        onStepped: (by) => view.stepMatch(by)
        onClosed: view.closeSearch()
    }

    // Where in the document the matches are, along the scroll bar.
    Item {
        visible: view.searchOpen && !view.textLayout && doc.pageCount > 1
        z: 7
        x: pages.x + pages.width - 11
        y: pages.y
        width: 9
        height: pages.height
        Repeater {
            id: matchTicks
            model: view.searchOpen && view.finder ? view.finder.ticks : []
            Rectangle {
                required property real modelData
                y: modelData * (parent.height - 3)
                width: 9
                height: 2
                radius: 1
                color: Qt.alpha(Theme.warning, matchTicks.count > 120 ? 0.3 : 0.75)   // (nearly everywhere)
            }
        }
    }

    // ------------------------------------------- floating box (N: note, Q: question, answers)
    NoteBox {
        id: noteBox
        visible: view.noteBoxOpen
        z: 10
        width: view.centerWidth - 24
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 16
        controller: view.controller
        kind: view.boxKind
        editing: view.editingNoteId >= 0
        quote: view.editingNoteId < 0 && view.boxHighlightId >= 0 ? view.boxQuote : ""
        quoteColor: view.boxQuoteColor
        hint: view.askForPage ? "Tab: from the page to the text  |  Ctrl+Enter: save  |  Esc: cancel"
                              : "Ctrl+Enter: save  |  Esc: cancel"
        onCancelled: view.closeNoteBox()
        onSubmitted: view.saveNote()

        // Local (this page) or global (no page): click to choose.
        SegmentedSwitch {
            visible: view.editingNoteId < 0 && view.boxHighlightId < 0
            leftText: "Local"
            rightText: "Global"
            rightActive: view.boxGlobal
            onToggledTo: (right) => {
                view.boxGlobal = right
                // a click takes the focus away: give it back so typing and Tab keep working
                Qt.callLater(function () { noteBox.input.forceActiveFocus() })
            }
        }
        // A resource without pages: the page of a new local note is typed in here.
        CapsLabel {
            visible: view.askForPage
            text: "Page"
        }
        AppTextField {
            id: boxPageField
            visible: view.askForPage
            implicitWidth: 60
            implicitHeight: 26
            font.pixelSize: 12
            horizontalAlignment: TextInput.AlignHCenter
            leftPadding: 4
            rightPadding: 4
            placeholderText: "page"
            validator: IntValidator { bottom: 1; top: view.maxPage }
            inputMethodHints: Qt.ImhDigitsOnly
            onAccepted: noteBox.input.forceActiveFocus()
            Keys.onTabPressed: noteBox.input.forceActiveFocus()
            onActiveFocusChanged: if (activeFocus) selectAll()
        }
        CapsLabel {
            visible: !view.askForPage
            Layout.fillWidth: true
            elide: Text.ElideRight
            content: view.editingNoteId >= 0 || view.boxGlobal ? ""
                : "Page " + (view.boxHighlightId >= 0 ? view.boxPage : view.currentPage)
        }
        Item { visible: view.askForPage; Layout.fillWidth: true }
    }
}
