import QtQuick
import DailyTodo.Style

// A menu entry that switches something on or off (a todo's priority, whether it is in progress):
// its icon in the setting's own colour while it is on, its name, and a small switch at the end
// that shows the state at a glance. Triggering it means "flip it": act on `switched(!active)`.
AppMenuItem {
    id: control

    property color onColor: Theme.accentHover   // the colour of the setting when it is on
    property bool active: false

    signal switched(bool active)
    onTriggered: switched(!active)

    iconTint: active ? onColor : Theme.textMuted
    trailing: Rectangle {                       // a small inset track, its knob to the right (and lit) when on
        implicitWidth: 28
        implicitHeight: 16
        radius: 8
        color: control.active ? Qt.alpha(control.onColor, 0.3) : Theme.well
        border.color: control.active ? Qt.alpha(control.onColor, 0.6) : Theme.hairlineStrong
        Behavior on color { ColorAnimation { duration: 140 } }

        Rectangle {
            x: control.active ? parent.width - width - 2 : 2
            anchors.verticalCenter: parent.verticalCenter
            width: 12
            height: 12
            radius: 6
            gradient: Gradient {
                GradientStop { position: 0; color: control.active ? Qt.lighter(control.onColor, 1.15) : Theme.textMuted }
                GradientStop { position: 1; color: control.active ? Qt.darker(control.onColor, 1.15) : Qt.darker(Theme.textMuted, 1.3) }
            }
            Behavior on x { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
        }
    }
}
