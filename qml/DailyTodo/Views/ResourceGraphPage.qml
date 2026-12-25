import QtQuick
import QtQuick.Controls
import QtQuick.Shapes
import DailyTodo.Style
import DailyTodo.Controls

// "Resource graph": every resource of the workspace on a board. Each top tag is a card, its sub-tags
// and resources are an outline in it, and the links between resources run between the cards (see
// core/resource_graph.py for how it is laid out).
//   GraphCard       a top tag's card
//   GraphRow        a sub-tag, a resource, or "12 more"
//   GraphTagPanel   the tag tree and the progress filter, top right
//   GraphDock       the toolbar at the bottom: find, links, folding, zoom, help
//
// Drag with any mouse button to move around, scroll to zoom. Click a tag to fold it, a resource to
// open it, right-click it for its menu. Everything starts folded: just the titles of the cards.
// Hovering a resource lights up its links; a click on its link count pins them, and unfolds whatever
// they lead to.
//
// The board is one item in board units that is moved and scaled as a whole, and nothing on it depends
// on where it is, so moving around costs next to nothing. What is under the pointer is worked out
// here, for the whole board, from where the rows are.
Item {
    id: view

    required property var controller
    required property var actions            // the resource menu and dialogs (ResourceActions)
    readonly property var graph: controller.resourceGraph

    // ---- the view: screen = board * zoom + pan ----
    property real zoom: 1
    property real panX: 0
    property real panY: 0
    property bool moved: false                   // the user picked what to look at: leave it there
    readonly property real minZoom: 0.12
    readonly property real maxZoom: 2
    // the free part of the page: left of the tags, above the toolbar (and below what is pinned)
    readonly property real viewWidth: Math.max(200, width - (tagPanel.folded ? 0 : tagPanel.width + 16))
    readonly property real viewTop: pinnedId >= 0 ? 72 : 28
    readonly property real viewHeight: Math.max(120, height - viewTop - 78)
    readonly property point viewCentre: Qt.point(viewWidth / 2, viewTop + viewHeight / 2)

    // the visible part of the board and some more around it, in big steps: rows there are filled in
    readonly property real nearStep: 480
    readonly property real nearLeft: Math.floor(-panX / zoom / nearStep - 1) * nearStep - graph.rowWidth
    readonly property real nearRight: Math.ceil((width - panX) / zoom / nearStep + 1) * nearStep
    readonly property real nearTop: Math.floor(-panY / zoom / nearStep - 1) * nearStep
    readonly property real nearBottom: Math.ceil((height - panY) / zoom / nearStep + 1) * nearStep
    // zoomed out, lines stay thick enough to see (in steps: they are not made again all the time)
    readonly property real lineScale: zoom > 0.7 ? 1 : zoom > 0.45 ? 1.5 : zoom > 0.25 ? 2.4 : 4

    // ---- what there is (read once per change) ----
    property var nodes: []
    property var areas: []
    property var nodeById: ({})
    property var areaByTag: ({})
    property var links: []
    property var belongs: []                     // flowcharts whose document is listed somewhere else
    property bool settled: false                 // it has been shown: what moves from now on, glides
    function readData() {
        nodes = graph.nodes
        areas = graph.areas
        const byId = {}, byTag = {}
        for (const n of nodes) byId[n.id] = n
        for (const a of areas) byTag[a.tag] = a
        nodeById = byId
        areaByTag = byTag
    }
    function readBoard() {
        links = graph.links
        const rest = ["", "", ""]                // one link, a few, many
        const bands = graph.bands, drawn = bands.length > 0 ? bands : links
        const few = Math.max(1, drawn.reduce((most, l) => Math.max(most, l.count), 0) / 8)
        for (const l of drawn)
            rest[l.count > 4 * few ? 2 : l.count > few ? 1 : 0] += l.line
        restLines = rest
        belongs = graph.belongs
        restBelongs = belongs.map(l => l.line).join("")
        hoverKey = ""
        light()
    }
    readonly property var statusList: controller.statuses()
    readonly property var statusCounts: {
        const counts = {}
        for (const n of nodes) counts[n.status] = (counts[n.status] || 0) + 1
        return counts
    }
    function statusLabel(key) {
        const s = statusList.find(s => s.key === key)
        return s ? s.label : key
    }
    function tint(color) { return color < 0 ? Theme.textMuted : Theme.areaColor(color) }

    // ---- picking: what doesn't match steps back ----
    property int focusTag: -2                    // the tag picked in the list (-2: none, -1: untagged)
    property string focusStatus: ""              // a status picked in the list ("": all)
    readonly property string focusName: areaByTag[focusTag] ? areaByTag[focusTag].name : ""
    // the picked tag, the ones above it and the ones below it
    readonly property var focusFamily: {
        const family = {}
        family[focusTag] = true
        for (let a = areaByTag[focusTag]; a && a.parent >= 0; a = areaByTag[a.parent]) family[a.parent] = true
        const below = {}
        below[focusTag] = true
        for (const a of areas)                   // (a tag comes after the one above it)
            if (a.parent >= 0 && below[a.parent]) family[a.tag] = below[a.tag] = true
        return family
    }
    function tagStands(tag) { return focusTag === -2 || focusFamily[tag] === true }
    function resourceStands(tags, status) {
        return (focusStatus === "" || status === focusStatus)
            && (focusTag === -2 || (focusTag === -1 ? tags.length === 0 : tags.indexOf(focusName) >= 0))
    }
    // how many resources a tag holds; of the picked status: "3 of 12"
    function countText(count, byStatus) {
        return focusStatus === "" ? String(count) : (byStatus[focusStatus] || 0) + " of " + count
    }
    function pickTag(tag) {
        if (focusTag === tag) focusTag = -2
        else showTag(tag)
    }
    // Show one tag: pick it, unfold it and go to it (one that holds nothing is only picked). Asked
    // for before the graph is built, or before the page has its size, it waits.
    property int pendingTag: -2
    function showTag(tag) {
        if (!graph.built || width <= 0) { pendingTag = tag; return }
        pendingTag = -2
        unpin()
        focusTag = tag
        tagPanel.revealTag(tag)
        graph.revealTag(tag)
        goTo(graph.boxOfTag(tag))
    }

    // ---- links: the ones of the resource under the pointer, or of the pinned one, light up ----
    property bool allLinks: true                 // false: links only show on hover
    property string hoverKey: ""                 // the row (or card title) under the pointer
    property bool hoverChip: false               // ... on its link count
    property bool hoverSort: false               // ... on its sort button
    property var hoverRow: null                  // ... what it is (see rowAt)
    property int pinnedId: -1                    // the resource whose links are pinned
    property int foundId: -1                     // the resource just found with the search field
    property var litRows: ({})                   // everything a lit link ends at: key -> true
    property color litInk: Theme.text
    property string litLines: ""
    property string litHeads: ""
    property string litBelongs: ""
    property string restBelongs: ""
    property var restLines: ["", "", ""]
    readonly property real chipWidth: 36
    // where the sort button of a tag is, from the right: beside the count (and a card's chevron)
    function sortMargin(type) { return (type === "card" ? 40 : 15) + (focusStatus === "" ? 26 : 58) }
    onHoverKeyChanged: light()
    onPinnedIdChanged: light()
    function light() {
        const key = pinnedId >= 0 ? "r" + pinnedId
                  : hoverRow && hoverRow.type === "resource" ? hoverKey : ""
        const rows = {}
        let lines = "", heads = "", owned = ""
        if (key !== "") {
            for (const l of links) {
                if (l.a !== key && l.b !== key) continue
                rows[l.a] = rows[l.b] = true
                lines += l.line
                heads += l.heads
            }
            for (const l of belongs) {
                if (l.a !== key && l.b !== key) continue
                rows[l.a] = rows[l.b] = true
                owned += l.line
            }
            if (pinnedId >= 0) rows[key] = true
            const color = pinnedId >= 0 ? (nodeById[pinnedId] ? nodeById[pinnedId].color : -1)
                                        : hoverRow ? hoverRow.color : -1
            litInk = color < 0 ? Theme.text : Qt.lighter(Theme.areaColor(color), 1.15)
        }
        litRows = rows
        litLines = lines
        litHeads = heads
        litBelongs = owned
    }
    function pin(id) {
        if (pinnedId === id) { unpin(); return }
        const ids = [id].concat(graph.neighbours(id).map(n => n.id))
        focusTag = -2
        graph.reveal(ids)
        pinnedId = id
        goTo(graph.boxOf(ids))
    }
    function unpin() { pinnedId = -1 }
    function clearPicks() {
        unpin()
        focusTag = -2
        focusStatus = ""
    }

    // ---- moving the view ----
    function place(z, x, y, animated) {
        flight.stop()
        lookAway()                               // something else will be under the pointer
        if (!animated) { zoom = z; panX = x; panY = y; return }
        zoomTo.to = z; panXTo.to = x; panYTo.to = y
        flight.start()
    }
    // Show a part of the board {x, y, width, height}, centred, as large as fits (up to 100%).
    // What doesn't fit at a readable size shows from its top.
    function goTo(box) {
        if (box.x === undefined) return
        const margin = 50
        const z = Math.max(0.5, Math.min(1, (viewWidth - 2 * margin) / box.width, (viewHeight - margin) / box.height))
        const high = Math.min(box.height, viewHeight / z), wide = Math.min(box.width, viewWidth / z)
        moved = true
        place(z, viewCentre.x - (box.x + wide / 2) * z, viewCentre.y - (box.y + high / 2) * z, true)
    }
    function fit(animated) {
        moved = false
        if (width <= 0 || graph.boardWidth <= 0) return
        const margin = 40
        const z = Math.max(minZoom, Math.min(1, (viewWidth - 2 * margin) / graph.boardWidth,
                                             (viewHeight - 10) / graph.boardHeight))
        place(z, viewCentre.x - graph.boardWidth / 2 * z,
              viewTop + Math.max(0, Math.min(60, (viewHeight - graph.boardHeight * z) / 2)), animated)
    }
    function refit() { if (!moved) fit(false) }
    function goToResource(id) {
        if (!nodeById[id]) return
        clearPicks()
        graph.reveal([id])
        const box = graph.boxOf([id]), z = Math.max(zoom, 0.9)
        moved = true
        place(z, viewCentre.x - (box.x + box.width / 2) * z, viewCentre.y - (box.y + box.height / 2) * z, true)
        foundId = id
        foundTimer.restart()
    }
    function zoomAt(point, factor) {
        flight.stop()
        moved = true
        const next = Math.max(minZoom, Math.min(maxZoom, zoom * factor))
        const real = next / zoom
        panX = point.x - (point.x - panX) * real
        panY = point.y - (point.y - panY) * real
        zoom = next
    }
    function foldAll(fold) {
        unpin()
        graph.setAllOpen(!fold)
        fit(true)
    }
    ParallelAnimation {
        id: flight
        NumberAnimation { id: zoomTo; target: view; property: "zoom"; duration: 320; easing.type: Easing.OutCubic }
        NumberAnimation { id: panXTo; target: view; property: "panX"; duration: 320; easing.type: Easing.OutCubic }
        NumberAnimation { id: panYTo; target: view; property: "panY"; duration: 320; easing.type: Easing.OutCubic }
    }
    Timer { id: foundTimer; interval: 2600; onTriggered: view.foundId = -1 }

    // ---- the mouse ----
    function look(x, y) {
        const bx = (x - panX) / zoom, at = graph.rowAt(bx, (y - panY) / zoom)
        hoverChip = at.type === "resource" && at.count > 0
                    && bx > at.x + graph.rowWidth - 13 - chipWidth - 4
        const right = at.order ? at.x + at.width - sortMargin(at.type) : 0
        hoverSort = !!at.order && bx > right - 26 && bx < right + 2
        hoverRow = at.key !== undefined ? at : null
        hoverKey = at.key || ""
    }
    function lookAway() {
        hoverChip = false
        hoverSort = false
        hoverRow = null
        hoverKey = ""
    }
    function clicked(x, y) {
        takeKeys()
        look(x, y)
        const at = hoverRow
        if (!at) clearPicks()
        else if (at.type === "more") graph.toggleMore(at.id)
        else if (hoverSort) graph.cycleSort(at.id)
        else if (at.type !== "resource") graph.toggle(at.id)
        else if (hoverChip) pin(at.id)
        else controller.openResourceById(at.id)
        if (at && at.type !== "resource") look(x, y)      // (it is still there: the view stays)
    }
    function takeKeys() { forceActiveFocus() }
    Keys.onEscapePressed: clearPicks()

    // ---- keeping up with the workspace ----
    function refresh() { if (visible) graph.rebuild() }
    onVisibleChanged: refresh()
    Component.onCompleted: {
        graph.setAllOpen(false)                  // (what was unfolded on an earlier visit)
        if (graph.built) { readData(); readBoard() }
        graph.rebuild()
        Qt.callLater(shown)
    }
    function shown() {
        refit()
        if (!graph.built || width <= 0) return
        settled = true
        if (pendingTag > -2) showTag(pendingTag)
    }
    Connections {
        target: view.controller
        function onCurrentWorkspaceIdChanged() {
            view.clearPicks()
            view.settled = false
            view.moved = false
            view.graph.setAllOpen(false)
            view.graph.rebuild()
        }
        function onResourceStatusChanged() { view.refresh() }
        function onResourceViewChanged() { view.refresh() }      // added, edited, deleted
    }
    Connections {
        target: view.graph
        function onLaidOut() { view.readBoard() }
        function onChanged() {
            view.readData()
            if (view.pinnedId >= 0 && !view.nodeById[view.pinnedId]) view.unpin()
            if (view.focusTag >= 0 && !view.areaByTag[view.focusTag]) view.focusTag = -2
            view.light()
            view.refit()
            Qt.callLater(view.shown)
        }
    }

    // ------------------------------------------------------------------ the board
    Item {
        id: viewport
        anchors.fill: parent
        clip: true
        onWidthChanged: Qt.callLater(view.shown)
        onHeightChanged: Qt.callLater(view.refit)

        DragHandler {
            id: panning
            property real startX: 0
            property real startY: 0
            target: null
            acceptedButtons: Qt.LeftButton | Qt.MiddleButton | Qt.RightButton
            cursorShape: Qt.ClosedHandCursor
            onActiveChanged: if (active) {
                flight.stop()
                view.moved = true
                startX = view.panX
                startY = view.panY
            }
            onTranslationChanged: if (active) {
                view.panX = startX + translation.x
                view.panY = startY + translation.y
            }
        }
        WheelHandler {
            onWheel: (event) => view.zoomAt(point.position, Math.pow(1.0009, event.angleDelta.y))
        }
        TapHandler { onTapped: (eventPoint) => view.clicked(eventPoint.position.x, eventPoint.position.y) }
        TapHandler {
            acceptedButtons: Qt.RightButton
            onTapped: (eventPoint) => {
                const p = eventPoint.position
                view.look(p.x, p.y)
                if (view.hoverRow && view.hoverRow.type === "resource")
                    view.actions.showMenu(view.hoverRow.id, viewport, p.x, p.y)
            }
        }
        HoverHandler {
            id: pointer
            cursorShape: view.hoverKey !== "" ? Qt.PointingHandCursor : Qt.ArrowCursor
            onPointChanged: if (hovered && !panning.active) view.look(point.position.x, point.position.y)
            onHoveredChanged: if (!hovered) view.lookAway()
        }

        Item {
            id: board
            objectName: "graphBoard"
            x: view.panX
            y: view.panY
            scale: view.zoom
            transformOrigin: Item.TopLeft

            Shape {                              // every link, quietly, behind the cards
                id: restShape
                visible: view.allLinks
                preferredRendererType: Shape.CurveRenderer
                opacity: view.pinnedId >= 0 ? 0.15 : view.litLines + view.litBelongs !== "" ? 0.45 : 1
                Behavior on opacity { NumberAnimation { duration: 140 } }
                component Rest: ShapePath {
                    property int bucket
                    strokeColor: Qt.tint(Theme.window, Qt.alpha(Theme.text, [0.26, 0.32, 0.38][bucket]))
                    strokeWidth: [1.3, 2, 3][bucket] * view.lineScale
                    fillColor: "transparent"
                    capStyle: ShapePath.FlatCap
                    PathSvg { path: view.restLines[bucket] }
                }
                Rest { bucket: 0 }
                Rest { bucket: 1 }
                Rest { bucket: 2 }
                ShapePath {                      // flowcharts to the documents they belong to
                    strokeColor: Qt.tint(Theme.window, Qt.alpha(Theme.resourceColor("flowchart"), 0.7))
                    strokeWidth: 1.6 * view.lineScale
                    strokeStyle: ShapePath.DashLine
                    dashPattern: [4, 3]
                    fillColor: "transparent"
                    capStyle: ShapePath.FlatCap
                    PathSvg { path: view.restBelongs }
                }
            }
            Repeater {
                model: view.graph.cards
                GraphCard { page: view }
            }
            Shape {                              // where links end
                visible: view.allLinks
                preferredRendererType: Shape.CurveRenderer
                opacity: restShape.opacity
                ShapePath {
                    strokeWidth: -1
                    fillColor: Qt.tint(Theme.window, Qt.alpha(Theme.text, 0.5))
                    PathSvg { path: view.graph.ports }
                }
            }
            Shape {                              // the links that are lit: over the cards, under the text
                preferredRendererType: Shape.CurveRenderer
                ShapePath {
                    strokeColor: view.litInk
                    strokeWidth: 2 * view.lineScale
                    fillColor: "transparent"
                    capStyle: ShapePath.FlatCap
                    PathSvg { path: view.litLines }
                }
                ShapePath {
                    strokeColor: Qt.lighter(Theme.resourceColor("flowchart"), 1.2)
                    strokeWidth: 2 * view.lineScale
                    strokeStyle: ShapePath.DashLine
                    dashPattern: [4, 3]
                    fillColor: "transparent"
                    capStyle: ShapePath.FlatCap
                    PathSvg { path: view.litBelongs }
                }
                ShapePath {
                    strokeWidth: -1
                    fillColor: view.litInk
                    PathSvg { path: view.litHeads }
                }
            }
            Repeater {
                model: view.graph.rows
                GraphRow { page: view }
            }
        }

        // one tooltip for whichever resource is under the pointer, with all of its name: to the left
        // of it, so it hides neither the resource nor the ones below; on the right if there is no room
        AppToolTip {
            objectName: "graphTip"
            readonly property var row: view.hoverRow && view.hoverRow.type === "resource" ? view.hoverRow : null
            readonly property var node: row ? view.nodeById[row.id] : null
            // a flowchart's document, unless it is right above it
            readonly property var owner: node && !row.nested && node.attached >= 0 ? view.nodeById[node.attached] : null
            parent: viewport
            readonly property real leftEdge: row ? row.x * view.zoom + view.panX : 0
            x: leftEdge - width - 12 >= 8 ? leftEdge - width - 12
               : Math.min(viewport.width - width - 8, leftEdge + view.graph.rowWidth * view.zoom + 12)
            y: row ? Math.max(8, Math.min(viewport.height - height - 8,
                                          (row.y + row.height / 2) * view.zoom + view.panY - height / 2)) : 0
            text: !node ? "" : node.name + "\n" + (node.tags.length > 0 ? node.tags.join(", ") : "Untagged")
                          + (node.kind === "flowchart" ? "" : "  ·  " + view.statusLabel(node.status))
                          + (owner ? "\nFlowchart of " + owner.name : "")
            shown: !!node && !panning.active
        }
        AppToolTip {                             // above the sort button
            objectName: "sortTip"
            readonly property var row: view.hoverSort ? view.hoverRow : null
            parent: viewport
            x: row ? Math.max(8, Math.min(viewport.width - width - 8,
                         (row.x + row.width - view.sortMargin(row.type) - 12) * view.zoom + view.panX - width / 2)) : 0
            y: row ? Math.max(8, row.y * view.zoom + view.panY - height - 4) : 0
            text: !row ? "" : row.order === "name" ? "Sorted A to Z\nClick for newest first"
                  : row.order === "oldest" ? "Sorted by date added, oldest first\nClick for A to Z"
                                                   : "Sorted by date added, newest first\nClick for oldest first"
            shown: !!row && !panning.active
        }
    }

    // the pinned resource, and a way out
    Item {
        readonly property var node: view.pinnedId >= 0 ? view.nodeById[view.pinnedId] : null
        visible: !!node
        x: (view.width - width) / 2
        y: 18
        width: pinRow.implicitWidth + 24
        height: 38
        InputBlocker {}
        Surface { anchors.fill: parent; elevation: 2; radius: height / 2 }
        Row {
            id: pinRow
            anchors.centerIn: parent
            spacing: 9
            KindTile {
                anchors.verticalCenter: parent.verticalCenter
                width: 20
                height: 20
                kind: pinRow.parent.node ? pinRow.parent.node.kind : ""
                missing: !!pinRow.parent.node && pinRow.parent.node.missing
            }
            Text {
                anchors.verticalCenter: parent.verticalCenter
                width: Math.min(implicitWidth, 300)
                text: pinRow.parent.node ? pinRow.parent.node.name : ""
                textFormat: Text.PlainText
                elide: Text.ElideRight
                font.pixelSize: 13
                color: Theme.text
            }
            CapsLabel {
                anchors.verticalCenter: parent.verticalCenter
                readonly property int count: pinRow.parent.node ? pinRow.parent.node.degree : 0
                text: count + (count === 1 ? " link" : " links")
            }
            IconButton {
                id: unpinButton
                anchors.verticalCenter: parent.verticalCenter
                compact: true
                implicitHeight: 26
                implicitWidth: 26
                iconSize: 13
                iconSource: Theme.iconClose
                onClicked: view.unpin()
                AppToolTip { text: "Show everything (Esc)"; shown: unpinButton.hovered }
            }
        }
    }

    // nothing to draw
    Column {
        visible: view.graph.built && !view.graph.loading && view.nodes.length === 0
        anchors.centerIn: parent
        spacing: 8
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: "No resources yet"
            font.family: Theme.serifFont
            font.pixelSize: 26
            color: Theme.textMuted
        }
        CapsLabel {
            anchors.horizontalCenter: parent.horizontalCenter
            text: "Add some in the library: they show up here, by tag"
            color: Theme.textFaint
        }
    }

    GraphTagPanel {
        id: tagPanel
        page: view
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: 16
        maxHeight: view.height - 32 - 60
        onFoldedChanged: Qt.callLater(view.refit)
    }
    GraphDock {
        objectName: "graphDock"
        page: view
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 18
    }

    // ------------------------------------------------------------------ building a big graph takes a moment
    Item {
        anchors.fill: parent
        visible: view.graph.loading
        InputBlocker {}                              // nothing to click while it builds
        Rectangle { anchors.fill: parent; color: Qt.alpha(Theme.window, 0.6) }
        Column {
            anchors.centerIn: parent
            spacing: 12
            BusyIndicator {
                anchors.horizontalCenter: parent.horizontalCenter
                running: parent.visible
                palette.dark: Theme.textMuted
            }
            CapsLabel {
                anchors.horizontalCenter: parent.horizontalCenter
                text: "Building the graph..."
            }
        }
    }
}
