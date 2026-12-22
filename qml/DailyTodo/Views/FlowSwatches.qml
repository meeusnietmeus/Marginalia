import QtQuick
import DailyTodo.Style
import DailyTodo.Controls

// The colours a node can have, side by side; the first one is "none" (crossed out).
Row {
    id: swatches

    property string current: ""
    signal picked(string color)

    spacing: 2

    Repeater {
        model: [""].concat(Theme.flowchartPresets)
        Item {
            id: swatch
            required property string modelData
            width: 26
            height: 26
            scale: swatchHover.hovered ? 1.14 : 1
            Behavior on scale { NumberAnimation { duration: 90 } }

            Rectangle {
                anchors.centerIn: parent
                width: 16
                height: 16
                radius: 8
                color: swatch.modelData === "" ? "transparent" : Theme.flowchartColor(swatch.modelData)
                border.width: swatch.modelData === "" ? 1.5 : 0
                border.color: Theme.textFaint
                Rectangle {                              // "none": a slash
                    visible: swatch.modelData === ""
                    anchors.centerIn: parent
                    width: 12
                    height: 1.5
                    rotation: -45
                    color: Theme.textFaint
                }
            }
            Rectangle {                                  // a ring around the current one
                visible: swatch.modelData === swatches.current
                anchors.centerIn: parent
                width: 24
                height: 24
                radius: 12
                color: "transparent"
                border.width: 1.5
                border.color: Theme.text
            }
            HoverHandler { id: swatchHover; cursorShape: Qt.PointingHandCursor }
            ClickHandler { onTapped: swatches.picked(swatch.modelData) }
        }
    }
}
