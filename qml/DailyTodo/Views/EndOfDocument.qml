import QtQuick
import DailyTodo.Style
import DailyTodo.Controls

// After the last page: you've reached the end, so offer to mark the document as finished.
Column {
    id: end

    required property var controller
    required property int resourceId
    required property string status
    property color faint: Theme.textFaint

    spacing: 10

    CapsLabel {
        anchors.horizontalCenter: parent.horizontalCenter
        text: "End of document"
        color: end.faint
    }
    AppButton {
        visible: end.status !== "finished"
        anchors.horizontalCenter: parent.horizontalCenter
        text: "Mark as finished"
        filled: true
        onClicked: end.controller.setResourceStatus(end.resourceId, "finished")
    }
    Row {
        visible: end.status === "finished"
        anchors.horizontalCenter: parent.horizontalCenter
        spacing: 8
        StatusDot {
            anchors.verticalCenter: parent.verticalCenter
            status: "finished"
            size: 14
        }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: "Marked as finished"
            font.pixelSize: 13
            color: end.faint
        }
        AppButton {
            anchors.verticalCenter: parent.verticalCenter
            compact: true
            text: "Undo"
            textColor: end.faint
            onClicked: end.controller.setResourceStatus(end.resourceId, "in_progress")
        }
    }
}
