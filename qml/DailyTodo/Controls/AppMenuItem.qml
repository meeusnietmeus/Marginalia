import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl  // IconImage
import DailyTodo.Style

// Menu entry for AppMenu: flat, rounded highlight, pointer cursor. Optionally with an icon, and
// a colour for both icon and text (e.g. red for a destructive entry). What stands before and after
// the text can also be something else: see AppMenuToggle (a switch) and StatusMenuItem.
MenuItem {
    id: control

    property url iconSource
    property color tint: Theme.text
    property color iconTint: tint
    property string hint: ""              // the key that does the same, at the right
    property bool shown: true             // false: not in the menu now (it leaves no gap)
    property int depth: 0                 // how many steps it is indented: an entry below another one
    property Component leading: iconSource.toString() !== "" ? icon : null
    property Component trailing: hint !== "" ? hintText : null

    visible: shown
    height: shown ? implicitHeight : 0
    implicitWidth: Math.max(140, contentItem.implicitWidth + leftPadding + rightPadding)
    implicitHeight: 34
    leftPadding: 14 + depth * 16
    rightPadding: 14
    topPadding: 0
    bottomPadding: 0
    font.pixelSize: 13

    HoverHandler { cursorShape: Qt.PointingHandCursor }

    contentItem: Item {
        implicitWidth: row.implicitWidth + (end.item ? end.item.implicitWidth + 28 : 0)
        implicitHeight: row.implicitHeight

        Row {
            id: row
            anchors.verticalCenter: parent.verticalCenter
            spacing: 10
            Loader {
                visible: control.leading !== null
                anchors.verticalCenter: parent.verticalCenter
                sourceComponent: control.leading
            }
            ContentText {
                anchors.verticalCenter: parent.verticalCenter
                content: control.text
                font: control.font
                color: control.tint
            }
        }
        Loader {
            id: end
            anchors.right: parent.right
            anchors.verticalCenter: parent.verticalCenter
            sourceComponent: control.trailing
        }
    }

    Component {
        id: icon
        IconImage {
            source: control.iconSource
            sourceSize: Qt.size(Theme.iconSize, Theme.iconSize)
            color: control.iconTint
        }
    }
    Component {
        id: hintText
        ContentText {
            content: control.hint
            font.pixelSize: 11
            color: Theme.textFaint
        }
    }

    background: Rectangle {
        radius: 9
        color: control.down ? Qt.alpha(Theme.text, 0.12)
             : control.highlighted ? Qt.alpha(Theme.text, 0.07) : "transparent"
    }
}
