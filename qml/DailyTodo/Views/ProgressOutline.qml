import QtQuick
import QtQuick.Window
import DailyTodo.Style

// An outline around a squircle (a rounded square) that fills clockwise from the top centre: a faint
// track, and a coloured stroke for `value` (0..1). It sweeps in from zero the first time it is
// shown and glides when the value changes. `hideWhenFull`: once full, the coloured stroke fades
// away (a finished day needs no green ring). Drawn by a shader, so the sweep costs next to nothing.
Item {
    id: outline

    property real value: 0
    property real thickness: 2.5
    property real cornerRadius: width * 0.34
    property color color: Theme.ringDone
    property color trackColor: Theme.ringTrack
    property bool hideWhenFull: true

    implicitWidth: 18
    implicitHeight: 18

    property real shown: 0                     // the drawn value: follows `value`, animated
    Component.onCompleted: shown = Qt.binding(() => Math.max(0, Math.min(1, outline.value)))
    Behavior on shown { NumberAnimation { duration: 650; easing.type: Easing.OutCubic } }

    // A full outline fades out once it has filled up (only the green: the track stays).
    property real fade: hideWhenFull && value >= 1 ? 0 : 1
    Behavior on fade {
        SequentialAnimation {
            PauseAnimation { duration: outline.fade > 0.5 ? 550 : 0 }   // let it fill up first
            NumberAnimation { duration: 400 }
        }
    }

    ShaderEffect {
        anchors.fill: parent
        readonly property size size: Qt.size(width, height)
        readonly property real side: Math.min(width, height) - outline.thickness      // inside the item
        readonly property real radius: Math.max(0, Math.min(side / 2, outline.cornerRadius - outline.thickness / 2))
        readonly property real thickness: outline.thickness
        readonly property real value: outline.shown
        readonly property real pixel: 1 / Screen.devicePixelRatio
        readonly property color trackColor: outline.trackColor
        readonly property color color: Qt.alpha(outline.color, outline.color.a * outline.fade)
        fragmentShader: "shaders/outline.frag.qsb"
    }
}
