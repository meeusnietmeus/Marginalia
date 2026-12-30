import QtQuick
import QtQuick.Effects

// Reading mode's haze: everything below the pointer is frosted, so it is clear which line is being read.
Item {
    id: haze

    required property Item over              // what is hazed
    required property color desk             // the colour it is washed with
    required property real pointerY
    required property real lineHeight
    Behavior on pointerY { NumberAnimation { duration: 90; easing.type: Easing.OutCubic } }

    // About one and a bit lines below the pointer the glass starts, and frosts in over `feather`
    readonly property real clearUntil: pointerY + lineHeight * 1.25
    readonly property real featherHeight: Math.max(36, lineHeight * 1.5)

    // A frosted pane over the lower part of the document: a blurred copy of what is under it,
    // fading in from nothing at the top, plus a light wash of the desk colour.
    Item {
        id: glass
        y: haze.clearUntil
        width: parent.width
        height: Math.max(0, parent.height - y)

        ShaderEffectSource {
            id: snapshot
            anchors.fill: parent                     // (without a size there is nothing to blur)
            sourceItem: haze.over
            visible: false
            sourceRect: {
                haze.clearUntil                      // follow the glass and the scrolling
                haze.over.contentY
                haze.over.contentX
                const p = glass.mapToItem(haze.over, 0, 0)
                return Qt.rect(p.x, p.y, glass.width, glass.height)
            }
        }
        Item {                                       // how much of the blur shows: none -> all
            id: fade
            anchors.fill: parent
            visible: false
            layer.enabled: true
            Rectangle {
                anchors.fill: parent
                gradient: Gradient {
                    GradientStop { position: 0; color: "#00000000" }
                    GradientStop { position: Math.min(1, haze.featherHeight / Math.max(1, fade.height)); color: "black" }
                    GradientStop { position: 1; color: "black" }
                }
            }
        }
        MultiEffect {
            anchors.fill: parent
            source: snapshot
            blurEnabled: true
            blur: 1
            blurMax: 32
            autoPaddingEnabled: false                // (or it runs over the line being read)
            maskEnabled: true
            maskThresholdMin: 0.5                    // (with the spread: fades in along the mask)
            maskSpreadAtMin: 1
            maskSource: fade
        }
        Rectangle {                                  // the frost
            anchors.fill: parent
            gradient: Gradient {
                GradientStop { position: 0; color: Qt.alpha(haze.desk, 0) }
                GradientStop { position: Math.min(1, haze.featherHeight / Math.max(1, glass.height)); color: Qt.alpha(haze.desk, 0.5) }
                GradientStop { position: 1; color: Qt.alpha(haze.desk, 0.5) }
            }
        }
    }
}
