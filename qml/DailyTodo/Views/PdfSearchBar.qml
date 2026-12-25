import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl  // IconImage
import DailyTodo.Style
import DailyTodo.Controls

// The search bar over a PDF, with a list of the matches that folds out under it. The cursor stays in
// the field: Enter / Down go to the next match, Shift+Enter / Up to the previous one, Alt+F only
// matches full words (as in the search over everything), Alt+L shows the list, Esc closes.
Item {
    id: bar

    property var finder: null                    // a DocumentSearch (dailytodo/ui/document_search.py)
    property real listRoom: 400
    readonly property alias text: field.text
    property bool wholeWord: false
    property bool listOpen: false
    readonly property real barHeight: 46
    readonly property int count: finder ? finder.count : 0
    readonly property bool typed: field.text.trim() !== ""
    readonly property bool searching: finder !== null && finder.searching

    signal asked()                               // search for `text` now
    signal stepped(int by)                       // to the next (1) or previous (-1) match
    signal closed()

    function focusField() {
        field.forceActiveFocus()
        field.selectAll()
    }

    height: barHeight
    // how far down it covers the page, with the list
    readonly property real covers: barHeight + (matchList.visible ? matchList.height + 8 : 0)

    Item {
        width: parent.width
        height: bar.barHeight
        InputBlocker {}
        Surface { anchors.fill: parent; elevation: 2; radius: height / 2 }

        IconImage {
            x: 16
            anchors.verticalCenter: parent.verticalCenter
            source: Theme.iconSearch
            sourceSize: Qt.size(16, 16)
            color: Theme.textMuted
        }
        AppTextField {
            id: field
            objectName: "pdfSearchField"
            x: 40
            width: tools.x - x - 6
            height: 30
            anchors.verticalCenter: parent.verticalCenter
            maximumLength: 200
            placeholderText: "Find in this document"
            onTextChanged: bar.asked()
            Keys.onPressed: (event) => {
                const alt = event.modifiers & Qt.AltModifier
                switch (event.key) {
                case Qt.Key_Return:
                case Qt.Key_Enter: if (bar.finder) bar.stepped((event.modifiers & Qt.ShiftModifier) ? -1 : 1); break
                case Qt.Key_Down: if (bar.finder) bar.stepped(1); break
                case Qt.Key_Up: if (bar.finder) bar.stepped(-1); break
                case Qt.Key_Escape: bar.closed(); break
                case Qt.Key_F: if (!alt) return; bar.wholeWord = !bar.wholeWord; break
                case Qt.Key_L: if (!alt) return; bar.listOpen = !bar.listOpen; break
                default: return
                }
                event.accepted = true
            }
        }
        Row {
            id: tools
            anchors.right: parent.right
            anchors.rightMargin: 8
            anchors.verticalCenter: parent.verticalCenter
            spacing: 2

            // "3 / 17": a click shows them all
            SearchChip {
                visible: bar.typed && (bar.count > 0 || !bar.searching)
                enabled: bar.count > 0
                on: bar.listOpen && bar.count > 0
                text: bar.count === 0 ? "No results"
                    : (bar.finder.current + 1) + " / " + bar.count + (bar.searching ? "…" : "")
                tip: bar.listOpen ? "Hide the list  (Alt+L)" : "List all matches  (Alt+L)"
                onClicked: bar.listOpen = !bar.listOpen
            }
            SearchChip {
                text: "Full words"
                tip: "Only match full words  (Alt+F)"
                on: bar.wholeWord
                onClicked: bar.wholeWord = !bar.wholeWord
            }
            IconButton {
                compact: true
                focusPolicy: Qt.NoFocus
                iconSource: Theme.iconChevronUp
                enabled: bar.count > 0
                onClicked: bar.stepped(-1)
            }
            IconButton {
                compact: true
                focusPolicy: Qt.NoFocus
                iconSource: Theme.iconChevronDown
                enabled: bar.count > 0
                onClicked: bar.stepped(1)
            }
            IconButton {
                compact: true
                focusPolicy: Qt.NoFocus
                iconSource: Theme.iconClose
                fallbackText: "×"
                onClicked: bar.closed()
            }
        }
    }
    onWholeWordChanged: asked()

    // ---- every match, with the words around it ----
    Item {
        id: matchList
        visible: bar.listOpen && bar.count > 0
        y: bar.barHeight + 8
        width: parent.width
        height: Math.min(bar.listRoom, 340, list.count * list.rowHeight + 16)
        InputBlocker { onWheel: {} }
        Surface { anchors.fill: parent; elevation: 2; radius: 16 }
        ListView {
            id: list
            objectName: "pdfSearchList"
            readonly property real rowHeight: 34
            anchors.fill: parent
            anchors.margins: 8
            clip: true
            reuseItems: true
            boundsBehavior: Flickable.StopAtBounds
            model: bar.listOpen && bar.finder ? bar.finder.matches : null
            readonly property int shown: bar.finder ? bar.finder.current : -1
            onShownChanged: Qt.callLater(follow)
            onModelChanged: Qt.callLater(follow)
            onCountChanged: Qt.callLater(follow)
            onVisibleChanged: Qt.callLater(follow)
            function follow() {
                if (!visible || shown < 0 || shown >= count) return
                forceLayout()
                positionViewAtIndex(shown, ListView.Center)
            }
            ScrollBar.vertical: AppScrollBar {}

            delegate: Item {
                id: row
                required property int index
                required property int page
                required property string line
                readonly property bool isCurrent: index === list.shown
                width: ListView.view.width - 10
                height: list.rowHeight
                Rectangle {
                    anchors.fill: parent
                    anchors.bottomMargin: 2
                    radius: 10
                    color: row.isCurrent ? Qt.alpha(Theme.text, 0.10) : hover.hovered ? Qt.alpha(Theme.text, 0.045) : "transparent"
                    border.color: row.isCurrent ? Theme.hairlineStrong : "transparent"
                }
                HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
                ClickHandler { onTapped: bar.finder.choose(row.index) }
                CapsLabel {
                    id: pageLabel
                    x: 10
                    width: 46
                    anchors.verticalCenter: parent.verticalCenter
                    text: "p. " + row.page
                    color: row.isCurrent ? Theme.textMuted : Theme.textFaint
                }
                Text {
                    anchors.left: pageLabel.right
                    anchors.right: parent.right
                    anchors.rightMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.verticalCenterOffset: -1
                    text: row.line
                    textFormat: Text.StyledText
                    maximumLineCount: 1
                    elide: Text.ElideRight
                    font.pixelSize: 13
                    color: Theme.text
                }
            }
        }
    }
}
