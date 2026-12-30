import QtQuick
import QtQuick.Layouts
import DailyTodo.Style

// The top row of a dialog: its title, and a cross to close it.
RowLayout {
    id: header

    property string title
    signal closeClicked()

    Layout.fillWidth: true
    DialogTitle {
        content: header.title
        elide: Text.ElideRight
        Layout.fillWidth: true
    }
    IconButton {
        iconSource: Theme.iconClose
        onClicked: header.closeClicked()
    }
}
