import QtQuick
import DailyTodo.Style

// Lights up something that was jumped to, for a moment. Keep it in the list's contentItem, so it
// scrolls along, and call show() with where the thing is in there.
Rectangle {
    id: mark

    function show(x, y, width, height) {
        mark.x = x
        mark.y = y
        mark.width = width
        mark.height = height
        fade.restart()
    }

    opacity: 0
    visible: opacity > 0
    z: 5
    radius: 10
    color: Qt.alpha(Theme.ringDone, 0.14)
    border.color: Qt.alpha(Theme.ringDone, 0.7)

    SequentialAnimation {
        id: fade
        NumberAnimation { target: mark; property: "opacity"; to: 1; duration: 160 }
        PauseAnimation { duration: 1900 }
        NumberAnimation { target: mark; property: "opacity"; to: 0; duration: 500 }
    }
}
