import QtQuick
import DailyTodo.Style
import DailyTodo.Controls

// A filter or switch of the search overlay: a word that lights up when it is on, with how many
// matches it has. It never takes the keyboard from the search bar.
Item {
    id: chip

    property string text
    property string tip: ""
    property bool on: false
    property bool outlined: false
    property int count: -1                       // -1: not shown
    signal clicked()

    implicitWidth: label.implicitWidth + (number.visible ? number.implicitWidth + 6 : 0) + 22
    implicitHeight: 28
    opacity: count === 0 && !on ? 0.5 : 1

    Rectangle {
        anchors.fill: parent
        radius: height / 2
        color: chip.on ? Qt.alpha(Theme.ringDone, 0.20) : hover.hovered ? Qt.alpha(Theme.text, 0.08) : "transparent"
        border.color: chip.on ? Qt.alpha(Theme.ringDone, 0.55) : chip.outlined ? Theme.hairlineStrong : "transparent"
    }
    Text {
        id: label
        x: 11
        anchors.verticalCenter: parent.verticalCenter
        text: chip.text
        font.pixelSize: 12
        color: chip.on ? Theme.text : Theme.textMuted
    }
    Text {
        id: number
        visible: chip.count >= 0
        anchors.left: label.right
        anchors.leftMargin: 6
        anchors.baseline: label.baseline
        text: chip.count > 9999 ? "9999+" : chip.count
        font.pixelSize: 11
        color: chip.on ? Theme.textMuted : Theme.textFaint
    }
    HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
    ClickHandler { onTapped: chip.clicked() }
    AppToolTip { text: chip.tip; shown: hover.hovered && chip.tip !== "" }
}
