import QtQuick
import DailyTodo.Style

// Small icon button for per-row actions (delete, move to today, ...). Muted at rest;
// on hover the icon takes `tint` and a soft wash of the same colour appears behind it.
IconButton {
    id: control

    property color tint: Theme.text

    implicitWidth: 24
    implicitHeight: 24
    iconSize: 15
    textColor: control.hovered ? control.tint : Theme.textMuted

    background: Rectangle {
        radius: Theme.controlRadius
        color: Qt.alpha(control.tint, control.down ? 0.26 : control.hovered ? 0.15 : 0)
    }
}
