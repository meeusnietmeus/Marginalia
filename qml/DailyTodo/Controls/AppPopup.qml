import QtQuick
import QtQuick.Controls
import DailyTodo.Style

// The frame of everything small that floats by a button (a list, a filter, a colour picker): on a
// raised Surface, growing in like the menus. Esc or a press elsewhere closes it; a press on the
// button it belongs to doesn't, so that button can toggle it. (For a modal one: AppDialog.)
Popup {
    id: popup

    property real radius: 14
    property color edgeColor: Theme.hairline

    padding: 6
    closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
    background: Surface {
        elevation: 2
        radius: Math.min(popup.radius, height / 2)
        edgeColor: popup.edgeColor
    }
    enter: Transition {
        NumberAnimation { property: "opacity"; from: 0; to: 1; duration: 110 }
        NumberAnimation { property: "scale"; from: 0.96; to: 1; duration: 140; easing.type: Easing.OutCubic }
    }
    exit: Transition { NumberAnimation { property: "opacity"; to: 0; duration: 80 } }
}
