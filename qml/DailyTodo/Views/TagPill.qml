import QtQuick
import QtQuick.Effects
import DailyTodo.Style
import DailyTodo.Controls

// A tag as a small raised chip, with a right-click menu.
Item {
    id: pill

    property string text
    readonly property bool menuOpen: menu.item !== null && menu.item.visible

    signal addChildRequested()
    signal editRequested()
    signal deleteRequested()

    implicitWidth: label.implicitWidth + 22
    implicitHeight: 26

    RectangularShadow {
        anchors.fill: face
        radius: face.radius
        offset.y: 1
        blur: hover.hovered ? 6 : 3
        color: Theme.shadow
    }
    Rectangle {
        id: face
        anchors.fill: parent
        radius: height / 2
        gradient: Gradient {
            GradientStop { position: 0; color: Qt.lighter(Theme.panelRaised, hover.hovered ? 1.14 : 1.06) }
            GradientStop { position: 1; color: Theme.panel }
        }
        border.color: Theme.hairlineStrong
        Rectangle {                              // light along the top edge
            x: parent.radius * 0.7
            y: 1
            width: parent.width - 2 * x
            height: 1
            color: Theme.surfaceHighlight
        }
    }

    ContentText {
        id: label
        anchors.centerIn: parent
        content: pill.text
        font.pixelSize: 12
        color: Theme.textMuted
    }

    HoverHandler { id: hover }
    ClickHandler {
        acceptedButtons: Qt.RightButton
        onTapped: (eventPoint) => menu.get().popup(pill, eventPoint.position)
    }
    Lazy {
        id: menu
        sourceComponent: CrudMenu {
            onEditTriggered: pill.editRequested()
            onDeleteTriggered: pill.deleteRequested()
            AppMenuItem {
                text: "Add sub-tag"
                iconSource: Theme.iconAdd
                onTriggered: pill.addChildRequested()
            }
        }
    }
}
