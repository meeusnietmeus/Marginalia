import QtQuick
import QtQuick.Controls.impl  // IconImage
import DailyTodo.Style
import DailyTodo.Controls

// The toolbar of a flowchart: a new node, note or section, the kind of new arrows, undo / redo.
// `chart` is the FlowchartPage.
Dock {
    id: dock

    required property var chart

    canvas: chart
    keys: ["Double-click the grid", "new node",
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
        text: "Section"
        glyph: Theme.iconSection
        active: dock.chart.drawingSection
        onClicked: dock.chart.toggleDrawSection()
        tip: active ? "" : "Draw a rectangle behind nodes that belong together"
    }
    Dock.Separator {}
    FlowKindSwitch {
        size: 32
        prefix: "New arrows: "
        current: dock.chart.arrowKind
        onPicked: (kind) => dock.chart.arrowKind = kind
    }
    Dock.Separator {}
    DockTool {
        iconSource: Theme.iconUndo
        tip: "Undo (Ctrl+Z)"
        enabled: { dock.chart.historyRevision; return dock.chart.undoStack.length > 0 }
        onClicked: dock.chart.undo()
    }
    DockTool {
        iconSource: Theme.iconRedo
        tip: "Redo (Ctrl+Y)"
        enabled: { dock.chart.historyRevision; return dock.chart.redoStack.length > 0 }
        onClicked: dock.chart.redo()
    }
}
