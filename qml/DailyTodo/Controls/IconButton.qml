import QtQuick
import QtQuick.Controls.impl  // IconImage: draws an icon tinted with a colour
import DailyTodo.Style

// Round icon-only button: an SVG tinted with textColor.
AppButton {
    id: control

    property url iconSource
    property int iconSize: Theme.iconSize

    implicitWidth: compact ? 28 : Theme.controlHeight
    leftPadding: 0
    rightPadding: 0

    contentItem: Item {
        IconImage {
            anchors.centerIn: parent
            source: control.iconSource
            width: control.iconSize
            height: control.iconSize
            sourceSize: Qt.size(control.iconSize, control.iconSize)
            color: control.textColor
        }
    }
}
