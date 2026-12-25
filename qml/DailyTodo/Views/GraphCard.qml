import QtQuick
import QtQuick.Controls.impl  // IconImage
import DailyTodo.Style
import DailyTodo.Controls

// A top tag on the resource graph: a raised card in a hint of the tag's colour, with its name at the
// top. Its rows are drawn over it (GraphRow). Clicks and hover are the page's (ResourceGraphPage).
Item {
    id: card

    required property var page
    required property int tag
    required property string key
    required property string name
    required property int tint
    required property int count
    required property bool open
    required property var byStatus
    required property string order
    required property real cardX
    required property real cardY
    required property real cardWidth
    required property real cardHeight

    readonly property color ink: page.tint(tint)
    readonly property bool hovered: page.hoverKey === key
    readonly property bool lit: page.litRows[key] === true      // something in it is linked with what is hovered

    x: cardX
    y: cardY
    width: cardWidth
    height: cardHeight
    Behavior on x { enabled: card.page.settled; NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
    Behavior on y { enabled: card.page.settled; NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
    Behavior on width { enabled: card.page.settled; NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
    Behavior on height { enabled: card.page.settled; NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }

    Surface {
        anchors.fill: parent
        radius: 14
        topColor: Qt.tint(Theme.panelRaised, Qt.alpha(card.ink, 0.13))
        edgeColor: Qt.alpha(card.ink, card.hovered ? 0.7 : card.lit ? 0.45 : 0.28)
    }
    Item {
        width: parent.width
        height: card.page.graph.headerHeight
        opacity: card.page.tagStands(card.tag) ? 1 : 0.35
        Behavior on opacity { NumberAnimation { duration: 160 } }

        Rectangle {
            id: dot
            x: 17
            anchors.verticalCenter: parent.verticalCenter
            width: 10
            height: 10
            radius: 5
            color: card.ink
        }
        Text {
            anchors.left: dot.right
            anchors.leftMargin: 11
            anchors.right: sortButton.visible ? sortButton.left : countLabel.left
            anchors.rightMargin: 10
            anchors.verticalCenter: parent.verticalCenter
            text: card.name
            textFormat: Text.PlainText
            elide: Text.ElideRight
            font.family: Theme.serifFont
            font.pixelSize: 19
            color: Theme.text
        }
        GraphSortButton {
            id: sortButton
            anchors.right: parent.right
            anchors.rightMargin: card.page.sortMargin("card")
            anchors.verticalCenter: parent.verticalCenter
            order: card.order
            near: card.hovered
            hot: card.hovered && card.page.hoverSort
        }
        Text {
            id: countLabel
            anchors.right: chevron.left
            anchors.rightMargin: 9
            anchors.verticalCenter: parent.verticalCenter
            text: card.page.countText(card.count, card.byStatus)
            font.pixelSize: 12
            color: Theme.textMuted
        }
        IconImage {
            id: chevron
            anchors.right: parent.right
            anchors.rightMargin: 13
            anchors.verticalCenter: parent.verticalCenter
            width: 15
            height: 15
            sourceSize: Qt.size(30, 30)
            source: Theme.iconChevronDown
            color: card.hovered ? Theme.text : Theme.textFaint
            rotation: card.open ? 0 : -90
            Behavior on rotation { NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }
        }
        Rectangle {                              // between the title and the rows
            visible: card.open
            anchors.bottom: parent.bottom
            anchors.bottomMargin: 3
            x: 14
            width: parent.width - 28
            height: 1
            color: Qt.alpha(card.ink, 0.2)
        }
    }
}
