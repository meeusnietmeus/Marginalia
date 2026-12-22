import QtQuick
import DailyTodo.Style
import DailyTodo.Controls

// A section of a flowchart: a titled rectangle behind the nodes that belong together, in world units.
// The nodes on it are in it; moving it takes them along. Its inside is the grid (double-click for a
// node, drag to select); its title bar is what you click, drag and right-click, and its edges and
// corners resize it. `chart` is the FlowchartPage.
Item {
    id: section

    required property var chart
    required property string sid
    required property string title
    required property real sx
    required property real sy
    required property real sw
    required property real sh
    required property string tint

    readonly property bool selected: chart.sectionSelection[sid] === true
    readonly property bool editing: chart.editingSection === sid
    readonly property color accent: tint !== "" ? Theme.flowchartColor(tint) : Theme.textMuted
    // zoomed out, the titles stay readable: they are what the overview is for
    readonly property real textScale: Math.min(2.2, Math.max(1, 0.7 / chart.zoom))

    x: sx
    y: sy
    width: sw
    height: sh

    Rectangle {
        anchors.fill: parent
        radius: 16
        color: Qt.alpha(section.accent, section.tint !== "" ? 0.10 : 0.06)
        border.width: (section.selected ? 1.5 : 1) * Math.max(1, 0.75 / section.chart.zoom)
        border.color: section.selected ? Theme.focusRing : Qt.alpha(section.accent, barHover.hovered ? 0.55 : 0.28)
    }

    Item {                                       // the title bar
        id: bar
        width: parent.width
        height: Math.min(parent.height, 38 * section.textScale)
        HoverHandler { id: barHover; cursorShape: moving.active ? Qt.ClosedHandCursor : Qt.SizeAllCursor }
        ClickHandler {
            id: click
            enabled: !section.editing
            onTapped: (eventPoint) => {
                if (section.chart.arrowUnder(eventPoint.scenePosition)) return    // (it takes the click)
                section.chart.tapTaken(eventPoint)
                section.chart.takeKeys()
                if (click.point.modifiers & (Qt.ControlModifier | Qt.ShiftModifier)) section.chart.toggleSection(section.sid)
                else section.chart.setSelection([], [section.sid])
            }
            onDoubleTapped: (eventPoint) => {
                if (!section.chart.arrowUnder(eventPoint.scenePosition)) section.chart.editSection(section.sid)
            }
        }
        ClickHandler {
            acceptedButtons: Qt.RightButton
            onTapped: (eventPoint) => {
                if (section.chart.arrowUnder(eventPoint.scenePosition)) return
                section.chart.tapTaken(eventPoint)
                section.chart.openSectionMenu(section.sid, eventPoint.scenePosition)
            }
        }
        DragHandler {
            id: moving
            enabled: !section.editing
            target: null
            grabPermissions: PointerHandler.CanTakeOverFromAnything      // wins from the grid's selection box
            onActiveChanged: {
                if (active) section.chart.beginMove("", section.sid)
                else section.chart.finishMove()
            }
            onCentroidChanged: if (active) {
                section.chart.moveBy((centroid.scenePosition.x - centroid.scenePressPosition.x) / section.chart.zoom,
                                     (centroid.scenePosition.y - centroid.scenePressPosition.y) / section.chart.zoom,
                                     centroid.scenePosition)
            }
        }
        Text {
            visible: !section.editing
            x: 18
            y: 11 * section.textScale
            width: parent.width - 36
            text: section.title
            textFormat: Text.PlainText
            elide: Text.ElideRight
            font.family: Theme.serifFont
            font.pixelSize: 16 * section.textScale
            color: section.tint !== "" ? Qt.tint(Theme.text, Qt.alpha(section.accent, 0.55)) : Theme.textMuted
        }
        Loader {
            active: section.editing
            x: 18
            y: 11 * section.textScale
            width: parent.width - 36
            sourceComponent: TextInput {
                id: field
                property bool ready: false
                property int ticks: 0
                clip: true
                selectByMouse: true
                font.family: Theme.serifFont
                font.pixelSize: 16 * section.textScale
                color: Theme.text
                selectionColor: Theme.accent
                selectedTextColor: Theme.accentText
                Component.onCompleted: {
                    text = section.title
                    forceActiveFocus()
                    selectAll()
                    ready = true
                    settle.start()
                }
                onTextChanged: if (ready) section.chart.typedSection(section.sid, text)
                // (as in FlowNode: what is still closing must not take the keyboard away)
                onFocusChanged: if (!focus && ready && !settle.running) section.chart.finishEditing()
                Timer {
                    id: settle
                    interval: 40
                    repeat: true
                    onTriggered: {
                        if (!field.focus) field.forceActiveFocus()
                        if (++field.ticks > 8) stop()
                    }
                }
                Keys.onReturnPressed: section.chart.takeKeys()
                Keys.onEnterPressed: section.chart.takeKeys()
                Keys.onEscapePressed: section.chart.takeKeys()
                Keys.onTabPressed: section.chart.takeKeys()
                Text {
                    visible: field.length === 0
                    text: "Section title"
                    font: field.font
                    color: Theme.textFaint
                }
            }
        }
    }

    // the edges and corners: which way each one pulls
    Repeater {
        model: [[0, -1], [0, 1], [-1, 0], [1, 0], [-1, -1], [1, -1], [-1, 1], [1, 1]]
        Item {
            id: edge
            required property var modelData
            readonly property int h: modelData[0]
            readonly property int v: modelData[1]
            readonly property real grip: 10 / section.chart.zoom
            readonly property real corner: 18 / section.chart.zoom
            readonly property bool isCorner: h !== 0 && v !== 0
            width: isCorner ? corner : h !== 0 ? grip : section.width
            height: isCorner ? corner : v !== 0 ? grip : section.height
            x: h < 0 ? -width / 2 : h > 0 ? section.width - width / 2 : 0
            y: v < 0 ? -height / 2 : v > 0 ? section.height - height / 2 : 0
            Rectangle {
                visible: edge.isCorner && section.selected && section.chart.selectedSection === section.sid
                anchors.centerIn: parent
                width: 9 / section.chart.zoom
                height: width
                radius: width / 2
                color: Theme.panelRaised
                border.width: 1.5 / section.chart.zoom
                border.color: Theme.ringDone
            }
            HoverHandler {
                cursorShape: edge.isCorner ? (edge.h === edge.v ? Qt.SizeFDiagCursor : Qt.SizeBDiagCursor)
                                           : edge.h !== 0 ? Qt.SizeHorCursor : Qt.SizeVerCursor
            }
            ClickHandler {
                onTapped: (eventPoint) => {
                    if (section.chart.arrowUnder(eventPoint.scenePosition)) return
                    section.chart.tapTaken(eventPoint)
                    section.chart.takeKeys()
                    section.chart.setSelection([], [section.sid])
                }
            }
            DragHandler {
                target: null
                grabPermissions: PointerHandler.CanTakeOverFromAnything
                onActiveChanged: {
                    if (active) section.chart.beginSectionResize(section.sid, edge.h, edge.v)
                    else section.chart.finishResize()
                }
                onCentroidChanged: if (active) {
                    section.chart.resizeSectionBy((centroid.scenePosition.x - centroid.scenePressPosition.x) / section.chart.zoom,
                                                  (centroid.scenePosition.y - centroid.scenePressPosition.y) / section.chart.zoom)
                }
            }
        }
    }
}
