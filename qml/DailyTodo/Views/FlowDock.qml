import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl  // IconImage
import DailyTodo.Style
import DailyTodo.Controls

// The one toolbar of a flowchart, at the bottom: a new node, note or section, the kind of new arrows, undo / redo, the zoom, and the
// mouse and keys on request. `chart` is the FlowchartPage.
Item {
    id: dock

    required property var chart

    width: row.implicitWidth + 12
    height: 44

    InputBlocker {}
    Surface { anchors.fill: parent; elevation: 2; radius: height / 2 }

    component Tool: IconButton {
        id: tool
        property string tip
        implicitWidth: 32
        implicitHeight: 32
        focusPolicy: Qt.NoFocus
        textColor: hovered ? Theme.text : Theme.textMuted
        AppToolTip { text: tool.tip; shown: tool.hovered && tool.tip !== "" }
    }
    component Divider: Item {
        width: 13
        height: 32
        Rectangle { anchors.centerIn: parent; width: 1; height: 18; color: Theme.hairlineStrong }
    }
    component AddButton: AppButton {
        id: add
        property url glyph
        implicitHeight: 32
        leftPadding: 12
        rightPadding: 14
        focusPolicy: Qt.NoFocus
        contentItem: Row {
            spacing: 7
            IconImage {
                anchors.verticalCenter: parent.verticalCenter
                source: add.glyph
                sourceSize: Qt.size(15, 15)
                color: add.textColor
            }
            ContentText {
                anchors.verticalCenter: parent.verticalCenter
                content: add.text
                font.pixelSize: 13
                color: add.textColor
            }
        }
    }

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 2

        AddButton {
            text: "Node"
            glyph: Theme.iconPlus
            filled: true
            onClicked: dock.chart.addInView(false)
        }
        AddButton {
            text: "Note"
            glyph: Theme.iconNote
            onClicked: dock.chart.addInView(true)
        }
        AddButton {
            id: sectionButton
            text: "Section"
            glyph: Theme.iconSection
            active: dock.chart.drawingSection
            onClicked: dock.chart.toggleDrawSection()
            AppToolTip { text: "Draw a rectangle behind nodes that belong together"; shown: sectionButton.hovered && !sectionButton.active }
        }
        Divider {}
        FlowKindSwitch {
            size: 32
            prefix: "New arrows: "
            current: dock.chart.arrowKind
            onPicked: (kind) => dock.chart.arrowKind = kind
        }
        Divider {}
        Tool {
            iconSource: Theme.iconUndo
            tip: "Undo (Ctrl+Z)"
            enabled: { dock.chart.historyRevision; return dock.chart.undoStack.length > 0 }
            onClicked: dock.chart.undo()
        }
        Tool {
            iconSource: Theme.iconRedo
            tip: "Redo (Ctrl+Y)"
            enabled: { dock.chart.historyRevision; return dock.chart.redoStack.length > 0 }
            onClicked: dock.chart.redo()
        }
        Divider {}
        Tool {
            iconSource: Theme.iconZoomOut
            tip: "Zoom out"
            onClicked: dock.chart.zoomAt(dock.chart.viewCentre, 1 / 1.2)
        }
        AppButton {
            id: zoomLabel
            compact: true
            implicitHeight: 32
            implicitWidth: 52
            leftPadding: 0
            rightPadding: 0
            focusPolicy: Qt.NoFocus
            text: Math.round(dock.chart.zoom * 100) + "%"
            textColor: hovered ? Theme.text : Theme.textMuted
            onClicked: dock.chart.zoomAt(dock.chart.viewCentre, 1 / dock.chart.zoom)
            AppToolTip { text: "Back to 100%"; shown: zoomLabel.hovered }
        }
        Tool {
            iconSource: Theme.iconZoomIn
            tip: "Zoom in"
            onClicked: dock.chart.zoomAt(dock.chart.viewCentre, 1.2)
        }
        Tool {
            iconSource: Theme.iconFit
            tip: "Fit everything"
            onClicked: dock.chart.fit(true)
        }
        Divider {}
        Tool {
            id: helpButton
            iconSource: Theme.iconHelp
            tip: help.visible ? "" : "Mouse and keys"
            active: help.visible
            onClicked: help.visible ? help.close() : help.open()

            Popup {
                id: help
                x: helpButton.width - width + 6
                y: -height - 16
                padding: 18
                focus: true
                closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
                background: Surface { elevation: 2; radius: 16 }
                contentItem: Grid {
                    columns: 2
                    columnSpacing: 22
                    rowSpacing: 8
                    Repeater {
                        model: ["Double-click the grid", "new node",
                                "Double-click, or Enter", "type in a node, note or arrow",
                                "Enter in a new list item", "next item",
                                "Tab", "new connected node (or list item)",
                                "Click a dot  ·  drag it", "new connected node  ·  arrow",
                                "Drag an arrow's end", "connect it somewhere else",
                                "Drag a list item away", "take it out of the list",
                                "Drop a node under a list", "add it to the list",
                                "Drag a section's title", "move it with its nodes",
                                "Ctrl+G", "section around the selected nodes",
                                "Drag on the grid, Ctrl+click", "select several",
                                "Right-, middle- or Shift+drag  ·  scroll", "move around  ·  zoom",
                                "Right-click", "everything else",
                                "Ctrl+D  ·  Del", "duplicate  ·  delete"]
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
