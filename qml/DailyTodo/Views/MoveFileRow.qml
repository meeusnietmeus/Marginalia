import QtQuick
import QtQuick.Layouts
import DailyTodo.Style
import DailyTodo.Controls

// "Move this to the workspace folder": a checkbox with what it is about, and the folder below it.
// Clicking anywhere on it switches it. It doesn't keep the choice: act on switched(on).
RowLayout {
    id: row

    required property string text
    required property string folder
    required property bool on

    signal switched(bool on)

    spacing: 8

    AppCheckBox {
        checked: row.on
        onToggled: row.switched(checked)
    }
    ColumnLayout {
        spacing: 1
        Layout.fillWidth: true
        ContentText {
            content: row.text
            font.pixelSize: 13
            color: Theme.text
        }
        ContentText {
            content: row.folder
            elide: Text.ElideMiddle
            font.pixelSize: 11
            color: Theme.textFaint
            Layout.fillWidth: true
        }
    }
    ClickHandler { onTapped: row.switched(!row.on) }
}
