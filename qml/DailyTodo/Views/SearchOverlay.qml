import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl  // IconImage
import QtQuick.Shapes
import DailyTodo.Style
import DailyTodo.Controls

// Search, over whatever page is showing: Space opens it, Esc or a click beside it closes it and gives
// the keyboard back to what had it. Everything works from the keyboard while the cursor stays in the
// search bar: Up / Down choose, Enter opens, Tab / Shift+Tab go to the next / previous filter,
// Alt+R / Alt+W only show what is to read / to watch, Alt+F only matches full words.
//
// Space belongs to the search everywhere, except where it already means something: in a text field,
// on a control reached with Tab (it presses it) and in an open dialog or menu (Qt keeps a Shortcut
// quiet under those). A button that merely was clicked last does not count.
//
// The searching is done by controller.search (dailytodo/ui/workspace_search.py), off this thread.
Item {
    id: overlay

    required property var controller
    property bool blocked: false                 // something else has the keyboard (the tab switcher)
    readonly property alias opened: popup.opened
    readonly property var search: controller.search

    property string filter: "all"
    property string media: ""                    // "" | "read" | "watch"
    property bool wholeWord: false
    readonly property var filters: [
        { key: "all", text: "All" }, { key: "notes", text: "Notes" }, { key: "questions", text: "Questions" },
        { key: "highlights", text: "Highlights" },
        { key: "annotated", text: "Annotated", tip: "Highlights with a note or question attached" },
        { key: "documents", text: "In documents", tip: "The text of PDFs, presentations and flowcharts" },
        { key: "library", text: "Library", tip: "Resources, tags and bookmarks" }, { key: "todos", text: "Todos" }]
    readonly property var switches: [
        { key: "read", text: "Read", on: media === "read", tip: "Only in what you can read  (Alt+R)" },
        { key: "watch", text: "Watch", on: media === "watch", tip: "Only in videos  (Alt+W)" },
        { key: "words", text: "Full words", on: wholeWord, tip: "Only match full words  (Alt+F)" }]

    readonly property bool typed: field.text.trim() !== ""
    // the results are for what is in the bar now
    readonly property bool upToDate: search.ready && search.answeredText === field.text
    readonly property int total: upToDate && typed ? (search.counts[filter] || 0) : list.count

    property bool keepSearch: false              // closed by opening a result: the next time goes on from there
    property bool kept: false                    // showing that earlier search, untouched
    property bool openWhenFound: false           // Enter came before the answer
    property string chosen: ""

    function open() {
        if (popup.visible) return
        if (!keepSearch) {
            field.text = ""
            resetFilters()
        }
        kept = keepSearch
        keepSearch = false
        openWhenFound = false
        chosen = ""
        search.opened()
        run()
        popup.open()
        field.forceActiveFocus()
        field.selectAll()
    }
    function close() { popup.close() }
    function resetFilters() {
        filter = "all"
        media = ""
        wholeWord = false
    }
    function run() {
        openWhenFound = false
        search.run(field.text, filter, media, wholeWord, Theme.warning)
    }
    function setFilter(key) {
        if (key === filter) return
        filter = key
        run()
    }
    function stepFilter(delta) {
        const at = filters.findIndex(f => f.key === filter)
        setFilter(filters[(at + delta + filters.length) % filters.length].key)
    }
    function flip(key) {
        if (key === "words") wholeWord = !wholeWord
        else media = media === key ? "" : key
        run()
    }
    function step(delta) {
        if (list.count === 0) return
        list.currentIndex = Math.max(0, Math.min(list.count - 1, list.currentIndex + delta))
    }
    function openCurrent() {
        if (!upToDate) { openWhenFound = true; return }
        if (list.currentItem) choose(list.currentItem.key)
    }
    function choose(key) {
        chosen = key
        keepSearch = true
        popup.close()                            // goes there once it has let go of the keyboard
    }

    Shortcut {
        sequence: "Space"
        autoRepeat: false
        enabled: {
            if (overlay.blocked || popup.visible || !overlay.Window.window) return false
            const item = overlay.Window.window.activeFocusItem
            if (!item) return true
            const typing = item.cursorPosition !== undefined && item.readOnly !== true
            return !typing && item.visualFocus !== true
        }
        onActivated: overlay.open()
    }

    Connections {
        target: overlay.search
        function onAnswered() {
            if (!overlay.upToDate) return
            // another search starts at its best match; more of the same leaves the choice alone
            const asked = [field.text, overlay.filter, overlay.media, overlay.wholeWord].join("\n")
            if (asked !== list.shownFor) {
                list.shownFor = asked
                list.currentIndex = 0
                list.positionViewAtBeginning()
            } else if (list.currentIndex < 0) {
                list.currentIndex = 0
            }
            if (overlay.openWhenFound) {
                overlay.openWhenFound = false
                Qt.callLater(overlay.openCurrent)
            }
        }
    }

    Popup {
        id: popup
        objectName: "searchPopup"
        parent: Overlay.overlay
        width: parent ? parent.width : 0
        height: parent ? parent.height : 0
        padding: 0
        modal: true
        dim: false
        focus: true
        closePolicy: Popup.CloseOnEscape
        enter: Transition { NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 130; easing.type: Easing.OutCubic } }
        exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: 90 } }
        onClosed: {
            list.shownFor = "-"
            const key = overlay.chosen
            overlay.chosen = ""
            if (key !== "") overlay.search.choose(key)
        }

        readonly property real middleY: bar.y + bar.height / 2

        // The page dims, and a circle of dusk opens from the search bar: dark where the results are,
        // the page still showing through towards the corners.
        background: Item {
            clip: true
            Rectangle { anchors.fill: parent; color: Qt.rgba(0.05, 0.035, 0.02, 0.38) }
            Item {
                id: dusk
                readonly property real reach: Math.max(600, Math.hypot(popup.width / 2, popup.height) * 0.78)
                x: popup.width / 2 - reach
                y: popup.middleY + popup.height * 0.16 - reach
                width: 2 * reach
                height: 2 * reach
                scale: popup.visible ? 1 : 0.55
                Behavior on scale { NumberAnimation { duration: 320; easing.type: Easing.OutCubic } }
                Shape {
                    anchors.fill: parent
                    preferredRendererType: Shape.CurveRenderer
                    ShapePath {
                        strokeWidth: -1
                        fillGradient: RadialGradient {
                            centerX: dusk.reach; centerY: dusk.reach
                            focalX: centerX; focalY: centerY
                            centerRadius: dusk.reach
                            GradientStop { position: 0; color: Qt.alpha("#2a1f15", 0.99) }
                            GradientStop { position: 0.66; color: Qt.alpha("#1a120c", 0.97) }
                            GradientStop { position: 0.8; color: Qt.alpha("#160f0a", 0.80) }
                            GradientStop { position: 1; color: Qt.alpha("#160f0a", 0) }
                        }
                        PathAngleArc {
                            centerX: dusk.reach; centerY: dusk.reach
                            radiusX: dusk.reach; radiusY: dusk.reach
                            startAngle: 0; sweepAngle: 360
                        }
                    }
                }
                // hairline rings, like the edge of a dial
                Repeater {
                    model: [0.62, 0.74, 0.86]
                    Rectangle {
                        required property real modelData
                        anchors.centerIn: parent
                        width: parent.width * modelData
                        height: width
                        radius: width / 2
                        color: "transparent"
                        border.color: modelData === 0.74 ? Theme.ambientRingStrong : Theme.ambientRing
                    }
                }
            }
            // a click beside it closes it
            MouseArea {
                anchors.fill: parent
                acceptedButtons: Qt.AllButtons
                hoverEnabled: true
                onPressed: overlay.close()
                onWheel: {}
            }
        }

        contentItem: Item {
            id: content
            readonly property real columnWidth: Math.min(800, width - 40)
            readonly property bool roomy: columnWidth >= 700

            // ---------------------------------------------------------- the bar
            Item {
                id: bar
                x: (content.width - width) / 2
                y: Math.max(16, Math.min(content.height * 0.12, 130))
                width: content.columnWidth
                height: 56
                InputBlocker {}
                Surface { anchors.fill: parent; radius: height / 2; elevation: 2; edgeColor: Theme.focusRing }
                IconImage {
                    x: 22
                    anchors.verticalCenter: parent.verticalCenter
                    source: Theme.iconSearch
                    sourceSize: Qt.size(20, 20)
                    color: Theme.accentHover
                }
                TextField {
                    id: field
                    objectName: "searchField"
                    x: 54
                    width: (content.roomy ? barSwitches.x - 12 : parent.width - 24) - x
                    height: parent.height
                    padding: 0
                    verticalAlignment: TextInput.AlignVCenter
                    font.pixelSize: 19
                    color: Theme.text
                    placeholderText: "Search everything..."
                    placeholderTextColor: Theme.textFaint
                    selectionColor: Theme.accent
                    selectedTextColor: Theme.accentText
                    selectByMouse: true
                    maximumLength: 200
                    background: null
                    onTextChanged: {
                        if (!popup.visible) return
                        // typed over the earlier search: a new one, which its filters are not about
                        if (overlay.kept && text.length <= 1) overlay.resetFilters()
                        overlay.kept = false
                        overlay.run()
                    }
                    Keys.onPressed: (event) => {
                        const alt = event.modifiers & Qt.AltModifier
                        switch (event.key) {
                        case Qt.Key_Down: overlay.step(1); break
                        case Qt.Key_Up: overlay.step(-1); break
                        case Qt.Key_PageDown: overlay.step(6); break
                        case Qt.Key_PageUp: overlay.step(-6); break
                        case Qt.Key_Tab: overlay.stepFilter(1); break
                        case Qt.Key_Backtab: overlay.stepFilter(-1); break
                        case Qt.Key_Return:
                        case Qt.Key_Enter: if (!event.isAutoRepeat) overlay.openCurrent(); break
                        case Qt.Key_Space:               // (also Space still held down from opening it)
                            if (text !== "") return
                            break
                        case Qt.Key_R: if (!alt) return; overlay.flip("read"); break
                        case Qt.Key_W: if (!alt) return; overlay.flip("watch"); break
                        case Qt.Key_F: if (!alt) return; overlay.flip("words"); break
                        default: return
                        }
                        event.accepted = true
                    }
                }
                Row {
                    id: barSwitches
                    visible: content.roomy
                    anchors.right: parent.right
                    anchors.rightMargin: 12
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 2
                    Repeater {
                        model: content.roomy ? overlay.switches : []
                        SearchChip {
                            required property var modelData
                            text: modelData.text
                            tip: modelData.tip
                            on: modelData.on
                            onClicked: overlay.flip(modelData.key)
                        }
                    }
                }
            }

            // ---------------------------------------------------------- the filters
            Flow {
                id: chips
                x: bar.x + 8
                y: bar.y + bar.height + 12
                width: bar.width - 16
                spacing: 3
                Repeater {
                    model: overlay.filters
                    SearchChip {
                        required property var modelData
                        text: modelData.text
                        tip: modelData.tip || ""
                        on: overlay.filter === modelData.key
                        count: overlay.typed && overlay.search.counts[modelData.key] !== undefined
                               ? overlay.search.counts[modelData.key] : -1
                        onClicked: overlay.setFilter(modelData.key)
                    }
                }
                Repeater {
                    model: content.roomy ? [] : overlay.switches
                    SearchChip {
                        required property var modelData
                        text: modelData.text
                        tip: modelData.tip
                        outlined: true
                        on: modelData.on
                        onClicked: overlay.flip(modelData.key)
                    }
                }
            }

            // ---------------------------------------------------------- the results
            CapsLabel {
                id: heading
                x: bar.x + 18
                y: chips.y + chips.height + 14
                width: bar.width - 36
                elide: Text.ElideRight
                color: Theme.textFaint
                text: {
                    if (list.count === 0) return ""
                    if (overlay.typed)
                        return overlay.search.near ? "Includes words that look like what you typed" : ""
                    return overlay.filter === "all" ? "Jump back in" : "Newest first"
                }
            }
            ListView {
                id: list
                objectName: "searchResults"
                property string shownFor: "-"
                x: bar.x
                y: heading.text === "" ? chips.y + chips.height + 12 : heading.y + heading.height + 8
                width: bar.width + 12                 // the scroll bar goes in the extra room
                height: Math.max(0, footer.y - 10 - y)
                clip: true
                model: overlay.search.results
                reuseItems: true
                cacheBuffer: 200
                boundsBehavior: Flickable.StopAtBounds
                highlightMoveDuration: 0
                currentIndex: 0
                ScrollBar.vertical: AppScrollBar {}
                onAtYEndChanged: if (atYEnd && count > 0) overlay.search.loadMore()
                onCurrentIndexChanged: if (currentIndex > count - 8 && count > 0) overlay.search.loadMore()
                delegate: SearchResult {
                    width: list.width - 12
                    current: ListView.isCurrentItem
                    onClicked: overlay.choose(key)
                    onMoreClicked: overlay.setFilter("documents")
                }
            }

            // ---------------------------------------------------------- nothing to show
            Column {
                visible: list.count === 0 && overlay.upToDate
                x: bar.x
                y: chips.y + chips.height + Math.min(90, content.height * 0.1)
                width: bar.width
                spacing: 10
                Text {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.Wrap
                    maximumLineCount: 2
                    elide: Text.ElideRight
                    font.family: Theme.serifFont
                    font.pixelSize: 22
                    color: Theme.textMuted
                    textFormat: Text.PlainText
                    text: overlay.typed ? "Nothing found for “" + field.text.trim() + "”"
                        : overlay.filter === "documents" ? "Search the text of your documents"
                        : overlay.filter === "all" ? "Type to search" : "Nothing here yet"
                }
                Text {
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.Wrap
                    visible: text !== ""
                    font.pixelSize: 13
                    color: Theme.textFaint
                    text: !overlay.typed ? (overlay.filter === "all" ? "Notes, questions, highlights, documents, resources and todos" : "")
                        : overlay.search.documentsLeft > 0 ? "Some documents are still being read, so there may be more in a moment."
                        : ""
                }
                Row {
                    anchors.horizontalCenter: parent.horizontalCenter
                    spacing: 8
                    AppButton {
                        visible: overlay.typed && overlay.filter !== "all" && (overlay.search.counts.all || 0) > 0
                        focusPolicy: Qt.NoFocus
                        compact: true
                        raised: true
                        text: "Show all " + (overlay.search.counts.all || 0)
                        onClicked: overlay.setFilter("all")
                    }
                    AppButton {
                        visible: overlay.typed && (overlay.wholeWord || overlay.media !== "")
                        focusPolicy: Qt.NoFocus
                        compact: true
                        raised: true
                        text: overlay.wholeWord ? "Also match parts of words" : "Search everywhere"
                        onClicked: overlay.flip(overlay.wholeWord ? "words" : overlay.media)
                    }
                }
            }

            // ---------------------------------------------------------- the keys
            Item {
                id: footer
                x: bar.x + 18
                y: content.height - height - 14
                width: bar.width - 36
                height: 18
                CapsLabel {
                    anchors.left: parent.left
                    anchors.right: parent.right
                    anchors.rightMargin: reading.visible ? reading.implicitWidth + 12 : 0
                    anchors.verticalCenter: parent.verticalCenter
                    elide: Text.ElideRight
                    font.capitalization: Font.MixedCase
                    font.letterSpacing: 0.4
                    font.pixelSize: 11
                    color: Theme.textFaint
                    text: "↑ ↓  choose     Enter  open     Tab  next filter     Esc  close"
                }
                CapsLabel {
                    id: reading
                    anchors.right: parent.right
                    anchors.verticalCenter: parent.verticalCenter
                    visible: overlay.search.documentsLeft > 0
                    font.capitalization: Font.MixedCase
                    font.letterSpacing: 0.4
                    font.pixelSize: 11
                    color: Theme.textMuted
                    text: "Reading " + overlay.search.documentsLeft
                          + (overlay.search.documentsLeft === 1 ? " document..." : " documents...")
                }
            }
        }
    }
}
