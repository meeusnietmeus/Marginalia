import QtQuick
import QtQuick.Controls.impl  // IconImage
import DailyTodo.Style
import DailyTodo.Controls

// One status to pick in a resource's menu: its glyph, its name, and a tick on the current one.
AppMenuItem {
    id: control

    property string status: "unopened"
    property bool current: false

    tint: current ? Theme.text : Theme.textMuted
    font.weight: current ? Font.DemiBold : Font.Normal
    leading: StatusDot { status: control.status; size: 14 }
    trailing: IconImage {
        visible: control.current
        source: Theme.iconCheck
        sourceSize: Qt.size(14, 14)
        color: Theme.statusColor(control.status)
    }
}
