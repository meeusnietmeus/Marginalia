import QtQuick
import QtQuick.Controls
import DailyTodo.Style
import DailyTodo.Controls

// A node's description, under the node: read it while the pointer rests on the node (`reading`), or
// write it (open(id); Esc or a click elsewhere closes it), together with the page of the document
// the node is about. `chart` is the FlowchartPage.
Item {
    id: card

    required property var chart
    property string editingId: ""                // the node being written about
    property string readingId: ""                // the node the pointer rests on
    readonly property bool editing: editingId !== ""
    // a copy: a row object of the model is not kept up to date in a binding
    readonly property var n: {
        chart.revision
        const m = chart.nodeOf(editing ? editingId : readingId)
        return m && !chart.hidden[m.nid] && (editing || (!m.note && m.body !== ""))
               ? { nx: m.nx, ny: m.ny, nw: m.nw, nh: m.nh, body: m.body, tint: m.tint } : null
    }
    property bool syncing: false
    property bool fresh: true                    // nothing typed yet since it was opened (one undo step)

    function open(id) {
        const m = chart.nodeOf(id)
        if (!m) return
        syncing = true
        field.text = m.body
        pageField.text = m.docPage > 0 ? String(m.docPage) : ""
        syncing = false
        fresh = true
        editingId = id
        field.grabFocus()
        field.cursorPosition = field.length
    }
    function close() { editingId = "" }
    function change(role, value) {
        if (syncing || !editing) return
        if (fresh) { chart.checkpoint(); fresh = false }
        chart.setNode(editingId, role, value)
    }

    readonly property real nodeLeft: n ? n.nx * chart.zoom + chart.panX : 0
    readonly property real nodeTop: n ? n.ny * chart.zoom + chart.panY : 0
    readonly property real nodeBottom: n ? (n.ny + n.nh) * chart.zoom + chart.panY : 0
    width: Math.min(380, Math.max(editing ? 320 : 240, n ? n.nw * chart.zoom : 0))
    height: (editing ? writer.implicitHeight : reader.implicitHeight) + 28
    x: Math.max(12, Math.min(parent.width - width - 12, nodeLeft))
    y: nodeBottom + 14 + height < parent.height - 12 ? nodeBottom + 14 : Math.max(12, nodeTop - height - 14)
    opacity: n ? 1 : 0
    visible: n !== null
    Behavior on opacity { NumberAnimation { duration: 120 } }

    InputBlocker { enabled: card.editing; visible: card.editing }
    Surface { anchors.fill: parent; elevation: 2; radius: 14; edgeColor: card.editing ? Theme.hairlineStrong : Theme.hairline }

    Text {
        id: reader
        visible: !card.editing
        x: 16
        y: 14
        width: parent.width - 32
        text: card.n && !card.editing ? card.n.body : ""
        textFormat: Text.MarkdownText
        wrapMode: Text.Wrap
        font.pixelSize: 13
        lineHeight: 1.15
        color: Qt.alpha(Theme.text, 0.88)
    }

    Column {
        id: writer
        visible: card.editing
        x: 14
        y: 14
        width: parent.width - 28
        spacing: 10

        Flickable {
            id: flick
            width: parent.width
            height: Math.min(260, field.implicitHeight)
            contentHeight: field.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: AppScrollBar {}
            NoteTextArea {
                id: field
                width: flick.width
                height: Math.max(flick.height, implicitHeight)
                lines: 4
                autoGrow: true
                placeholderText: "Describe it (Markdown works). It shows when you hover over the node."
                onTextChanged: card.change("body", text)
                onCursorRectangleChanged: {
                    const top = cursorRectangle.y, bottom = top + cursorRectangle.height + 8
                    if (top < flick.contentY) flick.contentY = Math.max(0, top - 8)
                    else if (bottom > flick.contentY + flick.height) flick.contentY = bottom - flick.height
                }
                onCancelled: card.chart.closeDetails()
                onSubmitted: card.chart.closeDetails()
                onTabPressed: if (pageRow.visible) pageField.forceActiveFocus()
            }
        }
        Row {
            id: pageRow
            visible: card.chart.attachedTo >= 0 || pageField.text !== ""
            spacing: 8
            CapsLabel { anchors.verticalCenter: parent.verticalCenter; text: "Page" }
            AppTextField {
                id: pageField
                implicitWidth: 60
                implicitHeight: 28
                font.pixelSize: 12
                horizontalAlignment: TextInput.AlignHCenter
                leftPadding: 4
                rightPadding: 4
                placeholderText: "-"
                validator: IntValidator { bottom: 0; top: 99999 }
                inputMethodHints: Qt.ImhDigitsOnly
                onTextEdited: card.change("docPage", parseInt(text) || 0)
                Keys.onReturnPressed: card.chart.closeDetails()
                Keys.onEnterPressed: card.chart.closeDetails()
                Keys.onEscapePressed: card.chart.closeDetails()
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                width: Math.min(implicitWidth, writer.width - pageField.width - 70)
                text: card.chart.attachedTo >= 0 ? "of " + card.chart.attachedName : ""
                elide: Text.ElideRight
                font.pixelSize: 12
                color: Theme.textFaint
            }
        }
    }
}
