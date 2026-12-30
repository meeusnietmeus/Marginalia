import QtQuick
import QtQuick.Controls
import DailyTodo.Style
import DailyTodo.Controls

// One of the plain icons under a document (its flowcharts, bookmarks, abbreviations, export). A click
// opens what it has, `panel` (an AppPopup or AppMenu), above it; `count` says how much is in there.
IconButton {
    id: tool

    property string label
    property int count: 0
    property color countTint: Theme.accent
    property Component panel
    readonly property bool open: content.open

    function show() {
        const p = content.get()
        if (p.show) p.show()                            // (a panel with something to get ready)
        else p.open()
    }

    height: 34
    compact: true
    textColor: hovered || open ? Theme.text : Theme.textMuted
    tip: open ? "" : label
    onClicked: open ? content.item.close() : show()

    PillLabel {
        visible: tool.count > 0
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.rightMargin: -6
        anchors.topMargin: -2
        height: 16
        width: Math.max(16, implicitWidth - 6)
        text: tool.count
        tint: tool.countTint
        textColor: Theme.text
    }
    Lazy {
        id: content
        sourceComponent: tool.panel
        onLoaded: {                                     // above the button, which closes it again
            item.parent = tool
            item.closePolicy = Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
            item.x = 0
            item.y = Qt.binding(() => -item.height - 8)
        }
    }
}
