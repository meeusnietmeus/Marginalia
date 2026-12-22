import QtQuick
import QtQuick.Shapes
import DailyTodo.Style

// One connection of a flowchart, drawn in world units inside the zoomed chart: an arrow (a soft
// curve out of one side of a node into a side of another, with an optional label), a relation is
// dashed with an open head), or, for a list item, the bracket line from its list's node. `chart` is the FlowchartPage, which has the geometry.
Item {
    id: arrow

    required property var chart
    required property var modelData          // { id, from, to, fromSide, toSide, label, ... }

    // null while it isn't shown (folded away, or being dragged to another node)
    readonly property var drawing: { chart.revision; return chart.drawingOf(modelData) }
    readonly property bool selected: chart.selectedEdge === modelData.id
    readonly property bool hovered: chart.hoverEdge === modelData.id
    readonly property bool lit: {
        const focus = chart.hoverNode !== "" ? chart.hoverNode : chart.selectedNode
        return hovered || (focus !== "" && (modelData.from === focus || modelData.to === focus))
    }
    // opaque, so a line and its head (or two list lines) don't get darker where they overlap
    readonly property color ink: {
        if (selected) return Theme.ringDone
        const tint = modelData.color !== "" ? Theme.flowchartColor(modelData.color) : Theme.text
        return Qt.tint(Theme.window, Qt.alpha(tint, lit ? 0.85 : modelData.color !== "" ? 0.7 : 0.42))
    }
    readonly property bool relation: chart.isRelation(modelData)
    // zoomed out, lines stay thick enough to see
    readonly property real weight: (selected || lit ? 2 : 1.6) * Math.max(1, 0.75 / chart.zoom)

    visible: drawing !== null
    z: selected ? 2 : lit ? 1 : 0

    Shape {
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: arrow.ink
            strokeWidth: arrow.weight
            fillColor: "transparent"
            capStyle: ShapePath.FlatCap
            joinStyle: ShapePath.RoundJoin
            strokeStyle: arrow.relation ? ShapePath.DashLine : ShapePath.SolidLine
            dashPattern: [4, 3]
            PathSvg { path: arrow.drawing ? arrow.drawing.line : "" }
        }
        ShapePath {
            strokeColor: arrow.ink
            strokeWidth: arrow.relation ? arrow.weight : 1
            joinStyle: ShapePath.RoundJoin
            fillColor: arrow.relation ? Theme.window : arrow.ink
            PathSvg { path: arrow.drawing ? arrow.drawing.heads : "" }
        }
    }

    Rectangle {
        visible: arrow.modelData.label !== "" && !!arrow.drawing && !!arrow.drawing.middle
                 && arrow.chart.zoom > 0.45 && arrow.chart.labelEdge !== arrow.modelData.id
        x: arrow.drawing && arrow.drawing.middle ? arrow.drawing.middle.x - width / 2 : 0
        y: arrow.drawing && arrow.drawing.middle ? arrow.drawing.middle.y - height / 2 : 0
        width: labelText.implicitWidth + 16
        height: 22
        radius: 11
        color: Theme.window
        border.color: arrow.selected ? Theme.ringDone : arrow.lit ? Theme.hairlineStrong : Theme.hairline
        Text {
            id: labelText
            anchors.centerIn: parent
            text: arrow.modelData.label
            textFormat: Text.PlainText
            font.pixelSize: 12
            color: arrow.selected || arrow.lit ? Theme.text : Theme.textMuted
        }
    }
}
