import QtQuick
import QtQuick.Layouts
import DailyTodo.Style

// The bottom row of a dialog: Cancel, and the button that does it. Other buttons declared inside
// come before those two.
RowLayout {
    id: buttons

    property string acceptText: "OK"
    property bool acceptEnabled: true
    property bool acceptShown: true
    property bool danger: false                  // it throws something away: red instead of green
    default property alias more: before.data

    signal accepted()
    signal cancelled()

    Layout.fillWidth: true
    spacing: 8
    RowLayout { id: before; spacing: 8 }
    Item { Layout.fillWidth: true }
    AppButton {
        text: "Cancel"
        onClicked: buttons.cancelled()
    }
    AppButton {
        visible: buttons.acceptShown
        text: buttons.acceptText
        filled: !buttons.danger
        textColor: buttons.danger ? Theme.danger : Theme.accentText
        enabled: buttons.acceptEnabled
        onClicked: buttons.accepted()
    }
}
