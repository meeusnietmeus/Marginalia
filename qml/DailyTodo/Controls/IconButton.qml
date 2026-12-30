import QtQuick
import QtQuick.Controls.impl  // IconImage: draws an icon tinted with a colour
import DailyTodo.Style

// Round icon-only button: an SVG tinted with textColor. `tip` is its tooltip.
AppButton {
    id: control

    property url iconSource
    property int iconSize: Theme.iconSize
    property string tip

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

    // made the first time the pointer is over it
    onHoveredChanged: if (hovered && tip !== "") tooltip.get()
    Lazy {
        id: tooltip
        sourceComponent: AppToolTip {
            text: control.tip
            shown: control.hovered && control.tip !== ""
        }
    }
}
