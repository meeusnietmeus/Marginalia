import QtQuick
import DailyTodo.Style
import DailyTodo.Controls

// An icon button in a floating toolbar (Dock, FlowSelectionBar): it never takes the keyboard away
// from the canvas.
IconButton {
    property real size: 32

    implicitWidth: size
    implicitHeight: size
    focusPolicy: Qt.NoFocus
    textColor: hovered || active ? Theme.text : Theme.textMuted
}
