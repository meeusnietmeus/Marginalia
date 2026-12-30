import QtQuick
import DailyTodo.Style
import DailyTodo.Controls

// The one toolbar of a canvas (the flowcharts, the resource graph), floating at its bottom: what
// that page puts in it, then the zoom, and the mouse and keys on request.
//   canvas  the page: zoom, viewCentre, zoomAt(point, factor) and fit(animated)
//   keys    the lines of the help, two texts for each: what to do, what it does
Item {
    id: dock

    required property var canvas
    property var keys: []
    default property alias tools: tools.data

    width: row.implicitWidth + 12
    height: 44

    component Separator: Item {
        width: 13
        height: 32
        Divider { upright: true; anchors.centerIn: parent; height: 18; color: Theme.hairlineStrong }
    }

    InputBlocker {}
    Surface { anchors.fill: parent; elevation: 2; radius: height / 2 }

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 2

        Row { id: tools; spacing: 2 }

        Separator {}
        DockTool {
            iconSource: Theme.iconZoomOut
            tip: "Zoom out"
            onClicked: dock.canvas.zoomAt(dock.canvas.viewCentre, 1 / 1.2)
        }
        AppButton {
            compact: true
            implicitHeight: 32
            implicitWidth: 52
            leftPadding: 0
            rightPadding: 0
            focusPolicy: Qt.NoFocus
            text: Math.round(dock.canvas.zoom * 100) + "%"
            textColor: hovered ? Theme.text : Theme.textMuted
            tip: "Back to 100%"
            onClicked: dock.canvas.zoomAt(dock.canvas.viewCentre, 1 / dock.canvas.zoom)
        }
        DockTool {
            iconSource: Theme.iconZoomIn
            tip: "Zoom in"
            onClicked: dock.canvas.zoomAt(dock.canvas.viewCentre, 1.2)
        }
        DockTool {
            iconSource: Theme.iconFit
            tip: "Fit everything"
            onClicked: dock.canvas.fit(true)
        }
        Separator {}
        DockTool {
            id: helpButton
            iconSource: Theme.iconHelp
            tip: help.open ? "" : "Mouse and keys"
            active: help.open
            onClicked: help.toggle()

            Lazy {
                id: help
                sourceComponent: AppPopup {
                    x: helpButton.width - width + 6
                    y: -height - 16
                    padding: 18
                    radius: 16
                    focus: true
                    contentItem: Grid {
                        columns: 2
                        columnSpacing: 22
                        rowSpacing: 8
                        Repeater {
                            model: dock.keys
                            ContentText {
                                required property int index
                                required property string modelData
                                content: modelData
                                font.pixelSize: 12
                                color: index % 2 === 0 ? Theme.text : Theme.textMuted
                            }
                        }
                    }
                }
            }
        }
    }
}
