import QtQuick
import QtQuick.Controls.impl  // IconImage
import QtQuick.Effects
import DailyTodo.Style
import DailyTodo.Controls

// A node (or a free-floating note) of a flowchart, in world units inside the zoomed chart. `chart`
// is the FlowchartPage: it has the model and does every change; this is the card and its handles.
//   click            select (Ctrl / Shift: add to the selection)
//   double-click     type in the card itself: a node's title, a note's whole text
//   drag             move; from the bottom right corner: make it wider or narrower
//   a dot on a side  click for a new connected node there, drag to draw an arrow
//   right-click      the menu
// Under a node with a list: "Add item", while the pointer is anywhere on the list.
Item {
    id: node

    required property var chart
    required property int index
    required property string nid
    required property string title
    required property string body
    required property real nx
    required property real ny
    required property real nw
    required property real nh
    required property string tint
    required property int docPage
    required property bool note
    required property bool collapsed

    readonly property bool selected: chart.selection[nid] === true
    readonly property bool editing: chart.editingNode === nid
    readonly property bool hasChildren: { chart.revision; return chart.edges.some(e => e.from === nid) }
    readonly property bool listItem: { chart.revision; return chart.memberOf[nid] !== undefined }
    // where "Add item" goes, or -1 when it has no list (or it is folded away)
    readonly property real listBottom: {
        chart.revision
        const y = chart.listBottoms[nid]
        return y === undefined ? -1 : y - ny
    }
    readonly property bool lifted: moving.active && moving.mode === "move"
    readonly property bool hovered: nodeHover.hovered
    readonly property bool target: chart.linkTarget === nid
    readonly property bool near: (chart.nearNode === nid || (selected && chart.selectionCount === 1))
                                 && !chart.dragging && chart.linkFrom === "" && !chart.typing
    readonly property color accent: tint !== "" ? Theme.flowchartColor(tint) : Theme.textFaint
    // the sides with a dot: a list's own lines and items are where the others would be
    readonly property var sides: note ? [] : listItem ? ["right"]
                               : listBottom >= 0 ? ["top", "right", "left"] : ["top", "right", "bottom", "left"]

    function dotSpot(side) {
        return side === "left" ? Qt.point(0, height / 2) : side === "right" ? Qt.point(width, height / 2)
             : side === "top" ? Qt.point(width / 2, 0) : Qt.point(width / 2, height)
    }
    function dotAt(p) {
        for (const side of sides) {
            const s = dotSpot(side)
            if (Math.hypot(p.x - s.x, p.y - s.y) <= 12) return side
        }
        return ""
    }

    visible: chart.hidden[nid] !== true
    x: nx
    y: ny
    width: nw
    height: Math.max(note ? 40 : 48, content.implicitHeight + 26)
    z: editing || selected || lifted ? 2 : 1
    onHeightChanged: if (Math.abs(height - nh) > 0.5) chart.setHeight(index, height)
    Component.onCompleted: if (Math.abs(height - nh) > 0.5) chart.setHeight(index, height)

    // ---- the card ----
    // folded: the cards of what is folded away peek out from under it
    Repeater {
        model: node.collapsed && node.hasChildren ? [2, 1] : []
        Rectangle {
            required property int modelData
            x: modelData * 5
            y: modelData * 5
            width: node.width
            height: node.height
            radius: face.radius
            color: Qt.darker(Theme.panel, 1.05 + modelData * 0.05)
            border.color: Theme.hairline
        }
    }
    RectangularShadow {
        anchors.fill: face
        radius: face.radius
        offset.y: node.lifted ? 10 : 3
        blur: node.lifted ? 24 : 9
        spread: -1
        color: Theme.shadow
        Behavior on offset.y { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
        Behavior on blur { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
    }
    RectangularShadow {                          // a soft green glow: being typed in, or about to be joined
        visible: node.editing || node.target
        anchors.fill: face
        radius: face.radius
        blur: 16
        spread: 2
        color: Qt.alpha(Theme.ringDone, 0.32)
    }
    // a node is a raised dark card; a note a lighter one, like paper, with smaller corners
    readonly property color faceTop: note ? Theme.flowNoteRaised : Theme.panelRaised
    readonly property color faceBottom: note ? Theme.flowNote : Theme.panel
    Rectangle {
        id: face
        anchors.fill: parent
        radius: node.note ? 6 : 12
        gradient: Gradient {
            GradientStop { position: 0; color: node.tint !== "" ? Qt.tint(node.faceTop, Qt.alpha(node.accent, node.note ? 0.22 : 0.16)) : node.faceTop }
            GradientStop { position: 1; color: node.tint !== "" ? Qt.tint(node.faceBottom, Qt.alpha(node.accent, node.note ? 0.16 : 0.09)) : node.faceBottom }
        }
        border.width: node.selected || node.editing || node.target ? 1.5 : 1
        border.color: node.selected || node.editing || node.target ? Theme.focusRing
                    : node.tint !== "" ? Qt.alpha(node.accent, node.hovered ? 0.8 : 0.5)
                    : node.hovered ? Theme.hairlineStrong : Theme.hairline
        Rectangle {                              // light along the top edge
            x: parent.radius
            y: 1
            width: parent.width - 2 * x
            height: 1
            color: Theme.surfaceHighlight
        }
    }

    // ---- moving, selecting, the menu (under the content, so what can be clicked there comes first) ----
    HoverHandler {
        id: nodeHover
        cursorShape: node.lifted ? Qt.ClosedHandCursor : Qt.ArrowCursor
        onHoveredChanged: {
            if (hovered) node.chart.hoverNode = node.nid
            else if (node.chart.hoverNode === node.nid) node.chart.hoverNode = ""
        }
    }
    ClickHandler {
        id: nodeClick
        enabled: !node.editing
        onTapped: (eventPoint) => {
            node.chart.tapTaken(eventPoint)
            node.chart.takeKeys()
            if (nodeClick.point.modifiers & (Qt.ControlModifier | Qt.ShiftModifier)) node.chart.toggleSelected(node.nid)
            else node.chart.selectNode(node.nid)
        }
        onDoubleTapped: node.chart.editNode(node.nid)
    }
    ClickHandler {
        acceptedButtons: Qt.RightButton
        onTapped: (eventPoint) => {
            node.chart.tapTaken(eventPoint)
            node.chart.openNodeMenu(node.nid, eventPoint.scenePosition)
        }
    }
    // One handler for every drag that starts on the card: where it starts says what it does.
    DragHandler {
        id: moving
        property string mode: ""                 // "move", "link" (from a dot) or "size" (the corner)
        enabled: !node.editing
        target: null
        grabPermissions: PointerHandler.CanTakeOverFromAnything      // wins from the grid's selection box
        onActiveChanged: {
            if (active) {
                const press = node.mapFromItem(null, centroid.scenePressPosition.x, centroid.scenePressPosition.y)
                const side = node.dotAt(press)
                mode = side !== "" ? "link" : grip.contains(node.mapToItem(grip, press.x, press.y)) ? "size" : "move"
                if (mode === "link") node.chart.beginLink(node.nid, side, centroid.scenePosition)
                else if (mode === "size") node.chart.beginResize(node.nid)
                else node.chart.beginMove(node.nid)
            } else {
                if (mode === "link") node.chart.finishLink()
                else if (mode === "size") node.chart.finishResize()
                else node.chart.finishMove()
                mode = ""
            }
        }
        onCentroidChanged: {
            if (!active || mode === "") return
            const dx = (centroid.scenePosition.x - centroid.scenePressPosition.x) / node.chart.zoom
            const dy = (centroid.scenePosition.y - centroid.scenePressPosition.y) / node.chart.zoom
            if (mode === "link") node.chart.moveLink(centroid.scenePosition)
            else if (mode === "size") node.chart.resizeBy(dx)
            else node.chart.moveBy(dx, dy, centroid.scenePosition)
        }
    }

    // ---- what is on it ----
    Column {
        id: content
        x: 14
        y: 13
        width: parent.width - 28
        spacing: 6

        Item {                                   // a node's title, with the fold button after it
            visible: !node.note || (node.title !== "" && !node.editing)
            width: parent.width
            height: Math.max(20, node.editing ? (editor.item ? editor.item.contentHeight : 0) : titleText.implicitHeight)

            Text {
                id: titleText
                visible: !node.editing
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width - (fold.visible ? fold.width + 6 : 0)
                text: node.title !== "" ? node.title : "Untitled"
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                font.pixelSize: 14
                font.weight: Font.DemiBold
                font.italic: node.title === ""
                color: node.title !== "" ? Theme.text : Theme.textFaint
            }
            // Fold away what its arrows lead to, and show it again: how many are (or would be) hidden.
            Rectangle {
                id: fold
                visible: node.hasChildren && !node.editing
                anchors.right: parent.right
                anchors.rightMargin: -5
                anchors.verticalCenter: parent.verticalCenter
                width: foldRow.implicitWidth + 12
                height: 20
                radius: 10
                color: foldHover.hovered ? Qt.alpha(Theme.text, 0.12)
                     : node.collapsed ? Qt.alpha(Theme.ringDone, 0.18) : "transparent"
                opacity: node.collapsed || node.hovered || node.selected ? 1 : 0.6
                Row {
                    id: foldRow
                    anchors.centerIn: parent
                    spacing: 3
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        text: { node.chart.revision; return node.hasChildren ? node.chart.descendants(node.nid).length : 0 }
                        font.pixelSize: 11
                        font.weight: Font.DemiBold
                        color: node.collapsed || foldHover.hovered ? Theme.text : Theme.textMuted
                    }
                    IconImage {
                        anchors.verticalCenter: parent.verticalCenter
                        source: node.collapsed ? Theme.iconChevronDown : Theme.iconChevronUp
                        sourceSize: Qt.size(12, 12)
                        color: node.collapsed || foldHover.hovered ? Theme.text : Theme.textMuted
                    }
                }
                HoverHandler { id: foldHover; cursorShape: Qt.PointingHandCursor }
                ClickHandler {
                    onTapped: (eventPoint) => { node.chart.tapTaken(eventPoint); node.chart.toggleCollapsed(node.nid) }
                }
                AppToolTip {
                    text: node.collapsed ? "Show what it leads to" : "Fold away what it leads to"
                    shown: foldHover.hovered
                }
            }
        }
        // a note always shows its text
        Text {
            visible: node.note && !node.editing && node.body !== ""
            width: parent.width
            text: node.note ? node.body : ""
            textFormat: Text.MarkdownText
            wrapMode: Text.Wrap
            font.pixelSize: 13
            lineHeight: 1.15
            color: Qt.alpha(Theme.text, 0.88)
        }
        Item {                                   // (room for the editor of a note)
            visible: node.note && node.editing
            width: parent.width
            height: editor.item ? Math.max(18, editor.item.contentHeight) : 18
        }
        // more to read (on hover), and the page of the document it is about
        Row {
            visible: (!node.note && node.body !== "") || node.docPage > 0
            spacing: 8
            IconImage {
                visible: !node.note && node.body !== ""
                anchors.verticalCenter: parent.verticalCenter
                source: Theme.iconAbbreviations
                sourceSize: Qt.size(13, 13)
                color: bodyHover.hovered ? Theme.text : Theme.textFaint
                HoverHandler { id: bodyHover; cursorShape: Qt.PointingHandCursor }
                ClickHandler { onTapped: (eventPoint) => { node.chart.tapTaken(eventPoint); node.chart.openDetails(node.nid) } }
            }
            PillLabel {
                readonly property bool live: node.chart.attachedTo >= 0
                visible: node.docPage > 0
                anchors.verticalCenter: parent.verticalCenter
                text: "p. " + node.docPage
                tint: live && pageHover.hovered ? Theme.ringDone : Theme.text
                textColor: live && pageHover.hovered ? Theme.text : Theme.textMuted
                HoverHandler {
                    id: pageHover
                    cursorShape: node.chart.attachedTo >= 0 ? Qt.PointingHandCursor : Qt.ArrowCursor
                }
                ClickHandler {
                    enabled: node.chart.attachedTo >= 0
                    onTapped: (eventPoint) => { node.chart.tapTaken(eventPoint); node.chart.openPage(node.docPage) }
                }
            }
        }
    }

    // ---- typing in the card: a node's title, a note's whole text ("# " makes a heading) ----
    Loader {
        id: editor
        active: node.editing
        x: content.x
        y: content.y
        width: content.width
        sourceComponent: TextEdit {
            id: field
            property bool ready: false
            property int ticks: 0

            wrapMode: TextEdit.Wrap
            textFormat: TextEdit.PlainText
            selectByMouse: true
            font.pixelSize: node.note ? 13 : 14
            font.weight: node.note ? Font.Normal : Font.DemiBold
            color: Theme.text
            selectionColor: Theme.accent
            selectedTextColor: Theme.accentText

            Component.onCompleted: {
                text = node.chart.editText(node.nid)
                forceActiveFocus()
                if (node.note) cursorPosition = length
                else selectAll()
                ready = true
                settle.start()
            }
            onTextChanged: if (ready) node.chart.typed(node.nid, text)
            // Whatever is still closing when this opens (a menu giving the keyboard back) must not
            // take it away: for a moment it is claimed back. After that, losing it ends the typing.
            onFocusChanged: if (!focus && ready && !settle.running) node.chart.finishEditing()
            Timer {
                id: settle
                interval: 40
                repeat: true
                onTriggered: {
                    if (!field.focus) field.forceActiveFocus()
                    if (++field.ticks > 8) stop()
                }
            }
            Keys.onPressed: (event) => {
                event.accepted = node.chart.editorKey(node.nid, event)
            }
            Text {
                visible: field.length === 0
                text: node.note ? "Write a note" : node.listItem ? "List item" : "Title"
                font: field.font
                color: Theme.textFaint
            }
        }
    }

    // ---- the handles ----
    Item {                                       // the corner to change the width
        id: grip
        visible: !node.editing
        anchors.right: parent.right
        anchors.bottom: parent.bottom
        width: 16
        height: 16
        opacity: node.hovered && !node.chart.dragging ? 1 : 0
        Rectangle { x: 5; y: 9; width: 7; height: 1.5; rotation: -45; radius: 1; color: Theme.textFaint }
        HoverHandler { cursorShape: Qt.SizeFDiagCursor }
    }
    Repeater {
        model: node.sides
        Item {
            id: dot
            required property string modelData
            visible: node.near || linking.active     // (hidden, it would lose the drag)
            width: 24
            height: 24
            x: node.dotSpot(modelData).x - width / 2
            y: node.dotSpot(modelData).y - height / 2
            Rectangle {
                anchors.centerIn: parent
                width: dotHover.hovered ? 18 : 9
                height: width
                radius: width / 2
                color: dotHover.hovered ? Theme.accent : Theme.panelRaised
                border.width: dotHover.hovered ? 0 : 1.5
                border.color: Theme.ringDone
                Behavior on width { NumberAnimation { duration: 90 } }
                IconImage {
                    visible: dotHover.hovered
                    anchors.centerIn: parent
                    source: Theme.iconPlus
                    sourceSize: Qt.size(12, 12)
                    color: Theme.accentText
                }
            }
            HoverHandler { id: dotHover; cursorShape: Qt.PointingHandCursor }
            AppToolTip { text: "Click for a new node, drag for an arrow"; shown: dotHover.hovered }
            ClickHandler {
                onTapped: (eventPoint) => { node.chart.tapTaken(eventPoint); node.chart.addConnected(node.nid, dot.modelData) }
            }
            DragHandler {                        // (the half of the dot outside the card)
                id: linking
                target: null
                grabPermissions: PointerHandler.CanTakeOverFromAnything
                onActiveChanged: {
                    if (active) node.chart.beginLink(node.nid, dot.modelData, centroid.scenePosition)
                    else node.chart.finishLink()
                }
                onCentroidChanged: if (active) node.chart.moveLink(centroid.scenePosition)
            }
        }
    }

    // ---- under its list ----
    Item {
        visible: node.listBottom >= 0
        Rectangle {
            id: addRow
            readonly property bool dropping: node.chart.dropList === node.nid
            x: node.chart.listIndent
            y: node.listBottom
            width: dropping ? node.width : addLabel.implicitWidth + 24
            height: node.chart.addRowHeight - 4
            radius: 8
            opacity: dropping || (!node.chart.dragging && (node.chart.nearLists[node.nid] === true || node.selected)) ? 1 : 0
            visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: 110 } }
            color: dropping ? Qt.alpha(Theme.ringDone, 0.16) : addHover.hovered ? Theme.panelRaised
                 : Qt.alpha(Theme.window, 0.85)      // (over an arrow that passes under it)
            border.color: dropping ? Theme.focusRing : "transparent"
            Row {
                id: addLabel
                x: 8
                anchors.verticalCenter: parent.verticalCenter
                spacing: 6
                IconImage {
                    anchors.verticalCenter: parent.verticalCenter
                    source: Theme.iconPlus
                    sourceSize: Qt.size(13, 13)
                    color: addHover.hovered || addRow.dropping ? Theme.ringDone : Theme.textFaint
                }
                Text {
                    anchors.verticalCenter: parent.verticalCenter
                    text: addRow.dropping ? "Add to this list" : "Add item"
                    font.pixelSize: 12
                    color: addHover.hovered || addRow.dropping ? Theme.text : Theme.textFaint
                }
            }
            HoverHandler { id: addHover; cursorShape: Qt.PointingHandCursor }
            ClickHandler {
                onTapped: (eventPoint) => { node.chart.tapTaken(eventPoint); node.chart.addListItem(node.nid) }
            }
        }
    }
}
