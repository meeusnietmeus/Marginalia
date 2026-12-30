import QtQuick
import DailyTodo.Style

// "NEXT WEEK |||||||||||||||" divider: a pill with the week's name, then a ruler. Collapses to zero
// height when label is empty.
Item {
    id: separator

    property string label

    height: visible ? 40 : 0
    visible: label !== ""

    PillLabel {
        id: pill
        anchors.verticalCenter: parent.verticalCenter
        text: separator.label
    }
    Ruler {
        anchors.left: pill.right
        anchors.leftMargin: 10
        anchors.right: parent.right
        y: Math.round((parent.height - height) / 2)
        height: 9
    }
}
