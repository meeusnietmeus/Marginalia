import QtQuick
import QtQuick.Layouts
import DailyTodo.Style

// A hairline between two parts of a dialog, a panel or a toolbar: across a column, or `upright` in a row.
Rectangle {
    property bool upright: false

    Layout.fillWidth: !upright
    Layout.fillHeight: upright
    implicitWidth: 1
    implicitHeight: 1
    color: Theme.hairline
}
