import QtQuick
import QtQuick.Controls
import DailyTodo.Style
import DailyTodo.Controls

// The small bar over what is selected on a flowchart (a node, several, or an arrow), with what can
// be done to it. The right-click menus have the same and more. `chart` is the FlowchartPage.
Item {
    id: bar

    required property var chart
    readonly property bool one: chart.selectedNode !== ""
    readonly property bool section: chart.selectedSection !== ""
    readonly property bool several: chart.itemCount > 1
    readonly property bool arrow: chart.selectedEdge !== ""
    readonly property var node: { chart.revision; const n = chart.nodeOf(chart.selectedNode); return n ? { note: n.note, tint: n.tint } : null }
    readonly property var edge: { chart.revision; return chart.edgeOf(chart.selectedEdge) }
    readonly property string tint: {
        chart.revision
        if (node) return node.tint
        const s = chart.sectionOf(chart.selectedSection)
        return s ? s.tint : ""
    }
    readonly property bool listEdge: !!edge && chart.isListEdge(edge)
    readonly property bool coloursOpen: colours.visible

    width: row.implicitWidth + 8
    height: 36

    InputBlocker {}
    Surface { anchors.fill: parent; elevation: 2; radius: height / 2; edgeColor: Theme.hairlineStrong }

    component Tool: IconButton {
        id: tool
        property string tip
        compact: true
        implicitHeight: 28
        focusPolicy: Qt.NoFocus
        textColor: hovered ? Theme.text : Theme.textMuted
        AppToolTip { text: tool.tip; shown: tool.hovered }
    }

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 2

        Tool {                                   // its colour
            id: colourButton
            visible: !bar.arrow
            tip: "Colour"
            contentItem: Item {
                Rectangle {
                    anchors.centerIn: parent
                    width: 14
                    height: 14
                    radius: 7
                    color: bar.tint !== "" ? Theme.flowchartColor(bar.tint) : "transparent"
                    border.width: 1.5
                    border.color: bar.tint !== "" ? "transparent" : colourButton.textColor
                }
            }
            onClicked: colours.visible ? colours.close() : colours.open()

            Popup {
                id: colours
                x: (colourButton.width - width) / 2
                y: -height - 10
                padding: 6
                focus: true
                closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
                background: Surface { elevation: 2; radius: height / 2; edgeColor: Theme.hairlineStrong }
                contentItem: FlowSwatches {
                    current: bar.several ? "-" : bar.tint
                    onPicked: (color) => { colours.close(); bar.chart.setColor(color) }
                }
            }
        }
        Tool {
            visible: bar.one && !!bar.node && !bar.node.note
            iconSource: Theme.iconAbbreviations
            tip: "Description (shows on hover)"
            onClicked: bar.chart.openDetails(bar.chart.selectedNode)
        }
        Tool {
            visible: bar.one && !!bar.node && !bar.node.note
            iconSource: Theme.iconListPlus
            tip: "Add a list item under it"
            onClicked: bar.chart.addListItem(bar.chart.selectedNode)
        }

        Tool {
            visible: bar.section
            iconSource: Theme.iconEdit
            tip: "Rename (or double-click the title)"
            onClicked: bar.chart.editSection(bar.chart.selectedSection)
        }
        Tool {
            visible: bar.section
            iconSource: Theme.iconFit
            tip: "Fit it to its nodes"
            onClicked: bar.chart.fitSection(bar.chart.selectedSection)
        }
        Tool {
            visible: bar.one || (bar.several && bar.chart.selectionCount > 0)
            iconSource: Theme.iconSection
            tip: "Put in a section (Ctrl+G)"
            onClicked: bar.chart.addSectionAround()
        }

        Tool {
            visible: bar.chart.selectionCount > 1
            iconSource: Theme.iconAlignTops
            tip: "Line up their tops"
            onClicked: bar.chart.alignSelection("ny")
        }
        Tool {
            visible: bar.chart.selectionCount > 1
            iconSource: Theme.iconAlignLefts
            tip: "Line up their left sides"
            onClicked: bar.chart.alignSelection("nx")
        }

        FlowKindSwitch {
            visible: bar.arrow && !bar.listEdge
            current: bar.edge ? bar.edge.kind : ""
            onPicked: (kind) => bar.chart.setKind(bar.chart.selectedEdge, kind)
        }
        Tool {
            visible: bar.arrow && !bar.listEdge
            iconSource: Theme.iconEdit
            tip: "Label (or double-click the arrow)"
            onClicked: bar.chart.editLabel(bar.chart.selectedEdge)
        }
        Tool {
            visible: bar.arrow && !bar.listEdge
            iconSource: Theme.iconReverse
            tip: "Turn it around"
            onClicked: bar.chart.reverseEdge(bar.chart.selectedEdge)
        }
        Tool {
            visible: bar.arrow
            iconSource: bar.listEdge ? Theme.iconCurve : Theme.iconListTree
            tip: bar.listEdge ? "Show it with an arrow instead" : "Show it as a list item instead"
            onClicked: bar.chart.setEdgeList(bar.chart.selectedEdge, !bar.listEdge)
        }

        Tool {
            iconSource: Theme.iconTrash
            tip: bar.section ? "Remove the section, not its nodes (Del)" : "Delete (Del)"
            textColor: hovered ? Theme.danger : Theme.textMuted
            onClicked: bar.chart.removeSelected()
        }
    }
}
