import QtQuick
import QtQuick.Controls
import QtQuick.Shapes
import DailyTodo.Style
import DailyTodo.Controls

// A flowchart resource in its own tab: nodes (a title, and a description that shows on hover) joined
// by arrows, and free-floating notes (always shown in full, on a lighter card), on a dotted grid.
// The chart lives in its .canvas file (JSON Canvas, see core/flowchart.py); every change is written
// back to it a moment later. There is no separate view mode: it can always be edited.
//
// This file holds the chart itself (the model, every change to it, undo, the geometry of the arrows)
// and puts the parts together:
//   FlowNode          a card, its handles, and typing in it
//   FlowArrow         a connection: an arrow, or the bracket line to a list item
//   FlowSection       a titled rectangle behind the nodes that belong together
//   FlowSelectionBar  what can be done to the selection, floating over it (and the menus below)
//   FlowDetails       a node's description: shown on hover, or written
//   FlowDock          the toolbar at the bottom, with a list of the mouse gestures and keys
//
// Arrows stay where they were put: an arrow keeps the two sides it was drawn between (fromSide /
// toSide, saved in the file) however its nodes move, until its end is dragged elsewhere or
// "Straighten arrows" picks the sides that face each other again.
//
// There are two kinds of arrow (FlowKindSwitch): a sequence ("first x, then y") and a relation ("x
// belongs to y").
//
// An arrow can also be shown as a list item: its end then sits in a list under its start, stacked
// and joined by a bracket line (like the cases of a switch), laid out by itself.
Item {
    id: view

    required property var controller
    required property var actions            // the resource menu and dialogs (ResourceActions)

    // Set by the tab that hosts this page.
    property string title
    property string uri
    property int resourceId: -1
    property int startPage: 0
    function goToPage(page) {}               // the tab interface (a PDF's tab goes to a page)
    function openBox(kind, opts) {}
    // A node picked in the search: select it and bring it to the middle. One that is folded away
    // stays folded (that is part of the chart): the node it is folded under is shown.
    property string nodeToShow: ""           // asked for before the chart was loaded
    function reveal(place) {
        nodeToShow = place.nodeId || ""
        if (loaded) Qt.callLater(showWanted)
    }
    function showWanted() {
        let id = nodeToShow
        nodeToShow = ""
        for (let i = 0; i < 100 && hidden[id]; i++) {
            const e = edges.find(e => e.to === id)
            if (!e) break
            id = e.from
        }
        const n = id !== "" ? nodeOf(id) : null
        if (!n) return
        selectNode(id)
        const z = Math.max(0.7, Math.min(1.2, zoom))
        moveTo(z, viewCentre.x - (n.nx + n.nw / 2) * z, viewCentre.y - (n.ny + n.nh / 2) * z, true)
    }

    onResourceIdChanged: if (resourceId >= 0) Qt.callLater(load)
    Component.onDestruction: save()

    // ---- the chart ----
    // nid, title, body, nx, ny, nw, nh (world units), tint (a colour key), docPage (0: none),
    // note (a free-floating note), collapsed (what its arrows lead to is hidden)
    ListModel { id: nodeModel }
    property var edges: []                   // { id, from, to, fromSide, toSide, label, fromArrow, toArrow, color, list, kind }
    property var indexById: ({})
    ListModel { id: sectionModel }            // sid, title, sx, sy, sw, sh (world units), tint
    property int revision: 0                 // bumped on every change: bindings on positions re-read
    property bool rebuilding: false          // the model is being filled: no layout yet
    property bool loaded: false
    property string loadError: ""
    property bool dirty: false
    readonly property int nodeCount: nodeModel.count

    // The selected nodes: id -> true. selectedNode is the one when exactly one is selected.
    property var selection: ({})
    readonly property int selectionCount: Object.keys(selection).length
    property string selectedNode: ""
    property string selectedEdge: ""
    property var sectionSelection: ({})      // the selected sections: id -> true
    readonly property int sectionCount: Object.keys(sectionSelection).length
    readonly property int itemCount: selectionCount + sectionCount
    property string selectedSection: ""      // when it is all that is selected
    property var hidden: ({})                // the nodes folded away under a collapsed one: id -> true
    property string hiddenKey: "{}"
    property string hoverNode: ""
    property string hoverEdge: ""
    readonly property bool panning: buttonPan.active || shiftPan.active
    property bool dragging: false            // nodes are being moved or resized

    // ---- the document it is attached to ----
    property int attachedTo: -1
    property string attachedName: ""
    property string attachedKind: ""
    function refreshAttachment() {
        const info = controller.resourceInfo(resourceId)
        attachedTo = info.attachedTo !== undefined ? info.attachedTo : -1
        const doc = attachedTo >= 0 ? controller.resourceInfo(attachedTo) : ({})
        attachedName = doc.name || ""
        attachedKind = doc.kind || ""
    }
    function openPage(page) { controller.openResourceAtPage(attachedTo, page) }
    Connections {
        target: view.controller
        function onAttachmentsChanged() { view.refreshAttachment() }
        function onResourceViewChanged() { if (view.resourceId >= 0) view.refreshAttachment() }
    }

    // ---- loading and saving ----
    function load() {
        const r = controller.loadFlowchart(resourceId)
        refreshAttachment()
        if (!r.ok) { loadError = r.error; loaded = false; return }
        loadError = ""
        apply(r)
        if (!loaded) {
            loaded = true
            Qt.callLater(fit, false)
            if (nodeToShow !== "") Qt.callLater(showWanted)
        }
        if (visible) forceActiveFocus()          // the keys work right away
    }
    // The file may have been changed elsewhere (by hand, or an AI): read it again when the tab is
    // shown, unless there is something of ours still to write.
    onVisibleChanged: {
        if (!visible) { stopTyping(); save() }
        else if (resourceId >= 0 && loaded && !dirty) load()
    }

    function snapshot() {
        const nodes = []
        for (let i = 0; i < nodeModel.count; i++) {
            const n = nodeModel.get(i)
            nodes.push({ id: n.nid, title: n.title, body: n.body, x: n.nx, y: n.ny, width: n.nw,
                         height: n.nh, color: n.tint, page: n.docPage, note: n.note,
                         collapsed: n.collapsed })
        }
        const sections = []
        for (let i = 0; i < sectionModel.count; i++) {
            const s = sectionModel.get(i)
            sections.push({ id: s.sid, title: s.title, x: s.sx, y: s.sy, width: s.sw, height: s.sh, color: s.tint })
        }
        return { nodes: nodes, edges: edges.map(e => Object.assign({}, e)), sections: sections }
    }
    function apply(data) {
        editingNode = ""
        freshNode = ""
        editingSection = ""
        closeDetails()
        labelEdge = ""
        rebuilding = true
        nodeModel.clear()
        for (const n of data.nodes)
            nodeModel.append({ nid: n.id, title: n.title, body: n.body || "", nx: n.x, ny: n.y,
                               nw: n.width, nh: n.height, tint: n.color || "", docPage: n.page || 0,
                               note: n.note === true, collapsed: n.collapsed === true })
        reindex()
        sectionModel.clear()
        for (const s of data.sections || [])
            sectionModel.append({ sid: s.id, title: s.title || "", sx: s.x, sy: s.y, sw: s.width, sh: s.height,
                                  tint: s.color || "" })
        rebuilding = false
        edges = data.edges.map(e => ({ id: e.id, from: e.from, to: e.to, fromSide: e.fromSide || "",
                                       toSide: e.toSide || "", label: e.label || "",
                                       fromArrow: e.fromArrow === true, toArrow: e.toArrow !== false,
                                       color: e.color || "", list: e.list === true, kind: e.kind || "" }))
        if (!edges.some(e => e.id === selectedEdge)) selectedEdge = ""
        touched()
        // an arrow without sides (written by an AI, or an older chart) gets the ones that face now
        edges = edges.map(e => isListEdge(e) ? e : withSides(e))
        setSelection(Object.keys(selection), Object.keys(sectionSelection))   // what is gone (or folded away) drops out
    }
    function reindex() {
        const map = {}
        for (let i = 0; i < nodeModel.count; i++) map[nodeModel.get(i).nid] = i
        indexById = map
    }
    function nodeOf(id) {
        const i = indexById[id]
        return i === undefined || i >= nodeModel.count ? null : nodeModel.get(i) || null
    }
    function edgeOf(id) { return edges.find(e => e.id === id) || null }

    // something moved or changed: lay out and redraw (no save)
    function touched() {
        if (rebuilding) return
        recomputeHidden()
        layoutLists()
        revision++
    }
    // the chart changed: redraw, and write it a moment later
    function changed() {
        dirty = true
        saveTimer.restart()
        touched()
    }
    function save() {
        saveTimer.stop()
        if (!dirty || resourceId < 0) return
        dirty = false
        const data = snapshot()
        const blank = freshNode !== "" ? nodeOf(freshNode) : null
        if (blank && isBlank(blank)) {               // a new node nothing was typed in yet
            data.nodes = data.nodes.filter(n => n.id !== freshNode)
            data.edges = data.edges.filter(e => e.from !== freshNode && e.to !== freshNode)
        }
        controller.saveFlowchart(resourceId, data)
    }
    Timer { id: saveTimer; interval: 600; onTriggered: view.save() }
    // a card's text needs more (or less) room
    function setHeight(index, height) {
        nodeModel.setProperty(index, "nh", height)
        touched()
    }

    // ---- undo / redo: whole snapshots, the chart is small ----
    property var undoStack: []
    property var redoStack: []
    property int historyRevision: 0
    function checkpoint() {
        undoStack.push(JSON.stringify(snapshot()))
        if (undoStack.length > 100) undoStack.shift()
        redoStack = []
        historyRevision++
    }
    function undo() {
        stopTyping()
        if (undoStack.length === 0) return
        redoStack.push(JSON.stringify(snapshot()))
        apply(JSON.parse(undoStack.pop()))
        historyRevision++
        changed()
    }
    function redo() {
        stopTyping()
        if (redoStack.length === 0) return
        undoStack.push(JSON.stringify(snapshot()))
        apply(JSON.parse(redoStack.pop()))
        historyRevision++
        changed()
    }

    // ---- folding: a collapsed node hides what its arrows lead to, and on down ----
    function childrenOf(id) { return edges.filter(e => e.from === id).map(e => e.to) }
    function descendants(id) {
        const seen = {}
        const stack = childrenOf(id)
        while (stack.length > 0) {
            const c = stack.pop()
            if (seen[c] || c === id) continue
            seen[c] = true
            for (const next of childrenOf(c)) stack.push(next)
        }
        return Object.keys(seen)
    }
    function recomputeHidden() {
        const h = {}
        for (let i = 0; i < nodeModel.count; i++) {
            const n = nodeModel.get(i)
            if (n.collapsed) for (const d of descendants(n.nid)) h[d] = true
        }
        const key = JSON.stringify(h)
        if (key !== hiddenKey) { hiddenKey = key; hidden = h }
    }
    function toggleCollapsed(id) {
        const n = nodeOf(id)
        if (!n) return
        stopTyping()
        checkpoint()
        setNode(id, "collapsed", !n.collapsed)
        setSelection(Object.keys(selection))
    }
    // Show one level more: unfold the node, and fold each of its children that has children itself.
    function showNextLevel(id) {
        checkpoint()
        nodeModel.setProperty(indexById[id], "collapsed", false)
        for (const c of childrenOf(id)) {
            const i = indexById[c]
            if (i !== undefined && childrenOf(c).length > 0) nodeModel.setProperty(i, "collapsed", true)
        }
        changed()
        setSelection(Object.keys(selection))
    }
    // unfold everything under a node, all the way down
    function showAllBelow(id) {
        checkpoint()
        for (const d of [id].concat(descendants(id))) nodeModel.setProperty(indexById[d], "collapsed", false)
        changed()
    }

    // ---- lists: the ends of "list" edges stacked under their start instead of joined by arrows ----
    readonly property real listLine: 18      // where the bracket line runs, from the parent's left
    readonly property real listIndent: 40    // where the items start
    readonly property real listGap: 12       // between two items
    readonly property real addRowHeight: 32  // the room kept under a list for "Add item"
    property var memberOf: ({})              // a list item's id -> its list's node (one list per item)
    property string memberKey: "{}"
    property var listBottoms: ({})           // a list's node -> where its next item would go (y)
    property string reordering: ""           // the list item being dragged (its place is not laid out)
    property string dropList: ""             // the list the dragged node would be added to

    function isListEdge(e) { return e.list && memberOf[e.to] === e.from }
    function listItems(pid) {
        return edges.filter(e => e.from === pid && isListEdge(e) && !hidden[e.to]).map(e => e.to)
    }
    function layoutLists() {
        const m = {}
        for (const e of edges) {
            if (e.list && e.from !== e.to && m[e.to] === undefined && indexById[e.from] !== undefined
                    && indexById[e.to] !== undefined)
                m[e.to] = e.from
        }
        const key = JSON.stringify(m)
        if (key !== memberKey) { memberKey = key; memberOf = m }
        const done = {}, bottoms = {}
        const parents = Object.keys(m).map(c => m[c])
        for (const pid of parents) if (m[pid] === undefined) placeList(pid, done, bottoms)   // top lists first
        if (reordering !== "") placeList(reordering, done, bottoms)
        for (const pid of parents) placeList(pid, done, bottoms)                             // (a loop of lists)
        listBottoms = bottoms
    }
    // Put a node's list items under it, each with its own list under it in turn. Returns the
    // bottom of the node and everything stacked under it.
    function placeList(pid, done, bottoms) {
        const p = nodeOf(pid)
        if (!p) return 0
        const bottom = p.ny + p.nh
        if (done[pid]) return bottom
        done[pid] = true
        const items = listItems(pid)
        if (items.length === 0) return bottom
        const left = p.nx + listIndent
        let y = bottom + listGap
        for (const id of items) {
            const i = indexById[id]
            if (id !== reordering) {             // the one being dragged follows the pointer
                if (nodeModel.get(i).nx !== left) nodeModel.setProperty(i, "nx", left)
                if (nodeModel.get(i).ny !== y) nodeModel.setProperty(i, "ny", y)
            }
            y += placeList(id, done, bottoms) - nodeModel.get(i).ny + listGap
        }
        bottoms[pid] = y - listGap / 2
        return y + addRowHeight - listGap
    }
    // The list item being dragged goes where its middle is among the others.
    function reorderDragged() {
        const id = reordering, pid = memberOf[id], me = nodeOf(id)
        if (pid === undefined || !me) return
        const inList = e => e.from === pid && isListEdge(e)
        const now = edges.filter(inList)
        const others = now.filter(e => e.to !== id)
        const middle = me.ny + me.nh / 2
        let at = others.length
        for (let k = 0; k < others.length; k++) {
            const o = nodeOf(others[k].to)
            if (o && middle < o.ny + o.nh / 2) { at = k; break }
        }
        if (now.findIndex(e => e.to === id) === at) return
        const order = others.slice(0, at).concat(now.filter(e => e.to === id), others.slice(at))
        let k = 0
        edges = edges.map(e => inList(e) ? order[k++] : e)   // the same places, in the new order
    }
    // Items that leave their list go to the right of its node, one under the other.
    function placeBeside(pid, ids) {
        const p = nodeOf(pid)
        let y = p.ny
        for (const id of ids) {
            const n = nodeOf(id)
            const spot = freeSpot(p.nx + p.nw + 90, y, n.nw, n.nh, 0, n.nh + 24, [id])
            nodeModel.setProperty(indexById[id], "nx", spot.x)
            nodeModel.setProperty(indexById[id], "ny", spot.y)
            y = spot.y + n.nh + 24
        }
    }
    function setEdgesList(ids, on) {
        const change = edges.filter(e => ids.indexOf(e.id) >= 0 && e.list !== on)
        if (change.length === 0) return
        stopTyping()
        checkpoint()
        const out = on ? [] : change.filter(isListEdge).map(e => e.to)
        const pid = change[0].from
        edges = edges.map(e => change.indexOf(e) < 0 ? e
            : Object.assign({}, e, { list: on, fromSide: on ? "" : "right", toSide: on ? "" : "left" }))
        touched()
        placeBeside(pid, out)
        changed()
    }
    function setEdgeList(id, on) { setEdgesList([id], on) }
    // all the edges out of a node: list items, or arrows
    function setChildrenList(id, on) { setEdgesList(edges.filter(e => e.from === id).map(e => e.id), on) }

    // ---- adding ----
    readonly property real newWidth: 220
    readonly property real newHeight: 48
    readonly property real noteWidth: 240
    function newId(prefix) {
        let id
        do { id = prefix + Math.random().toString(36).slice(2, 8) }
        while (indexById[id] !== undefined || edges.some(e => e.id === id) || sectionOf(id))
        return id
    }
    function overlaps(x, y, w, h, except) {
        const pad = 10
        for (let i = 0; i < nodeModel.count; i++) {
            const n = nodeModel.get(i)
            if (hidden[n.nid] || (except && except.indexOf(n.nid) >= 0)) continue
            if (x < n.nx + n.nw + pad && x + w + pad > n.nx && y < n.ny + n.nh + pad && y + h + pad > n.ny) return true
        }
        return false
    }
    // The first free place at or next to a point, trying in steps to one side and the other.
    function freeSpot(x, y, w, h, stepX, stepY, except) {
        for (let k = 0; k < 60; k++) {
            const off = k % 2 === 1 ? (k + 1) / 2 : -k / 2
            if (!overlaps(x + off * stepX, y + off * stepY, w, h, except))
                return { x: x + off * stepX, y: y + off * stepY }
        }
        return { x: x, y: y }
    }
    // Everything that adds a node ends up here: make it (joined to `from`, unless that is ""), and
    // start typing in it. `edge` says how it is joined; `after`: the edge it comes after.
    function insertNode(x, y, asNote, from, edge, after) {
        checkpoint()
        const id = newId("n")
        if (from !== "" && nodeOf(from).collapsed) nodeModel.setProperty(indexById[from], "collapsed", false)
        rebuilding = true
        nodeModel.append({ nid: id, title: "", body: "", nx: Math.round(x), ny: Math.round(y),
                           nw: asNote ? noteWidth : newWidth, nh: newHeight, tint: "", docPage: 0,
                           note: asNote, collapsed: false })
        reindex()
        rebuilding = false
        if (from !== "") {
            const e = Object.assign({ id: newId("e"), from: from, to: id, fromSide: "", toSide: "", label: "",
                                      fromArrow: false, toArrow: true, color: "", list: false, kind: arrowKind }, edge)
            const at = after ? edges.findIndex(o => o.id === after) + 1 : edges.length
            edges = edges.slice(0, at).concat([e], edges.slice(at))
        }
        changed()
        editNode(id)
        freshNode = id
        freshFrom = from
        return id
    }
    function addNodeAt(wx, wy, asNote) {
        stopTyping()
        insertNode(wx - (asNote ? noteWidth : newWidth) / 2, wy - newHeight / 2, asNote === true, "")
    }
    function addInView(asNote) {
        stopTyping()
        const c = toWorld(viewCentre.x, viewCentre.y)
        const w = asNote ? noteWidth : newWidth
        const spot = freeSpot(c.x - w / 2, c.y - newHeight / 2, w, newHeight, 0, newHeight + 24)
        insertNode(spot.x, spot.y, asNote, "")
    }
    // a new node next to another one, joined by an arrow out of that side
    function addConnected(from, side) {
        stopTyping()
        const n = nodeOf(from)
        if (!n) return
        const o = outward(side), gap = 110, w = newWidth, h = newHeight
        const x = n.nx + n.nw / 2 - w / 2 + o.x * (n.nw / 2 + gap + w / 2)
        const y = n.ny + n.nh / 2 - h / 2 + o.y * (n.nh / 2 + gap + h / 2)
        const spot = o.x !== 0 ? freeSpot(x, y, w, h, 0, h + 24) : freeSpot(x, y, w, h, w + 30, 0)
        insertNode(spot.x, spot.y, false, from, { fromSide: side, toSide: opposite(side) })
    }
    // a new item in a node's list (which starts one, if need be): at the end, or after another item
    function addListItem(pid, afterId) {
        stopTyping()
        const p = nodeOf(pid)
        if (!p || p.note) return
        const after = afterId ? edges.find(e => e.from === pid && e.to === afterId) : null
        insertNode(p.nx + listIndent, p.ny + p.nh + listGap, false, pid, { list: true, kind: "" }, after ? after.id : "")
    }
    // Tab: the way its other children are joined
    function addChild(id) {
        const out = edges.filter(e => e.from === id)
        if (out.length > 0 && out.every(isListEdge)) { addListItem(id); return }
        const last = out.filter(e => !isListEdge(e)).pop()
        addConnected(id, last && last.fromSide ? last.fromSide : "right")
    }

    // ---- sections: titled rectangles behind the nodes. What is on one is in it; nothing else says so. ----
    readonly property real sectionPad: 24
    readonly property real sectionTitleHeight: 36
    property bool drawingSection: false      // the next drag on the page draws one
    property string editingSection: ""       // the one whose title is being typed
    property bool freshSection: false        // ... which was only just made
    function sectionIndex(id) {
        for (let i = 0; i < sectionModel.count; i++) if (sectionModel.get(i).sid === id) return i
        return -1
    }
    function sectionOf(id) {
        const i = id === "" ? -1 : sectionIndex(id)
        return i < 0 ? null : sectionModel.get(i)
    }
    function setSection(id, values) {
        const i = sectionIndex(id)
        if (i >= 0) sectionModel.set(i, values)
    }
    // the nodes whose middle is on a section, and the sections that are wholly on it
    function contentsOf(id) {
        const s = sectionOf(id), nodes = [], sections = []
        if (!s) return { nodes: nodes, sections: sections }
        for (let i = 0; i < nodeModel.count; i++) {
            const n = nodeModel.get(i), x = n.nx + n.nw / 2, y = n.ny + n.nh / 2
            if (x >= s.sx && x <= s.sx + s.sw && y >= s.sy && y <= s.sy + s.sh) nodes.push(n.nid)
        }
        for (let i = 0; i < sectionModel.count; i++) {
            const o = sectionModel.get(i)
            if (o.sid !== id && o.sw * o.sh < s.sw * s.sh && o.sx >= s.sx && o.sy >= s.sy
                    && o.sx + o.sw <= s.sx + s.sw && o.sy + o.sh <= s.sy + s.sh) sections.push(o.sid)
        }
        return { nodes: nodes, sections: sections }
    }
    // everything selected, with what is in the selected sections
    function selectedItems() {
        const nodes = Object.assign({}, selection), sections = Object.assign({}, sectionSelection)
        for (const id in sectionSelection) {
            const inside = contentsOf(id)
            for (const n of inside.nodes) nodes[n] = true
            for (const s of inside.sections) sections[s] = true
        }
        return { nodes: Object.keys(nodes), sections: Object.keys(sections) }
    }
    // the rectangle a section needs to go around these nodes and all of their lists, or null
    function rectAround(ids) {
        let r = null
        const seen = {}, stack = ids.slice()
        while (stack.length > 0) {
            const id = stack.pop(), n = nodeOf(id)
            if (seen[id] || !n) continue
            seen[id] = true
            if (hidden[id]) continue
            for (const item of listItems(id)) stack.push(item)
            r = !r ? { x0: n.nx, y0: n.ny, x1: n.nx + n.nw, y1: n.ny + n.nh }
                   : { x0: Math.min(r.x0, n.nx), y0: Math.min(r.y0, n.ny),
                       x1: Math.max(r.x1, n.nx + n.nw), y1: Math.max(r.y1, n.ny + n.nh) }
        }
        if (!r) return null
        const x = r.x0 - sectionPad, y = r.y0 - sectionPad - sectionTitleHeight
        return { sx: x, sy: y, sw: r.x1 + sectionPad - x, sh: r.y1 + sectionPad - y }
    }
    function insertSection(x, y, w, h) {
        checkpoint()
        const id = newId("s")
        sectionModel.append({ sid: id, title: "", sx: Math.round(x), sy: Math.round(y),
                              sw: Math.round(Math.max(120, w)), sh: Math.round(Math.max(80, h)), tint: "" })
        changed()
        editSection(id)
        freshSection = true
    }
    // Section: around the selected nodes when there are some, else the next drag draws one.
    function toggleDrawSection() {
        stopTyping()
        if (!drawingSection && selectionCount > 0) { addSectionAround(); return }
        clearSelection()
        drawingSection = !drawingSection
        forceActiveFocus()
    }
    function addSectionAround() {
        stopTyping()
        const r = rectAround(Object.keys(selection))
        if (r) insertSection(r.sx, r.sy, r.sw, r.sh)
    }
    function fitSection(id) {
        const r = rectAround(contentsOf(id).nodes)
        if (!r) return
        checkpoint()
        setSection(id, r)
        changed()
    }
    function editSection(id) {
        stopTyping()
        if (!sectionOf(id)) return
        setSelection([], [id])
        typedYet = false
        freshSection = false
        editingSection = id
    }
    function typedSection(id, text) {
        if (!typedYet && !freshSection) checkpoint()         // (a new one: making it was the step)
        typedYet = true
        setSection(id, { title: text })
        changed()
    }

    // ---- typing: in a card (FlowNode has the editor), a description, an arrow's label ----
    property string editingNode: ""          // the node being typed in
    property string freshNode: ""            // ... when it was only just made: left empty, it goes again
    property string freshFrom: ""
    property bool typedYet: false
    property string labelEdge: ""            // the arrow whose label is being typed
    readonly property bool typing: editingNode !== "" || editingSection !== "" || renaming || labelEdge !== "" || details.editing
    function isBlank(n) { return n.title.trim() === "" && n.body.trim() === "" }
    function editNode(id) {
        stopTyping()
        if (!nodeOf(id)) return
        selectNode(id)
        typedYet = false
        editingNode = id
        ensureVisible(id)
    }
    // a note is one text, whose first line is its title when it is a heading (as in the file)
    function editText(id) {
        const n = nodeOf(id)
        return !n.note ? n.title : n.title !== "" ? "# " + n.title + "\n\n" + n.body : n.body
    }
    function typed(id, text) {
        const n = nodeOf(id)
        if (!n) return
        if (!typedYet && id !== freshNode) checkpoint()      // (a new node: making it was the step)
        typedYet = true
        if (!n.note) { setNode(id, "title", text.replace(/\s*\n\s*/g, " ")); return }
        const heading = /^\s*#+[ \t]*([^\n]*)\n?/.exec(text)
        nodeModel.setProperty(indexById[id], "title", heading ? heading[1].trim() : "")
        setNode(id, "body", (heading ? text.slice(heading[0].length) : text).trim())
    }
    function finishEditing() {
        editingSection = ""
        const id = editingNode
        if (id === "") return
        const fresh = freshNode === id, from = freshFrom
        editingNode = ""
        freshNode = ""
        const n = nodeOf(id)
        if (!n || !isBlank(n) || !(fresh || n.note)) return
        removeNodes([id], false)
        if (fresh) { undoStack.pop(); historyRevision++ }    // as if it had never been made
        if (fresh && nodeOf(from)) selectNode(from)
    }
    function stopTyping() {
        finishEditing()
        closeDetails()
        labelEdge = ""
        if (renaming) nameField.finish()
    }
    // the keyboard comes back to the chart
    function takeKeys() {
        stopTyping()
        forceActiveFocus()
    }
    // a key in a card's editor; true: done with it
    function editorKey(id, event) {
        const n = nodeOf(id)
        if (!n) return false
        const control = event.modifiers & Qt.ControlModifier
        switch (event.key) {
        case Qt.Key_Escape:
            takeKeys()
            return true
        case Qt.Key_Return:
        case Qt.Key_Enter: {
            if (n.note && !control) return false             // a new line
            // adding items to a list: Enter goes on to the next one, and stops at an empty one
            const next = !control && freshNode === id && memberOf[id] !== undefined && !isBlank(n)
            const pid = memberOf[id]
            takeKeys()
            if (next) addListItem(pid, id)
            else if (control && !n.note && nodeOf(id)) openDetails(id)
            return true
        }
        case Qt.Key_Tab:
            if (n.note || isBlank(n)) return true
            takeKeys()
            addChild(id)
            return true
        case Qt.Key_Backtab:
            return true
        }
        return false
    }
    function openDetails(id) {
        stopTyping()
        selectNode(id)
        ensureVisible(id)
        details.open(id)
    }
    function closeDetails() {
        if (!details.editing) return
        details.close()
        forceActiveFocus()
    }
    function editLabel(id) {
        const e = edgeOf(id)
        stopTyping()
        if (!e || isListEdge(e)) return
        selectEdge(id)
        labelEdge = id
        labelField.begin(e.label)
    }

    // ---- changing the chart ----
    function setNode(id, role, value) {
        const i = indexById[id]
        if (i === undefined) return
        nodeModel.setProperty(i, role, value)
        changed()
    }
    function setColor(color) {
        checkpoint()
        for (const id in selection) nodeModel.setProperty(indexById[id], "tint", color)
        for (const id in sectionSelection) setSection(id, { tint: color })
        changed()
    }
    function removeNodes(ids, undoable) {
        const gone = {}
        for (const id of ids) if (indexById[id] !== undefined) gone[id] = true
        const indexes = Object.keys(gone).map(id => indexById[id]).sort((a, b) => b - a)
        if (indexes.length === 0) return
        if (undoable !== false) checkpoint()
        rebuilding = true
        edges = edges.filter(e => !gone[e.from] && !gone[e.to])
        for (const i of indexes) nodeModel.remove(i)
        reindex()
        rebuilding = false
        if (gone[hoverNode]) hoverNode = ""
        changed()
        setSelection([])
    }
    function removeSelected() {
        stopTyping()
        if (itemCount > 0) removeItems(Object.keys(selection), Object.keys(sectionSelection))
        else if (selectedEdge !== "") removeEdge(selectedEdge)
    }
    // (a section goes on its own: the nodes on it stay)
    function removeItems(nodes, sections) {
        checkpoint()
        for (const id of sections) sectionModel.remove(sectionIndex(id))
        setSelection([])
        removeNodes(nodes, false)
        changed()
    }
    function duplicateSelected() {
        stopTyping()
        const items = selectedItems(), ids = items.nodes
        if (ids.length + items.sections.length === 0) return
        checkpoint()
        const copyOf = {}, sections = []
        for (const id of items.sections) {
            const s = sectionOf(id), copy = newId("s")
            sectionModel.append({ sid: copy, title: s.title, sx: s.sx + 28, sy: s.sy + 28, sw: s.sw, sh: s.sh, tint: s.tint })
            sections.push(copy)
        }
        rebuilding = true
        for (const id of ids) {
            const n = nodeOf(id)
            copyOf[id] = newId("n")
            nodeModel.append({ nid: copyOf[id], title: n.title, body: n.body, nx: n.nx + 28, ny: n.ny + 28,
                               nw: n.nw, nh: n.nh, tint: n.tint, docPage: n.docPage, note: n.note, collapsed: false })
            reindex()
        }
        rebuilding = false
        edges = edges.concat(edges.filter(e => copyOf[e.from] && copyOf[e.to]).map(e =>
            Object.assign({}, e, { id: newId("e"), from: copyOf[e.from], to: copyOf[e.to] })))
        changed()
        setSelection(ids.map(id => copyOf[id]), sections)
    }
    // Put the tops ("ny") or left sides ("nx") of the selected nodes on one line.
    function alignSelection(role) {
        const ids = Object.keys(selection)
        checkpoint()
        const at = Math.min(...ids.map(id => nodeOf(id)[role]))
        for (const id of ids) nodeModel.setProperty(indexById[id], role, at)
        changed()
    }
    function nudge(dx, dy) {
        checkpoint()
        const items = selectedItems()
        for (const id of items.nodes) {
            const n = nodeOf(id)
            nodeModel.setProperty(indexById[id], "nx", n.nx + dx)
            nodeModel.setProperty(indexById[id], "ny", n.ny + dy)
        }
        for (const id of items.sections) {
            const s = sectionOf(id)
            setSection(id, { sx: s.sx + dx, sy: s.sy + dy })
        }
        changed()
    }
    function updateEdge(id, values) {
        edges = edges.map(e => e.id === id ? Object.assign({}, e, values) : e)
        changed()
    }
    property string arrowKind: ""            // of new arrows: "" (a sequence) or "relation"
    function isRelation(e) { return e.kind === "relation" && !isListEdge(e) }
    function setKind(id, kind) {
        const e = edgeOf(id)
        if (!e || e.kind === kind) return
        checkpoint()
        updateEdge(id, { kind: kind })
    }
    function reverseEdge(id) {
        const e = edgeOf(id)
        if (!e) return
        stopTyping()
        checkpoint()
        updateEdge(id, { from: e.to, to: e.from, fromSide: e.toSide, toSide: e.fromSide })
    }
    function removeEdge(id) {
        checkpoint()
        edges = edges.filter(e => e.id !== id)
        selectedEdge = ""
        changed()
    }
    // let the arrows of these nodes leave and enter on the sides that face each other
    function straighten(ids) {
        checkpoint()
        edges = edges.map(e => isListEdge(e) || (ids.indexOf(e.from) < 0 && ids.indexOf(e.to) < 0) ? e
                             : withSides(Object.assign({}, e, { fromSide: "", toSide: "" })))
        changed()
    }

    // ---- selecting ----
    // Select these nodes and sections (and no arrow). Ids that are gone or folded away are left out.
    function setSelection(ids, sectionIds) {
        const map = {}
        for (const id of ids) if (indexById[id] !== undefined && !hidden[id]) map[id] = true
        const keys = Object.keys(map)
        selection = map
        const sections = {}
        for (const id of sectionIds || []) if (sectionOf(id)) sections[id] = true
        const sectionKeys = Object.keys(sections)
        sectionSelection = sections
        selectedNode = keys.length === 1 && sectionKeys.length === 0 ? keys[0] : ""
        selectedSection = sectionKeys.length === 1 && keys.length === 0 ? sectionKeys[0] : ""
        if (keys.length + sectionKeys.length > 0) selectedEdge = ""
    }
    function selectNode(id) { setSelection([id]) }
    function toggleSelected(id) {
        const keys = Object.keys(selection)
        const at = keys.indexOf(id)
        if (at >= 0) keys.splice(at, 1)
        else keys.push(id)
        setSelection(keys, Object.keys(sectionSelection))
    }
    function toggleSection(id) {
        const keys = Object.keys(sectionSelection)
        const at = keys.indexOf(id)
        if (at >= 0) keys.splice(at, 1)
        else keys.push(id)
        setSelection(Object.keys(selection), keys)
    }
    function selectAll() {
        const ids = []
        for (let i = 0; i < nodeModel.count; i++) ids.push(nodeModel.get(i).nid)
        const sections = []
        for (let i = 0; i < sectionModel.count; i++) sections.push(sectionModel.get(i).sid)
        setSelection(ids, sections)
    }
    function selectEdge(id) { setSelection([]); selectedEdge = id }
    function clearSelection() { setSelection([]); selectedEdge = "" }

    function pasteFromClipboard() {
        const r = controller.pasteFlowchart()
        if (!r.ok) return
        stopTyping()
        checkpoint()
        apply(r)
        changed()
        Qt.callLater(fit, true)
    }

    // ---- moving nodes ----
    property var moveStarts: ({})            // where the dragged nodes were
    property var sectionStarts: ({})         // ... and the sections
    property var moveWith: ({})              // they and what is in their lists: nothing to line up with
    property var guides: []                  // the lines the dragged nodes snapped to: { x } or { y }, from, to
    property string pulledFrom: ""           // the list the dragged item was in
    property real resizeStart: 0
    // Drag a node, or a section (id ""); with whatever else is selected, and what is in the sections.
    function beginMove(id, sectionId) {
        takeKeys()
        if (sectionId) { if (!sectionSelection[sectionId]) setSelection([], [sectionId]) }
        else if (!selection[id]) selectNode(id)
        checkpoint()
        // a list item dragged on its own goes to another place in its list, or out of it
        if (memberOf[id] !== undefined && itemCount === 1) {
            reordering = id
            pulledFrom = memberOf[id]
        }
        const starts = {}, along = {}, rects = {}, items = selectedItems()
        for (const s of items.sections) {
            const r = sectionOf(s)
            rects[s] = { x: r.sx, y: r.sy, w: r.sw, h: r.sh }
        }
        for (const s of items.nodes) {
            const n = nodeOf(s)
            starts[s] = { x: n.nx, y: n.ny, w: n.nw, h: n.nh }
            const stack = [s]
            while (stack.length > 0) {
                const c = stack.pop()
                if (along[c]) continue
                along[c] = true
                for (const item of listItems(c)) stack.push(item)
            }
        }
        moveStarts = starts
        sectionStarts = rects
        moveWith = along
        dragging = true
    }
    function moveBy(dx, dy, scenePoint) {
        const p = sceneToWorld(scenePoint)
        if (reordering !== "") pullOut(p)
        const free = reordering === "" || memberOf[reordering] !== pulledFrom
        const by = free ? lineUp(dx, dy) : { x: dx, y: dy }
        if (!free) guides = []
        for (const id in moveStarts) {
            nodeModel.setProperty(indexById[id], "nx", moveStarts[id].x + by.x)
            nodeModel.setProperty(indexById[id], "ny", moveStarts[id].y + by.y)
        }
        for (const id in sectionStarts)
            setSection(id, { sx: sectionStarts[id].x + by.x, sy: sectionStarts[id].y + by.y })
        dropList = free ? listUnder(p) : ""
        if (!free) reorderDragged()
        touched()
    }
    // well outside its list, a dragged item is out of it (its line is an arrow); back inside, it is an item again
    function pullOut(p) {
        const list = nodeOf(pulledFrom), me = nodeOf(reordering)
        const e = edges.find(o => o.from === pulledFrom && o.to === reordering)
        if (!list || !e) return
        const bottom = listBottoms[pulledFrom] !== undefined ? listBottoms[pulledFrom] : list.ny + list.nh + me.nh
        const inside = p.x > list.nx - 60 && p.x < list.nx + listIndent + me.nw + 60
                       && p.y > list.ny - 20 && p.y < bottom + 60
        if (inside === e.list) return
        edges = edges.map(o => o === e ? Object.assign({}, e, { list: inside, fromSide: "", toSide: "" }) : o)
        touched()
    }
    // the list whose "Add item" a single dragged node is held over
    function listUnder(p) {
        const ids = Object.keys(moveStarts)
        if (ids.length !== 1 || Object.keys(sectionStarts).length > 0 || nodeOf(ids[0]).note) return ""
        for (const pid in listBottoms) {
            const n = nodeOf(pid)
            if (!n || moveWith[pid] || hidden[pid] || descendants(ids[0]).indexOf(pid) >= 0) continue
            if (p.x > n.nx && p.x < n.nx + listIndent + n.nw && p.y > listBottoms[pid] - 6
                    && p.y < listBottoms[pid] + addRowHeight + 10) return pid
        }
        return ""
    }
    // Snap the dragged nodes to the sides and middles of the others when they come within a few pixels.
    function lineUp(dx, dy) {
        let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity
        // (sections stick out around what is in them: they line up, and with each other too)
        const sections = Object.keys(sectionStarts).length > 0, moved = sections ? sectionStarts : moveStarts
        const others = []
        for (let i = 0; i < nodeModel.count; i++) {
            const n = nodeModel.get(i)
            if (!moveWith[n.nid] && !hidden[n.nid]) others.push({ nx: n.nx, ny: n.ny, nw: n.nw, nh: n.nh })
        }
        for (let i = 0; sections && i < sectionModel.count; i++) {
            const s = sectionModel.get(i)
            if (!sectionStarts[s.sid]) others.push({ nx: s.sx, ny: s.sy, nw: s.sw, nh: s.sh })
        }
        for (const id in moved) {
            const s = moved[id]
            x0 = Math.min(x0, s.x + dx); y0 = Math.min(y0, s.y + dy)
            x1 = Math.max(x1, s.x + dx + s.w); y1 = Math.max(y1, s.y + dy + s.h)
        }
        let bestX = 6 / zoom, bestY = 6 / zoom, onX = null, onY = null, addX = 0, addY = 0
        const mine = { x: [x0, (x0 + x1) / 2, x1], y: [y0, (y0 + y1) / 2, y1] }
        for (const n of others) {
            const theirs = { x: [n.nx, n.nx + n.nw / 2, n.nx + n.nw], y: [n.ny, n.ny + n.nh / 2, n.ny + n.nh] }
            for (let k = 0; k < 3; k++) {
                const ox = theirs.x[k] - mine.x[k], oy = theirs.y[k] - mine.y[k]
                if (Math.abs(ox) < bestX) {
                    bestX = Math.abs(ox); addX = ox
                    onX = { x: theirs.x[k], from: Math.min(n.ny, y0) - 12, to: Math.max(n.ny + n.nh, y1) + 12 }
                }
                if (Math.abs(oy) < bestY) {
                    bestY = Math.abs(oy); addY = oy
                    onY = { y: theirs.y[k], from: Math.min(n.nx, x0) - 12, to: Math.max(n.nx + n.nw, x1) + 12 }
                }
            }
        }
        guides = [onX, onY].filter(g => g !== null)
        return { x: dx + addX, y: dy + addY }
    }
    function finishMove() {
        const id = Object.keys(moveStarts)[0], onto = dropList
        for (const s in moveStarts) {
            const n = nodeOf(s)
            if (!n) continue
            nodeModel.setProperty(indexById[s], "nx", Math.round(n.nx))
            nodeModel.setProperty(indexById[s], "ny", Math.round(n.ny))
        }
        for (const id in sectionStarts) {
            const s = sectionOf(id)
            if (s) setSection(id, { sx: Math.round(s.sx), sy: Math.round(s.sy) })
        }
        if (onto !== "") {
            // it goes to the end of the list; an arrow it already had from that node becomes the item's
            const had = edges.find(e => e.from === onto && e.to === id)
            const item = Object.assign({ id: newId("e"), from: onto, to: id, label: "", fromArrow: false,
                                         toArrow: true, color: "", kind: "" }, had, { fromSide: "", toSide: "", list: true })
            edges = edges.filter(e => e !== had).concat([item])
        }
        edges = edges.map(e => e.list ? e : withSides(e))
        reordering = ""
        pulledFrom = ""
        dropList = ""
        guides = []
        dragging = false
        moveStarts = ({})
        sectionStarts = ({})
        moveWith = ({})
        changed()
    }
    function beginResize(id) {
        takeKeys()
        selectNode(id)
        checkpoint()
        resizeStart = nodeOf(id).nw
        dragging = true
    }
    function resizeBy(dx) {
        nodeModel.setProperty(indexById[selectedNode], "nw", Math.round(Math.max(120, Math.min(640, resizeStart + dx))))
        touched()
    }
    property var sectionPull: null           // the section being resized: { id, h, v, x, y, w, height }
    function beginSectionResize(id, h, v) {
        takeKeys()
        setSelection([], [id])
        checkpoint()
        const s = sectionOf(id)
        sectionPull = { id: id, h: h, v: v, x: s.sx, y: s.sy, w: s.sw, height: s.sh }
        dragging = true
    }
    function resizeSectionBy(dx, dy) {
        const p = sectionPull
        if (!p) return
        const w = Math.round(Math.max(120, p.w + p.h * dx)), h = Math.round(Math.max(80, p.height + p.v * dy))
        setSection(p.id, { sx: p.h < 0 ? p.x + p.w - w : p.x, sy: p.v < 0 ? p.y + p.height - h : p.y, sw: w, sh: h })
        touched()
    }
    function finishResize() { dragging = false; changed() }

    // ---- drawing an arrow, or dragging an end of one: from a side of a node to the pointer ----
    property string linkFrom: ""             // the node at the end that stays
    property string linkSide: "right"
    property string linkEdge: ""             // the existing arrow whose end is dragged ("": a new one)
    property bool linkBackwards: false       // ... its start (the arrow points at linkFrom)
    property real linkX: 0                   // the pointer (world)
    property real linkY: 0
    property string linkTarget: ""           // the node it would join
    property string linkTargetSide: ""
    function beginLink(id, side, scenePoint) {
        takeKeys()
        linkEdge = ""
        linkBackwards = false
        linkSide = side
        linkFrom = id
        moveLink(scenePoint)
    }
    function beginRelink(edgeId, end, scenePoint) {
        const e = edgeOf(edgeId)
        if (!e) return
        const sided = withSides(e)
        takeKeys()
        linkEdge = edgeId
        linkBackwards = end === "from"
        linkSide = linkBackwards ? sided.toSide : sided.fromSide
        linkFrom = linkBackwards ? e.to : e.from
        moveLink(scenePoint)
    }
    function moveLink(scenePoint) {
        if (linkFrom === "") return
        const p = sceneToWorld(scenePoint)
        linkX = p.x
        linkY = p.y
        const id = nodeAtWorld(p, 10, linkFrom, true)
        if (id !== "") linkTargetSide = landingSide(anchor(nodeOf(linkFrom), linkSide), linkSide, nodeOf(id), p)
        linkTarget = id
    }
    // The side of node b an arrow lands on: the dot it is held at, else the shortest way there.
    function landingSide(start, side, b, p) {
        const reach = 40, o = outward(side)
        let best = "left", bestCost = Infinity
        for (const s of ["left", "right", "top", "bottom"]) {
            const at = anchor(b, s), out = outward(s)
            if (Math.hypot(p.x - at.x, p.y - at.y) < 13) return s
            const cost = Math.hypot(at.x + out.x * reach - start.x - o.x * reach,
                                    at.y + out.y * reach - start.y - o.y * reach)
            if (cost < bestCost) { bestCost = cost; best = s }
        }
        return best
    }
    // where a new node goes when a new arrow is dropped on the grid: its near side under the pointer
    function ghostSpot() {
        const o = outward(linkSide)
        return { x: linkX - newWidth / 2 + o.x * newWidth / 2, y: linkY - newHeight / 2 + o.y * newHeight / 2 }
    }
    readonly property bool ghostWanted: {
        if (linkFrom === "" || linkEdge !== "" || linkTarget !== "") return false
        const n = nodeOf(linkFrom)
        if (!n) return false
        const a = anchor(n, linkSide)
        return Math.hypot(linkX - a.x, linkY - a.y) > 36
    }
    function finishLink() {
        const from = linkFrom, to = linkTarget, id = linkEdge, backwards = linkBackwards
        const side = linkSide, toSide = linkTargetSide, ghost = ghostWanted, spot = ghostSpot()
        linkFrom = ""
        linkTarget = ""
        linkEdge = ""
        if (from === "") return
        if (to === "") {
            if (ghost) insertNode(spot.x, spot.y, false, from, { fromSide: side, toSide: opposite(side) })
            return
        }
        const start = backwards ? to : from, end = backwards ? from : to
        const twin = edges.find(e => e.id !== id && e.from === start && e.to === end)
        if (twin) { selectEdge(twin.id); return }        // they are joined already
        checkpoint()
        const values = { from: start, to: end, fromSide: backwards ? toSide : side, toSide: backwards ? side : toSide }
        if (id !== "") { updateEdge(id, values); return }
        edges = edges.concat([Object.assign({ id: newId("e"), label: "", fromArrow: false, toArrow: true,
                                              color: "", list: false, kind: arrowKind }, values)])
        changed()
    }

    // ---- geometry (world units): where an arrow leaves and enters its nodes ----
    function opposite(side) {
        return side === "left" ? "right" : side === "right" ? "left" : side === "top" ? "bottom" : "top"
    }
    function facing(a, b) {                  // the side of a that faces b: across the wider gap
        const dx = (b.nx + b.nw / 2) - (a.nx + a.nw / 2)
        const dy = (b.ny + b.nh / 2) - (a.ny + a.nh / 2)
        const across = Math.abs(dx) - (a.nw + b.nw) / 2
        const down = Math.abs(dy) - (a.nh + b.nh) / 2
        return across >= down ? (dx >= 0 ? "right" : "left") : (dy >= 0 ? "bottom" : "top")
    }
    // an arrow with the sides it lacks filled in
    function withSides(e) {
        if (e.fromSide !== "" && e.toSide !== "") return e
        const a = nodeOf(e.from), b = nodeOf(e.to)
        if (!a || !b) return e
        const s0 = e.fromSide || facing(a, b)
        return Object.assign({}, e, { fromSide: s0, toSide: e.toSide || (e.fromSide ? facing(b, a) : opposite(s0)) })
    }
    function anchor(n, side) {
        switch (side) {
        case "left": return { x: n.nx, y: n.ny + n.nh / 2 }
        case "right": return { x: n.nx + n.nw, y: n.ny + n.nh / 2 }
        case "top": return { x: n.nx + n.nw / 2, y: n.ny }
        default: return { x: n.nx + n.nw / 2, y: n.ny + n.nh }
        }
    }
    function outward(side) {
        return side === "left" ? { x: -1, y: 0 } : side === "right" ? { x: 1, y: 0 }
             : side === "top" ? { x: 0, y: -1 } : { x: 0, y: 1 }
    }
    // a soft S-curve: out of one side, into the other
    function curve(p0, s0, p3, s1) {
        const k = Math.max(28, Math.min(160, Math.hypot(p3.x - p0.x, p3.y - p0.y) * 0.42))
        const o0 = outward(s0), o1 = outward(s1)
        return { p0: p0, c1: { x: p0.x + o0.x * k, y: p0.y + o0.y * k },
                 c2: { x: p3.x + o1.x * k, y: p3.y + o1.y * k }, p3: p3 }
    }
    function route(e) {
        const a = nodeOf(e.from), b = nodeOf(e.to)
        if (!a || !b) return null
        const s = withSides(e)
        return curve(anchor(a, s.fromSide), s.fromSide, anchor(b, s.toSide), s.toSide)
    }
    function bezier(r, t) {
        const u = 1 - t
        return { x: u * u * u * r.p0.x + 3 * u * u * t * r.c1.x + 3 * u * t * t * r.c2.x + t * t * t * r.p3.x,
                 y: u * u * u * r.p0.y + 3 * u * u * t * r.c1.y + 3 * u * t * t * r.c2.y + t * t * t * r.p3.y }
    }
    // A curve as SVG paths: the line (which stops inside its arrow heads) and the heads.
    // A relation's heads are open and larger.
    function pathsOf(r, startHead, endHead, relation) {
        const size = (relation ? 13 : 10) * Math.max(1, 0.7 / zoom)
        const towards = (tip, from) => {             // the unit vector into the tip
            const d = Math.hypot(tip.x - from.x, tip.y - from.y) || 1
            return { x: (tip.x - from.x) / d, y: (tip.y - from.y) / d }
        }
        const head = (tip, v) => "M" + (tip.x - 2 * v.x) + " " + (tip.y - 2 * v.y)
            + "L" + (tip.x - size * v.x - size * 0.42 * v.y) + " " + (tip.y - size * v.y + size * 0.42 * v.x)
            + "L" + (tip.x - size * v.x + size * 0.42 * v.y) + " " + (tip.y - size * v.y - size * 0.42 * v.x) + "Z"
        const v0 = towards(r.p0, r.c1), v1 = towards(r.p3, r.c2)
        const cut = size * (relation ? 1 : 0.8)
        const a = startHead ? { x: r.p0.x - cut * v0.x, y: r.p0.y - cut * v0.y } : r.p0
        const b = endHead ? { x: r.p3.x - cut * v1.x, y: r.p3.y - cut * v1.y } : r.p3
        return { line: "M" + a.x + " " + a.y + "C" + r.c1.x + " " + r.c1.y + " " + r.c2.x + " " + r.c2.y
                       + " " + b.x + " " + b.y,
                 heads: (startHead ? head(r.p0, v0) : "") + (endHead ? head(r.p3, v1) : "") }
    }
    // What FlowArrow draws: { line, heads, middle } (middle: where the label goes, null for a list item)
    function drawingOf(e) {
        if (hidden[e.from] || hidden[e.to] || linkEdge === e.id) return null
        const a = nodeOf(e.from), b = nodeOf(e.to)
        if (!a || !b) return null
        if (isListEdge(e)) {
            const x = a.nx + listLine, top = a.ny + a.nh, mid = b.ny + b.nh / 2
            const corner = Math.max(0, Math.min(10, (mid - top) / 2))
            return { line: "M" + x + " " + top + "L" + x + " " + (mid - corner) + "Q" + x + " " + mid + " "
                           + (x + corner) + " " + mid + "L" + b.nx + " " + mid, heads: "", middle: null }
        }
        const r = route(e)
        const d = pathsOf(r, e.fromArrow, e.toArrow, isRelation(e))
        d.middle = bezier(r, 0.5)
        return d
    }
    readonly property bool linkRelation: {
        const e = linkEdge !== "" ? edgeOf(linkEdge) : null
        return (e ? e.kind : arrowKind) === "relation"
    }
    readonly property var linkDrawing: {
        const a = linkFrom !== "" ? nodeOf(linkFrom) : null
        if (!a) return null
        const p0 = anchor(a, linkSide), b = linkTarget !== "" ? nodeOf(linkTarget) : null
        const p = { x: linkX, y: linkY }
        let r
        if (b) r = curve(p0, linkSide, anchor(b, linkTargetSide), linkTargetSide)
        else if (ghostWanted) r = curve(p0, linkSide, p, opposite(linkSide))
        else {
            r = curve(p0, linkSide, p, linkSide)
            r.c2 = { x: (r.c1.x + p.x) / 2, y: (r.c1.y + p.y) / 2 }
        }
        return pathsOf(r, linkBackwards, !linkBackwards, linkRelation)
    }

    // ---- the view: screen = world * zoom + pan ----
    property real zoom: 1
    property real panX: 0
    property real panY: 0
    readonly property real minZoom: 0.25
    readonly property real maxZoom: 2
    readonly property real viewTop: 64
    readonly property real viewHeight: Math.max(120, height - viewTop - 78)
    readonly property point viewCentre: Qt.point(width / 2, viewTop + viewHeight / 2)

    function toWorld(sx, sy) { return { x: (sx - panX) / zoom, y: (sy - panY) / zoom } }
    function sceneToWorld(p) {
        const at = viewport.mapFromItem(null, p.x, p.y)
        return toWorld(at.x, at.y)
    }
    // the topmost node at a point (arrowsOnly: not a note, for an arrow's end)
    function nodeAtWorld(p, pad, except, arrowsOnly) {
        for (let i = nodeModel.count - 1; i >= 0; i--) {
            const n = nodeModel.get(i)
            if (n.nid === except || hidden[n.nid] || (arrowsOnly && n.note)) continue
            if (p.x >= n.nx - pad && p.x <= n.nx + n.nw + pad && p.y >= n.ny - pad && p.y <= n.ny + n.nh + pad)
                return n.nid
        }
        return ""
    }
    function nodeAt(sx, sy) { return nodeAtWorld(toWorld(sx, sy), 0, "", false) }
    // the nodes a rectangle of the viewport touches
    function nodesIn(x0, y0, x1, y1) {
        const a = toWorld(Math.min(x0, x1), Math.min(y0, y1))
        const b = toWorld(Math.max(x0, x1), Math.max(y0, y1))
        const ids = []
        for (let i = 0; i < nodeModel.count; i++) {
            const n = nodeModel.get(i)
            if (hidden[n.nid]) continue
            if (n.nx <= b.x && n.nx + n.nw >= a.x && n.ny <= b.y && n.ny + n.nh >= a.y) ids.push(n.nid)
        }
        return ids
    }
    // the sections wholly inside a rectangle of the viewport
    function sectionsIn(x0, y0, x1, y1) {
        const a = toWorld(Math.min(x0, x1), Math.min(y0, y1))
        const b = toWorld(Math.max(x0, x1), Math.max(y0, y1))
        const ids = []
        for (let i = 0; i < sectionModel.count; i++) {
            const s = sectionModel.get(i)
            if (s.sx >= a.x && s.sy >= a.y && s.sx + s.sw <= b.x && s.sy + s.sh <= b.y) ids.push(s.sid)
        }
        return ids
    }
    function arrowUnder(scenePoint) {
        const p = viewport.mapFromItem(null, scenePoint.x, scenePoint.y)
        return edgeAt(p.x, p.y) !== ""
    }
    function edgeAt(sx, sy) {                 // the arrow within a few pixels of a point
        const p = toWorld(sx, sy)
        let best = "", bestDist = 9 / zoom
        const closer = (d, id) => { if (d < bestDist) { bestDist = d; best = id } }
        for (const e of edges) {
            if (hidden[e.from] || hidden[e.to]) continue
            if (isListEdge(e)) {                            // a list item: its tick
                const a = nodeOf(e.from), b = nodeOf(e.to)
                if (a && b && p.x >= a.nx + listLine - 4 && p.x <= b.nx + 4) closer(Math.abs(p.y - b.ny - b.nh / 2), e.id)
                continue
            }
            const r = route(e)
            if (!r) continue
            if (e.label !== "") {                           // its label counts too
                const m = bezier(r, 0.5)
                if (Math.abs(p.x - m.x) < e.label.length * 3.5 + 8 && Math.abs(p.y - m.y) < 11) closer(0, e.id)
            }
            let from = r.p0
            for (let i = 1; i <= 24; i++) {
                const to = bezier(r, i / 24)
                const lx = to.x - from.x, ly = to.y - from.y
                const t = Math.max(0, Math.min(1, ((p.x - from.x) * lx + (p.y - from.y) * ly) / (lx * lx + ly * ly || 1)))
                closer(Math.hypot(p.x - from.x - t * lx, p.y - from.y - t * ly), e.id)
                from = to
            }
        }
        return best
    }
    function fit(animated) {
        if (width <= 0) return
        let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity
        for (let i = 0; i < nodeModel.count; i++) {
            const n = nodeModel.get(i)
            if (hidden[n.nid]) continue
            x0 = Math.min(x0, n.nx); y0 = Math.min(y0, n.ny)
            x1 = Math.max(x1, n.nx + n.nw); y1 = Math.max(y1, n.ny + n.nh)
        }
        for (let i = 0; i < sectionModel.count; i++) {
            const s = sectionModel.get(i)
            x0 = Math.min(x0, s.sx); y0 = Math.min(y0, s.sy)
            x1 = Math.max(x1, s.sx + s.sw); y1 = Math.max(y1, s.sy + s.sh)
        }
        if (x0 === Infinity) x0 = x1 = y0 = y1 = 0
        const margin = 60
        const z = Math.max(minZoom, Math.min(1, (width - 2 * margin) / Math.max(1, x1 - x0),
                                             (viewHeight - margin) / Math.max(1, y1 - y0)))
        moveTo(z, viewCentre.x - (x0 + x1) / 2 * z, viewCentre.y - (y0 + y1) / 2 * z, animated)
    }
    function moveTo(z, x, y, animated) {
        flight.stop()
        if (!animated) { zoom = z; panX = x; panY = y; return }
        zoomTo.to = z; panXTo.to = x; panYTo.to = y
        flight.start()
    }
    // bring a node into view (it is about to be typed in)
    function ensureVisible(id) {
        const n = nodeOf(id)
        if (!n || width <= 0) return
        const margin = 30
        const x = n.nx * zoom + panX, y = n.ny * zoom + panY
        let dx = Math.min(0, width - margin - x - n.nw * zoom)
        dx = Math.max(dx, margin - x)
        if (x >= margin && x + n.nw * zoom <= width - margin) dx = 0
        const bottom = viewTop + viewHeight
        const dy = y < viewTop ? viewTop - y : y + n.nh * zoom > bottom ? bottom - y - n.nh * zoom : 0
        if (dx !== 0 || dy !== 0) moveTo(zoom, panX + dx, panY + dy, true)
    }
    function zoomAt(point, factor) {
        flight.stop()
        const next = Math.max(minZoom, Math.min(maxZoom, zoom * factor))
        const real = next / zoom
        panX = point.x - (point.x - panX) * real
        panY = point.y - (point.y - panY) * real
        zoom = next
    }
    ParallelAnimation {
        id: flight
        NumberAnimation { id: zoomTo; target: view; property: "zoom"; duration: 280; easing.type: Easing.OutCubic }
        NumberAnimation { id: panXTo; target: view; property: "panX"; duration: 280; easing.type: Easing.OutCubic }
        NumberAnimation { id: panYTo; target: view; property: "panY"; duration: 280; easing.type: Easing.OutCubic }
    }

    // ---- keys (while the chart has the keyboard; a text field being typed in keeps its own) ----
    Keys.onPressed: (event) => {
        if (typing || !loaded) return
        const control = event.modifiers & Qt.ControlModifier
        const step = event.modifiers & Qt.ShiftModifier ? 1 : Theme.canvasDotSpacing / 2
        const some = itemCount > 0
        event.accepted = true
        if (event.matches(StandardKey.Undo)) undo()
        else if (event.matches(StandardKey.Redo) || (control && event.key === Qt.Key_Y)) redo()
        else if (control && event.key === Qt.Key_A) selectAll()
        else if (control && event.key === Qt.Key_D) duplicateSelected()
        else if (control && event.key === Qt.Key_G) addSectionAround()
        else if (control) event.accepted = false
        else switch (event.key) {
        case Qt.Key_Delete:
        case Qt.Key_Backspace: removeSelected(); break
        case Qt.Key_Escape:
            if (drawingSection) drawingSection = false
            else clearSelection()
            break
        case Qt.Key_Return:
        case Qt.Key_Enter:
        case Qt.Key_F2:
            if (selectedNode !== "") editNode(selectedNode)
            else if (selectedSection !== "") editSection(selectedSection)
            else if (selectedEdge !== "") editLabel(selectedEdge)
            break
        case Qt.Key_Tab:
            if (selectedNode !== "" && !nodeOf(selectedNode).note) addChild(selectedNode)
            break
        case Qt.Key_Left: if (some) nudge(-step, 0); break
        case Qt.Key_Right: if (some) nudge(step, 0); break
        case Qt.Key_Up: if (some) nudge(0, -step); break
        case Qt.Key_Down: if (some) nudge(0, step); break
        default: event.accepted = false
        }
    }

    // ---- what is under or near the pointer ----
    // Worked out here for the whole chart: hover handlers on items that overlap (a node, its dots,
    // its list) would take the hover from each other.
    property string nearNode: ""             // the node the pointer is on, or just beside: shows its dots
    property var nearLists: ({})             // the lists it is somewhere on (id -> true): show "Add item"
    property string nearListsKey: "{}"
    function look(sx, sy) {
        if (dragging || linkFrom !== "" || boxSelect.active || panning) { hoverEdge = ""; return }
        const p = toWorld(sx, sy)
        const on = nodeAtWorld(p, 0, "", false)
        nearNode = on !== "" ? on : nodeAtWorld(p, 20, "", false)
        hoverEdge = on === "" ? edgeAt(sx, sy) : ""
        const lists = {}
        for (const pid in listBottoms) {
            const n = nodeOf(pid)
            if (n && !hidden[pid] && p.x > n.nx - 10 && p.x < n.nx + listIndent + n.nw + 30
                    && p.y > n.ny - 10 && p.y < listBottoms[pid] + addRowHeight + 8) lists[pid] = true
        }
        const key = JSON.stringify(lists)
        if (key !== nearListsKey) { nearListsKey = key; nearLists = lists }
    }
    function lookAway() { hoverEdge = ""; nearNode = ""; nearListsKey = "{}"; nearLists = ({}) }

    // ---- clicks on the grid ----
    // Something on the chart (a node, a button on it) took this click: the grid, which also sees
    // it, leaves it alone. (The same click has the same timestamp for both.)
    property double tapTakenAt: -1
    function tapTaken(eventPoint) { tapTakenAt = eventPoint.timestamp }
    function gridClicked(x, y, count, at) {
        if (at === tapTakenAt || nodeAt(x, y) !== "") return
        takeKeys()
        const edge = edgeAt(x, y)
        if (count === 2) {
            const w = toWorld(x, y)
            if (edge !== "") editLabel(edge)
            else addNodeAt(w.x, w.y, false)
        }
        else if (edge !== "") selectEdge(edge)
        else clearSelection()
    }

    // ------------------------------------------------------------------ the grid and the chart
    Item {
        id: viewport
        anchors.fill: parent
        clip: true
        visible: view.loaded

        // the middle or right button moves the view around (and Shift with the left one: see the end)
        component Panner: DragHandler {
            property real startX: 0
            property real startY: 0
            target: null
            cursorShape: Qt.ClosedHandCursor
            onActiveChanged: if (active) { flight.stop(); startX = view.panX; startY = view.panY }
            onTranslationChanged: if (active) {
                view.panX = startX + translation.x
                view.panY = startY + translation.y
            }
        }
        Panner { id: buttonPan; acceptedButtons: Qt.MiddleButton | Qt.RightButton }
        WheelHandler {
            onWheel: (event) => view.zoomAt(point.position, Math.pow(1.0009, event.angleDelta.y))
        }
        // the left button draws a box on the grid; what it touches is selected (Ctrl: added)
        DragHandler {
            id: boxSelect
            enabled: !view.drawingSection && (view.editingNode === "" || view.hoverNode !== view.editingNode)   // (selecting text there)
            target: null
            acceptedButtons: Qt.LeftButton
            property var base: []
            property var sectionBase: []
            property real x0: 0
            property real y0: 0
            property real x1: 0
            property real y1: 0
            onActiveChanged: if (active) {
                view.takeKeys()
                const add = centroid.modifiers & Qt.ControlModifier
                base = add ? Object.keys(view.selection) : []
                sectionBase = add ? Object.keys(view.sectionSelection) : []
                x0 = x1 = centroid.pressPosition.x
                y0 = y1 = centroid.pressPosition.y
                view.clearSelection()
            }
            onCentroidChanged: if (active) {
                x1 = centroid.position.x
                y1 = centroid.position.y
                view.setSelection(base.concat(view.nodesIn(x0, y0, x1, y1)),
                                  sectionBase.concat(view.sectionsIn(x0, y0, x1, y1)))
            }
        }
        // a click picks an arrow (or nothing), a double-click adds a node or labels the arrow
        TapHandler {
            onTapped: (eventPoint) => {
                const p = eventPoint.position, count = tapCount, at = eventPoint.timestamp
                Qt.callLater(() => view.gridClicked(p.x, p.y, count, at))
            }
        }
        TapHandler {
            acceptedButtons: Qt.RightButton
            onTapped: (eventPoint) => {
                const p = eventPoint.position, at = eventPoint.timestamp
                Qt.callLater(() => view.openGridMenu(p.x, p.y, at))
            }
        }
        HoverHandler {
            id: gridHover
            cursorShape: view.hoverEdge !== "" ? Qt.PointingHandCursor : Qt.ArrowCursor
            onPointChanged: if (hovered) view.look(point.position.x, point.position.y)
            onHoveredChanged: if (!hovered) view.lookAway()
        }

        // A very light dotted grid that moves and zooms with the chart. It is one step larger than
        // the page, so moving around only shifts it; it is painted again when the zoom changes.
        Canvas {
            id: dots
            readonly property real step: {
                let s = Theme.canvasDotSpacing * view.zoom
                while (s < 14) s *= 2                             // zoomed out: fewer dots
                return s
            }
            renderTarget: Canvas.Image
            x: ((view.panX % step) + step) % step - step
            y: ((view.panY % step) + step) % step - step
            width: Math.ceil(viewport.width + 2 * step)
            height: Math.ceil(viewport.height + 2 * step)
            onWidthChanged: requestPaint()
            onHeightChanged: requestPaint()
            onStepChanged: requestPaint()
            onPaint: {
                const ctx = getContext("2d")
                ctx.reset()
                ctx.fillStyle = Theme.canvasDot
                const size = Math.max(1.4, 2 * Math.min(1, view.zoom))
                for (let py = 0; py < height; py += step) {
                    for (let px = 0; px < width; px += step)
                        ctx.fillRect(px - size / 2, py - size / 2, size, size)
                }
            }
        }

        // the chart, in world units: this item does the moving and zooming
        Item {
            id: world
            x: view.panX
            y: view.panY
            scale: view.zoom
            transformOrigin: Item.TopLeft

            Item {                                   // the sections, behind everything
                Repeater {
                    model: sectionModel
                    FlowSection { chart: view }
                }
            }
            Item {                                   // the arrows, under the nodes
                Repeater {
                    model: view.edges
                    FlowArrow { chart: view }
                }
            }
            Item {
                Repeater {
                    model: nodeModel
                    FlowNode { chart: view }
                }
            }

            // the lines the dragged nodes snapped to
            Repeater {
                model: view.guides
                Rectangle {
                    required property var modelData
                    readonly property bool upright: modelData.x !== undefined
                    readonly property real hair: 1 / view.zoom
                    x: upright ? modelData.x - hair / 2 : modelData.from
                    y: upright ? modelData.from : modelData.y - hair / 2
                    width: upright ? hair : modelData.to - modelData.from
                    height: upright ? modelData.to - modelData.from : hair
                    color: Qt.alpha(Theme.ringDone, 0.7)
                }
            }

            // the arrow being drawn, and the node it would make
            Rectangle {
                visible: view.ghostWanted
                x: view.ghostSpot().x
                y: view.ghostSpot().y
                width: view.newWidth
                height: view.newHeight
                radius: 12
                color: Qt.alpha(Theme.ringDone, 0.07)
                border.color: Qt.alpha(Theme.ringDone, 0.45)
                Text {
                    anchors.centerIn: parent
                    text: "New node"
                    font.pixelSize: 12
                    color: Theme.textMuted
                }
            }
            Shape {
                visible: view.linkDrawing !== null
                preferredRendererType: Shape.CurveRenderer
                ShapePath {
                    strokeColor: Theme.ringDone
                    strokeWidth: 2 * Math.max(1, 0.75 / view.zoom)
                    strokeStyle: view.linkRelation ? ShapePath.DashLine : ShapePath.SolidLine
                    dashPattern: [4, 3]
                    fillColor: "transparent"
                    capStyle: ShapePath.FlatCap
                    PathSvg { path: view.linkDrawing ? view.linkDrawing.line : "" }
                }
                ShapePath {
                    strokeColor: Theme.ringDone
                    strokeWidth: view.linkRelation ? 2 : 1
                    joinStyle: ShapePath.RoundJoin
                    fillColor: view.linkRelation ? Theme.window : Theme.ringDone
                    PathSvg { path: view.linkDrawing ? view.linkDrawing.heads : "" }
                }
            }
        }

        // the ends of the selected arrow: drag one to another node, or another side
        Repeater {
            model: ["from", "to"]
            Item {
                id: end
                required property string modelData
                readonly property var spot: {
                    view.revision
                    const e = view.edgeOf(view.selectedEdge)
                    if (!e || view.isListEdge(e) || view.hidden[e.from] || view.hidden[e.to]) return null
                    const s = view.withSides(e)
                    const n = view.nodeOf(modelData === "from" ? e.from : e.to)
                    if (!n) return null
                    const side = modelData === "from" ? s.fromSide : s.toSide
                    const p = view.anchor(n, side), o = view.outward(side)
                    return { x: p.x * view.zoom + view.panX + o.x * 4, y: p.y * view.zoom + view.panY + o.y * 4 }
                }
                visible: spot !== null
                opacity: view.linkEdge === "" ? 1 : 0        // (hidden, it would lose the drag)
                x: spot ? spot.x - width / 2 : 0
                y: spot ? spot.y - height / 2 : 0
                width: 24
                height: 24
                Rectangle {
                    anchors.centerIn: parent
                    width: endHover.hovered ? 14 : 11
                    height: width
                    radius: width / 2
                    color: endHover.hovered ? Theme.ringDone : Theme.panelRaised
                    border.width: 2
                    border.color: Theme.ringDone
                }
                HoverHandler { id: endHover; cursorShape: Qt.OpenHandCursor }
                ClickHandler { onTapped: (eventPoint) => view.tapTaken(eventPoint) }
                DragHandler {
                    target: null
                    grabPermissions: PointerHandler.CanTakeOverFromAnything
                    onActiveChanged: {
                        if (active) view.beginRelink(view.selectedEdge, end.modelData, centroid.scenePosition)
                        else view.finishLink()
                    }
                    onCentroidChanged: if (active) view.moveLink(centroid.scenePosition)
                }
            }
        }

        Rectangle {
            visible: boxSelect.active
            x: Math.min(boxSelect.x0, boxSelect.x1)
            y: Math.min(boxSelect.y0, boxSelect.y1)
            width: Math.abs(boxSelect.x1 - boxSelect.x0)
            height: Math.abs(boxSelect.y1 - boxSelect.y0)
            radius: 4
            color: Qt.alpha(Theme.ringDone, 0.08)
            border.color: Qt.alpha(Theme.ringDone, 0.6)
        }

        // Shift and the left button move the view too, for a trackpad. On top of everything and not
        // giving way, so that it also works from a node or a section; clicks go through to them.
        Item {
            anchors.fill: parent
            Panner {
                id: shiftPan
                enabled: view.editingNode === "" || view.hoverNode !== view.editingNode    // (selecting text there)
                acceptedButtons: Qt.LeftButton
                acceptedModifiers: active ? buttonPan.acceptedModifiers : Qt.ShiftModifier   // (letting go of Shift doesn't end it)
                grabPermissions: PointerHandler.CanTakeOverFromAnything
            }
        }
    }

    // drawing a section: the page takes one drag (a click makes one of a usual size)
    MouseArea {
        id: sectionDraw
        property point from
        readonly property real x0: Math.min(from.x, mouseX)
        readonly property real y0: Math.min(from.y, mouseY)
        readonly property real w: Math.abs(mouseX - from.x)
        readonly property real h: Math.abs(mouseY - from.y)
        anchors.fill: parent
        visible: view.loaded && view.drawingSection
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        hoverEnabled: true
        preventStealing: true
        cursorShape: Qt.CrossCursor
        onPressed: (mouse) => { from = Qt.point(mouse.x, mouse.y) }
        onReleased: (mouse) => {
            const p = view.toWorld(x0, y0), small = w < 20 && h < 20
            const width = small ? 420 : w / view.zoom, height = small ? 280 : h / view.zoom
            view.drawingSection = false
            if (mouse.button === Qt.LeftButton) view.insertSection(p.x, p.y, width, height)
        }
        Rectangle {
            visible: sectionDraw.pressed
            x: sectionDraw.x0
            y: sectionDraw.y0
            width: sectionDraw.w
            height: sectionDraw.h
            radius: 16 * view.zoom
            color: Qt.alpha(Theme.ringDone, 0.08)
            border.color: Qt.alpha(Theme.ringDone, 0.6)
        }
        PillLabel {
            anchors.horizontalCenter: parent.horizontalCenter
            y: parent.height - 92
            text: "Drag to draw the section  ·  Esc to cancel"
            color: Theme.panelRaised
        }
    }

    // ------------------------------------------------------------------ over the chart
    // what is selected, on the page: the bar floats over it
    readonly property var selectionBox: {
        revision
        if (selectedEdge !== "") {
            const e = edgeOf(selectedEdge)
            const d = e ? drawingOf(e) : null
            if (!d) return null
            const n = nodeOf(e.to)
            const at = d.middle || { x: n.nx - 10, y: n.ny + n.nh / 2 }
            const half = 12 * zoom + 8
            return { x0: at.x * zoom + panX, x1: at.x * zoom + panX, y0: at.y * zoom + panY - half, y1: at.y * zoom + panY + half }
        }
        let box = null
        for (const id in selection) {
            const n = nodeOf(id)
            if (!n) continue
            const x0 = n.nx * zoom + panX, y0 = n.ny * zoom + panY, x1 = x0 + n.nw * zoom, y1 = y0 + n.nh * zoom
            box = !box ? { x0: x0, y0: y0, x1: x1, y1: y1 }
                       : { x0: Math.min(box.x0, x0), y0: Math.min(box.y0, y0), x1: Math.max(box.x1, x1), y1: Math.max(box.y1, y1) }
        }
        for (const id in sectionSelection) {
            const s = sectionOf(id)
            if (!s) continue
            const x0 = s.sx * zoom + panX, y0 = s.sy * zoom + panY, x1 = x0 + s.sw * zoom, y1 = y0 + s.sh * zoom
            box = !box ? { x0: x0, y0: y0, x1: x1, y1: y1 }
                       : { x0: Math.min(box.x0, x0), y0: Math.min(box.y0, y0), x1: Math.max(box.x1, x1), y1: Math.max(box.y1, y1) }
        }
        return box
    }
    FlowSelectionBar {
        id: selectionBar
        chart: view
        readonly property var box: view.selectionBox
        readonly property bool above: !!box && box.y0 - height - 18 >= 8
        visible: view.loaded && !!box && box.x1 > 0 && box.x0 < view.width && box.y1 > 0 && box.y0 < view.height
                 && !view.typing && !view.dragging && view.linkFrom === "" && !boxSelect.active && !view.menuOpen
        x: box ? Math.max(8, Math.min(view.width - width - 8, (box.x0 + box.x1 - width) / 2)) : 0
        y: !box ? 0 : above ? box.y0 - height - 18 : Math.min(view.height - height - 70, box.y1 + 18)
    }

    // the description of the node the pointer rests on, or the one being written
    FlowDetails {
        id: details
        chart: view
        readingId: !view.dragging && view.linkFrom === "" && view.editingNode === "" && !view.menuOpen
                   && !boxSelect.active && !panning ? view.peekNode : ""
    }
    property string peekNode: ""
    onHoverNodeChanged: {
        peekNode = ""
        if (hoverNode === "") peekTimer.stop()
        else peekTimer.restart()
    }
    Timer { id: peekTimer; interval: 350; onTriggered: view.peekNode = view.hoverNode }

    // an arrow's label, typed where it will be
    AppTextField {
        id: labelField
        property bool fresh: true
        property bool ready: false
        readonly property var at: {
            view.revision
            const e = view.edgeOf(view.labelEdge)
            const r = e ? view.route(e) : null
            return r ? view.bezier(r, 0.5) : null
        }
        function begin(label) {
            ready = false
            text = label
            fresh = true
            ready = true
            forceActiveFocus()
            selectAll()
        }
        visible: view.labelEdge !== "" && at !== null
        x: at ? at.x * view.zoom + view.panX - width / 2 : 0
        y: at ? at.y * view.zoom + view.panY - height / 2 : 0
        width: Math.max(150, Math.min(320, contentWidth + 40))
        implicitHeight: 28
        font.pixelSize: 12
        horizontalAlignment: TextInput.AlignHCenter
        placeholderText: "Label"
        onTextEdited: {
            if (!ready || view.labelEdge === "") return
            if (fresh) { view.checkpoint(); fresh = false }
            view.updateEdge(view.labelEdge, { label: text })
        }
        Keys.onReturnPressed: view.takeKeys()
        Keys.onEnterPressed: view.takeKeys()
        Keys.onEscapePressed: view.takeKeys()
    }

    // ------------------------------------------------------------------ top left: the title
    property bool renaming: false
    function rename() {
        stopTyping()
        nameField.text = title
        renaming = true
        nameField.forceActiveFocus()
        nameField.selectAll()
    }
    Rectangle {                                  // a soft fade, so the chart never makes it hard to read
        width: view.width
        height: 80
        gradient: Gradient {
            GradientStop { position: 0; color: Qt.alpha(Theme.window, 0.9) }
            GradientStop { position: 0.5; color: Qt.alpha(Theme.window, 0.55) }
            GradientStop { position: 1; color: "transparent" }
        }
    }
    Row {
        x: 22
        y: 12
        height: 36
        spacing: 14
        Item {                                   // the name: click it to change it
            anchors.verticalCenter: parent.verticalCenter
            readonly property real room: view.width - 140 - (docChip.visible ? docChip.width : 0)
            width: view.renaming ? nameField.width - 24 : Math.min(heading.implicitWidth, room)
            height: 36
            InputBlocker {}
            Rectangle {
                visible: nameHover.hovered && !view.renaming
                anchors.fill: parent
                anchors.leftMargin: -10
                anchors.rightMargin: -10
                radius: 10
                color: Qt.alpha(Theme.text, 0.07)
            }
            SectionTitle {
                id: heading
                visible: !view.renaming
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width
                text: view.title
            }
            AppTextField {
                id: nameField
                visible: view.renaming
                x: -12
                anchors.verticalCenter: parent.verticalCenter
                width: Math.max(180, Math.min(parent.room, contentWidth + 40))
                implicitHeight: 36
                leftPadding: 12
                rightPadding: 12
                font.family: Theme.serifFont
                font.pixelSize: 24
                function finish() {
                    const name = text.trim()
                    view.renaming = false
                    if (name === "" || name === view.title || !view.controller.renameResource(view.resourceId, name)) return
                    view.title = name
                    if (view.actions) view.actions.edited(view.resourceId, name)     // its tab, too
                }
                onFocusChanged: if (!focus && view.renaming) finish()
                Keys.onReturnPressed: view.takeKeys()
                Keys.onEnterPressed: view.takeKeys()
                Keys.onEscapePressed: { text = view.title; view.takeKeys() }
            }
            Item {                               // (over the InputBlocker, which takes what reaches it)
                visible: !view.renaming
                anchors.fill: parent
                HoverHandler { id: nameHover; cursorShape: Qt.IBeamCursor }
                ClickHandler { enabled: view.loaded; onTapped: view.rename() }
            }
            AppToolTip { text: "Rename"; shown: nameHover.hovered && !view.renaming }
        }
        Row {
            anchors.verticalCenter: parent.verticalCenter
            anchors.verticalCenterOffset: 1
            spacing: 4
            // the document it is about: click to open it
            Item {
                id: docChip
                objectName: "documentChip"               // (for the tests)
                visible: view.attachedTo >= 0
                width: docRow.implicitWidth + 18
                height: 28
                InputBlocker {}
                Rectangle {
                    anchors.fill: parent
                    radius: height / 2
                    color: Qt.alpha(Theme.text, docHover.hovered ? 0.09 : 0.04)
                    border.color: docHover.hovered ? Theme.hairlineStrong : Theme.hairline
                }
                Row {
                    id: docRow
                    anchors.centerIn: parent
                    spacing: 7
                    KindTile {
                        anchors.verticalCenter: parent.verticalCenter
                        width: 16
                        height: 16
                        kind: view.attachedKind
                    }
                    ContentText {
                        anchors.verticalCenter: parent.verticalCenter
                        content: view.attachedName
                        font.pixelSize: 12
                        color: docHover.hovered ? Theme.text : Theme.textMuted
                        elide: Text.ElideRight
                        width: Math.min(implicitWidth, 240)
                    }
                }
                Item {                           // (over the InputBlocker, which takes what reaches it)
                    anchors.fill: parent
                    HoverHandler { id: docHover; cursorShape: Qt.PointingHandCursor }
                    ClickHandler { onTapped: view.controller.openResourceById(view.attachedTo) }
                }
                AppToolTip { text: "Open the document this flowchart is about"; shown: docHover.hovered }
            }
            IconButton {
                id: attachButton
                compact: true
                focusPolicy: Qt.NoFocus
                iconSource: Theme.iconLink
                iconSize: 14
                active: attachMenu.visible
                textColor: hovered || active ? Theme.text : Theme.textMuted
                onClicked: {
                    attachMenu.choices = view.controller.documentChoices()
                    attachMenu.popup(attachButton, 0, attachButton.height + 6)
                }
                AppToolTip {
                    text: view.attachedTo >= 0 ? "Attach it to another document" : "Attach it to a document"
                    shown: attachButton.hovered && !attachMenu.visible
                }
            }
        }
    }

    // ------------------------------------------------------------------ top right: the file, and an AI
    IconButton {
        id: moreButton
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.margins: 14
        focusPolicy: Qt.NoFocus
        iconSource: Theme.iconSparkles
        active: moreMenu.visible
        textColor: hovered || active ? Theme.text : Theme.textMuted
        onClicked: moreMenu.visible ? moreMenu.close() : moreMenu.popup(moreButton, moreButton.width - moreMenu.width, moreButton.height + 8)
        AppToolTip { text: "Make it with AI, and the file"; shown: moreButton.hovered && !moreMenu.visible }
    }

    FlowDock {
        chart: view
        visible: view.loaded
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
        anchors.bottomMargin: 18
    }

    // ------------------------------------------------------------------ the menus
    readonly property bool menuOpen: nodeMenu.visible || groupMenu.visible || edgeMenu.visible || gridMenu.visible || sectionMenu.visible

    component Colours: Item {
        id: colours
        property string current
        signal picked(string color)
        implicitWidth: strip.implicitWidth + 16
        implicitHeight: 36
        FlowSwatches {
            id: strip
            x: 8
            anchors.verticalCenter: parent.verticalCenter
            current: colours.current
            onPicked: (color) => colours.picked(color)
        }
    }

    function openNodeMenu(id, scenePoint) {
        takeKeys()
        if (!nodeOf(id)) return
        if (!selection[id]) selectNode(id)
        const p = view.mapFromItem(null, scenePoint.x, scenePoint.y)
        if (itemCount > 1) { groupMenu.popup(view, p.x, p.y); return }
        const n = nodeOf(id), out = edges.filter(e => e.from === id)
        nodeMenu.info = { id: id, note: n.note, tint: n.tint, page: n.docPage, body: n.body !== "",
                          collapsed: n.collapsed, children: out.length > 0,
                          list: out.length > 0 && out.every(e => e.list),
                          arrows: edges.some(e => (e.from === id || e.to === id) && !isListEdge(e)),
                          item: memberOf[id] !== undefined ? memberOf[id] : "" }
        nodeMenu.popup(view, p.x, p.y)
    }
    function openSectionMenu(id, scenePoint) {
        takeKeys()
        const s = sectionOf(id)
        if (!s) return
        if (!sectionSelection[id]) setSelection([], [id])
        const p = view.mapFromItem(null, scenePoint.x, scenePoint.y)
        if (itemCount > 1) { groupMenu.popup(view, p.x, p.y); return }
        sectionMenu.info = { id: id, tint: s.tint, filled: contentsOf(id).nodes.length > 0 }
        sectionMenu.popup(view, p.x, p.y)
    }
    function openGridMenu(x, y, at) {
        if (at === tapTakenAt || nodeAt(x, y) !== "") return
        takeKeys()
        const edge = edgeAt(x, y)
        if (edge !== "") {
            selectEdge(edge)
            edgeMenu.list = isListEdge(edgeOf(edge))
            edgeMenu.kind = edgeOf(edge).kind
            edgeMenu.popup(view, x, y)
            return
        }
        clearSelection()
        gridMenu.at = toWorld(x, y)
        gridMenu.popup(view, x, y)
    }

    AppMenu {
        id: nodeMenu
        property var info: ({ id: "", note: false, tint: "", page: 0, body: false, collapsed: false,
                              children: false, list: false, arrows: false, item: "" })
        AppMenuItem {
            text: nodeMenu.info.note ? "Edit text" : "Rename"
            hint: "Enter"
            iconSource: Theme.iconEdit
            onTriggered: view.editNode(nodeMenu.info.id)
        }
        AppMenuItem {
            shown: !nodeMenu.info.note
            text: nodeMenu.info.body ? "Edit description" : "Add a description"
            iconSource: Theme.iconAbbreviations
            onTriggered: view.openDetails(nodeMenu.info.id)
        }
        AppMenuItem {
            shown: nodeMenu.info.page > 0 && view.attachedTo >= 0
            text: "Open page " + nodeMenu.info.page
            iconSource: Theme.iconExternal
            onTriggered: view.openPage(nodeMenu.info.page)
        }
        AppMenuSeparator { shown: !nodeMenu.info.note }
        AppMenuItem {
            shown: !nodeMenu.info.note
            text: "Add connected node"
            hint: nodeMenu.info.list ? "" : "Tab"
            iconSource: Theme.iconArrowRight
            onTriggered: view.addConnected(nodeMenu.info.id, "right")
        }
        AppMenuItem {
            shown: !nodeMenu.info.note
            text: "Add list item"
            hint: nodeMenu.info.list ? "Tab" : ""
            iconSource: Theme.iconListPlus
            onTriggered: view.addListItem(nodeMenu.info.id)
        }
        AppMenuItem {
            shown: nodeMenu.info.item !== ""
            text: "Add item below this one"
            iconSource: Theme.iconPlus
            onTriggered: view.addListItem(nodeMenu.info.item, nodeMenu.info.id)
        }
        AppMenuItem {
            shown: nodeMenu.info.children
            text: nodeMenu.info.list ? "Show list as arrows" : "Show children as a list"
            iconSource: nodeMenu.info.list ? Theme.iconCurve : Theme.iconListTree
            onTriggered: view.setChildrenList(nodeMenu.info.id, !nodeMenu.info.list)
        }
        AppMenuItem {
            shown: nodeMenu.info.arrows
            text: "Straighten arrows"
            iconSource: Theme.iconCurve
            onTriggered: view.straighten([nodeMenu.info.id])
        }
        AppMenuSeparator { shown: nodeMenu.info.children }
        AppMenuItem {
            shown: nodeMenu.info.children
            text: nodeMenu.info.collapsed ? "Unfold" : "Fold"
            iconSource: nodeMenu.info.collapsed ? Theme.iconChevronDown : Theme.iconChevronUp
            onTriggered: view.toggleCollapsed(nodeMenu.info.id)
        }
        AppMenuItem {
            shown: nodeMenu.info.children
            text: "Show only the next level"
            iconSource: Theme.iconChevronsUpDown
            onTriggered: view.showNextLevel(nodeMenu.info.id)
        }
        AppMenuItem {
            shown: nodeMenu.info.children
            text: "Unfold everything below"
            iconSource: Theme.iconExpand
            onTriggered: view.showAllBelow(nodeMenu.info.id)
        }
        AppMenuItem {
            shown: nodeMenu.info.children
            text: "Select with everything below"
            iconSource: Theme.iconFlowchart
            onTriggered: view.setSelection([nodeMenu.info.id].concat(view.descendants(nodeMenu.info.id)))
        }
        AppMenuSeparator {}
        Colours {
            current: nodeMenu.info.tint
            onPicked: (color) => { nodeMenu.close(); view.setColor(color) }
        }
        AppMenuSeparator {}
        AppMenuItem {
            text: "Duplicate"
            hint: "Ctrl+D"
            iconSource: Theme.iconCopy
            onTriggered: view.duplicateSelected()
        }
        AppMenuItem {
            text: "Delete"
            hint: "Del"
            iconSource: Theme.iconTrash
            tint: Theme.danger
            onTriggered: view.removeSelected()
        }
    }
    AppMenu {
        id: sectionMenu
        property var info: ({ id: "", tint: "", filled: false })
        AppMenuItem { text: "Rename"; hint: "Enter"; iconSource: Theme.iconEdit; onTriggered: view.editSection(sectionMenu.info.id) }
        AppMenuItem {
            shown: sectionMenu.info.filled
            text: "Fit to its nodes"
            iconSource: Theme.iconFit
            onTriggered: view.fitSection(sectionMenu.info.id)
        }
        AppMenuItem {
            shown: sectionMenu.info.filled
            text: "Select its nodes"
            iconSource: Theme.iconFlowchart
            onTriggered: view.setSelection(view.contentsOf(sectionMenu.info.id).nodes)
        }
        AppMenuSeparator {}
        Colours { current: sectionMenu.info.tint; onPicked: (color) => { sectionMenu.close(); view.setColor(color) } }
        AppMenuSeparator {}
        AppMenuItem { text: "Duplicate with its nodes"; hint: "Ctrl+D"; iconSource: Theme.iconCopy; onTriggered: view.duplicateSelected() }
        AppMenuItem {
            text: "Remove section"
            hint: "Del"
            iconSource: Theme.iconClose
            onTriggered: view.removeSelected()
        }
        AppMenuItem {
            shown: sectionMenu.info.filled
            text: "Delete with its nodes"
            iconSource: Theme.iconTrash
            tint: Theme.danger
            onTriggered: {
                const items = view.selectedItems()
                view.removeItems(items.nodes, items.sections)
            }
        }
    }
    AppMenu {
        id: groupMenu
        AppMenuItem {
            shown: view.selectionCount > 0
            text: "Put in a section"
            hint: "Ctrl+G"
            iconSource: Theme.iconSection
            onTriggered: view.addSectionAround()
        }
        AppMenuItem { shown: view.selectionCount > 1; text: "Line up tops"; iconSource: Theme.iconAlignTops; onTriggered: view.alignSelection("ny") }
        AppMenuItem { shown: view.selectionCount > 1; text: "Line up left sides"; iconSource: Theme.iconAlignLefts; onTriggered: view.alignSelection("nx") }
        AppMenuItem {
            text: "Straighten arrows"
            iconSource: Theme.iconCurve
            onTriggered: view.straighten(Object.keys(view.selection))
        }
        AppMenuSeparator {}
        Colours { current: "-"; onPicked: (color) => { groupMenu.close(); view.setColor(color) } }
        AppMenuSeparator {}
        AppMenuItem { text: "Duplicate"; hint: "Ctrl+D"; iconSource: Theme.iconCopy; onTriggered: view.duplicateSelected() }
        AppMenuItem {
            text: "Delete " + view.itemCount
            hint: "Del"
            iconSource: Theme.iconTrash
            tint: Theme.danger
            onTriggered: view.removeSelected()
        }
    }
    AppMenu {
        id: edgeMenu
        property bool list: false
        property string kind: ""
        AppMenuItem {
            shown: !edgeMenu.list
            text: "Label"
            hint: "Enter"
            iconSource: Theme.iconEdit
            onTriggered: view.editLabel(view.selectedEdge)
        }
        AppMenuItem {
            shown: !edgeMenu.list
            text: edgeMenu.kind === "relation" ? "Make it a sequence" : "Make it a relation"
            iconSource: edgeMenu.kind === "relation" ? Theme.iconArrowRight : Theme.iconRelation
            onTriggered: view.setKind(view.selectedEdge, edgeMenu.kind === "relation" ? "" : "relation")
        }
        AppMenuItem {
            shown: !edgeMenu.list
            text: "Turn around"
            iconSource: Theme.iconReverse
            onTriggered: view.reverseEdge(view.selectedEdge)
        }
        AppMenuItem {
            shown: !edgeMenu.list
            text: "Straighten"
            iconSource: Theme.iconCurve
            onTriggered: {
                view.checkpoint()
                view.updateEdge(view.selectedEdge, view.withSides(Object.assign({}, view.edgeOf(view.selectedEdge),
                                                                                { fromSide: "", toSide: "" })))
            }
        }
        AppMenuItem {
            text: edgeMenu.list ? "Show as an arrow" : "Show as a list item"
            iconSource: edgeMenu.list ? Theme.iconArrowRight : Theme.iconListTree
            onTriggered: view.setEdgeList(view.selectedEdge, !edgeMenu.list)
        }
        AppMenuSeparator {}
        AppMenuItem { text: "Delete"; hint: "Del"; iconSource: Theme.iconTrash; tint: Theme.danger; onTriggered: view.removeSelected() }
    }
    AppMenu {
        id: gridMenu
        property var at: ({ x: 0, y: 0 })
        AppMenuItem { text: "New node here"; iconSource: Theme.iconPlus; onTriggered: view.addNodeAt(gridMenu.at.x, gridMenu.at.y, false) }
        AppMenuItem {
            text: "New section here"
            iconSource: Theme.iconSection
            onTriggered: view.insertSection(gridMenu.at.x, gridMenu.at.y, 420, 280)
        }
        AppMenuItem { text: "New note here"; iconSource: Theme.iconNote; onTriggered: view.addNodeAt(gridMenu.at.x, gridMenu.at.y, true) }
        AppMenuSeparator { shown: view.nodeCount > 0 }
        AppMenuItem { shown: view.nodeCount > 0; text: "Select all"; hint: "Ctrl+A"; iconSource: Theme.iconGrid; onTriggered: view.selectAll() }
        AppMenuItem { shown: view.nodeCount > 0; text: "Fit everything"; iconSource: Theme.iconFit; onTriggered: view.fit(true) }
    }
    AppMenu {
        id: attachMenu
        property var choices: []
        AppMenuItem {
            shown: view.attachedTo >= 0
            text: "Not attached"
            iconSource: Theme.iconClose
            onTriggered: view.controller.setAttachment(view.resourceId, -1)
        }
        Repeater {
            model: attachMenu.choices
            AppMenuItem {
                required property var modelData
                text: modelData.name
                iconSource: Theme.resourceIcon(modelData.kind)
                tint: modelData.id === view.attachedTo ? Theme.ringDone : Theme.text
                onTriggered: view.controller.setAttachment(view.resourceId, modelData.id)
            }
        }
        AppMenuItem {
            shown: attachMenu.choices.length === 0
            enabled: false
            text: "No PDFs or presentations in this workspace"
        }
    }
    AppMenu {
        id: moreMenu
        AppMenuItem {
            text: "Copy the prompt for an AI"
            iconSource: Theme.iconCopy
            onTriggered: view.controller.copyFlowchartPrompt()
        }
        AppMenuItem {
            text: "Replace with the AI's answer (paste)"
            iconSource: Theme.iconPaste
            onTriggered: view.pasteFromClipboard()
        }
        AppMenuSeparator {}
        AppMenuItem {
            text: "Reveal in file explorer"
            iconSource: Theme.iconFolder
            onTriggered: view.controller.revealInExplorer(view.uri)
        }
    }

    // ------------------------------------------------------------------ empty, or unreadable
    Column {
        visible: view.loaded && nodeModel.count === 0 && sectionModel.count === 0 && !view.drawingSection
        anchors.centerIn: parent
        anchors.verticalCenterOffset: -30
        spacing: 10
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: "An empty flowchart"
            font.family: Theme.serifFont
            font.pixelSize: 26
            color: Theme.textMuted
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: "Double-click anywhere to start, or let an AI make one"
            font.pixelSize: 13
            color: Theme.textFaint
        }
        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: 8
            topPadding: 8
            AppButton {
                raised: true
                compact: true
                text: "1. Copy the prompt"
                onClicked: view.controller.copyFlowchartPrompt()
            }
            AppButton {
                raised: true
                compact: true
                text: "2. Paste the answer"
                onClicked: view.pasteFromClipboard()
            }
        }
    }
    Column {
        visible: view.loadError !== ""
        anchors.centerIn: parent
        width: Math.min(520, parent.width - 80)
        spacing: 12
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            text: "Can't show this flowchart"
            font.family: Theme.serifFont
            font.pixelSize: 26
            color: Theme.textMuted
        }
        ContentText {
            width: parent.width
            horizontalAlignment: Text.AlignHCenter
            content: view.loadError
            wrapMode: Text.Wrap
            font.pixelSize: 13
            color: Theme.textFaint
        }
        Row {
            anchors.horizontalCenter: parent.horizontalCenter
            spacing: 8
            AppButton { raised: true; compact: true; text: "Try again"; onClicked: view.load() }
            AppButton { compact: true; text: "Reveal in file explorer"; onClicked: view.controller.revealInExplorer(view.uri) }
        }
    }
}
