import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl  // IconImage
import QtQuick.Layouts
import DailyTodo.Style
import DailyTodo.Controls

// The tags beside the resource graph, as a tree: sub-tags are folded until you open their tag, or
// type in the filter, which finds them wherever they are. Click a tag to go to it and make the rest
// step back; click it again to undo that. Under it, how far along the resources are, which picks in
// the same way. The whole panel folds down to its title. `page` is the ResourceGraphPage.
Item {
    id: panel

    required property var page
    property bool folded: false
    property var openTags: ({})                  // tag -> true
    readonly property string query: filter.text.trim().toLowerCase()

    width: folded ? foldedRow.implicitWidth + 28 : 270
    height: folded ? 44 : Math.min(maxHeight, column.implicitHeight + 28)
    property real maxHeight: 600

    function toggle(tag) {
        const next = Object.assign({}, openTags)
        if (next[tag]) delete next[tag]; else next[tag] = true
        setOpen(next)
    }
    function setOpen(next) {
        const y = list.contentY                  // (new rows would scroll it back to the top)
        openTags = next
        list.forceLayout()
        list.contentY = Math.max(0, Math.min(y, list.contentHeight - list.height))
    }
    // show where a tag is in the tree
    function revealTag(tag) {
        const next = Object.assign({}, openTags)
        for (let a = page.areaByTag[tag]; a && a.parent >= 0; a = page.areaByTag[a.parent]) next[a.parent] = true
        setOpen(next)
        const i = rows.findIndex(a => a.tag === tag)
        if (i >= 0) list.positionViewAtIndex(i, ListView.Contain)
    }
    readonly property var rows: {
        const all = page.areas
        let out
        if (query !== "") {
            out = all.filter(a => a.path.toLowerCase().indexOf(query) >= 0)
        } else {
            const shown = {}
            out = all.filter(a => shown[a.tag] = a.parent < 0 || (shown[a.parent] === true && openTags[a.parent] === true))
        }
        const loose = page.graph.untagged
        if (loose > 0 && "untagged".indexOf(query) >= 0)
            out = out.concat([{ tag: -1, name: "Untagged", path: "Untagged", depth: 0, color: -1, count: loose,
                                parent: -1, has_children: false }])
        return out
    }

    InputBlocker {}
    Surface { anchors.fill: parent; elevation: 2; radius: 18 }

    Row {
        id: foldedRow
        visible: panel.folded
        anchors.centerIn: parent
        spacing: 9
        IconImage {
            anchors.verticalCenter: parent.verticalCenter
            source: Theme.iconTag
            sourceSize: Qt.size(15, 15)
            color: Theme.textMuted
        }
        Text {
            anchors.verticalCenter: parent.verticalCenter
            text: "Tags"
            font.pixelSize: 13
            color: Theme.text
        }
    }
    HoverHandler { enabled: panel.folded; cursorShape: Qt.PointingHandCursor }
    ClickHandler { enabled: panel.folded; onTapped: panel.folded = false }

    ColumnLayout {
        id: column
        visible: !panel.folded
        anchors.fill: parent
        anchors.margins: 14
        spacing: 10

        RowLayout {
            Layout.fillWidth: true
            SectionTitle {
                text: "Tags"
                badge: panel.page.areas.length > 0 ? String(panel.page.areas.length) : ""
                size: 20
            }
            Item { Layout.fillWidth: true }
            IconButton {
                id: foldButton
                compact: true
                implicitHeight: 28
                iconSource: Theme.iconShrink
                iconSize: 13
                textColor: hovered ? Theme.text : Theme.textFaint
                onClicked: panel.folded = true
                AppToolTip { text: "Fold this away"; shown: foldButton.hovered }
            }
        }
        AppTextField {
            id: filter
            visible: panel.page.areas.length > 0
            Layout.fillWidth: true
            implicitHeight: 30
            placeholderText: "Filter tags..."
            Keys.onEscapePressed: { text = ""; panel.page.takeKeys() }
        }
        ListView {
            id: list
            objectName: "graphTagList"
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredHeight: contentHeight
            Layout.minimumHeight: Math.min(contentHeight, 60)
            clip: true
            spacing: 1
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: AppScrollBar {}
            model: panel.rows

            delegate: Item {
                id: entry
                required property var modelData
                readonly property color ink: panel.page.tint(modelData.color)
                readonly property bool selected: panel.page.focusTag === modelData.tag
                readonly property bool filtering: panel.query !== ""
                readonly property bool opened: panel.openTags[modelData.tag] === true
                width: ListView.view.width
                height: 30

                HoverHandler { id: entryHover; cursorShape: Qt.PointingHandCursor }
                ClickHandler { onTapped: panel.page.pickTag(entry.modelData.tag) }
                Rectangle {
                    anchors.fill: parent
                    radius: 9
                    color: entry.selected ? Qt.alpha(entry.ink, 0.18)
                         : entryHover.hovered ? Qt.alpha(Theme.text, 0.07) : "transparent"
                    border.color: entry.selected ? Qt.alpha(entry.ink, 0.5) : "transparent"
                }
                Item {                           // fold or unfold its sub-tags
                    id: fold
                    x: entry.filtering ? 0 : entry.modelData.depth * 15
                    width: 24
                    height: parent.height
                    visible: !entry.filtering
                    IconImage {
                        visible: entry.modelData.has_children
                        anchors.centerIn: parent
                        width: 13
                        height: 13
                        sourceSize: Qt.size(13, 13)
                        source: Theme.iconChevronDown
                        rotation: entry.opened ? 0 : -90
                        color: foldHover.hovered ? Theme.text : Theme.textFaint
                    }
                    HoverHandler { id: foldHover; enabled: entry.modelData.has_children }
                    ClickHandler {
                        enabled: entry.modelData.has_children
                        onTapped: panel.toggle(entry.modelData.tag)
                    }
                }
                Rectangle {                      // the colour: a dot, a ring for a sub-tag
                    id: swatch
                    x: entry.filtering ? 10 : fold.x + 25
                    anchors.verticalCenter: parent.verticalCenter
                    width: 9
                    height: 9
                    radius: 4.5
                    color: entry.modelData.depth === 0 ? entry.ink : "transparent"
                    border.width: entry.modelData.depth === 0 ? 0 : 1.5
                    border.color: entry.ink
                }
                Text {
                    anchors.left: swatch.right
                    anchors.leftMargin: 9
                    anchors.right: count.left
                    anchors.rightMargin: 8
                    anchors.verticalCenter: parent.verticalCenter
                    // filtered, a sub-tag shows the tag above it too
                    text: entry.filtering ? entry.modelData.path : entry.modelData.name
                    textFormat: Text.PlainText
                    elide: entry.filtering ? Text.ElideLeft : Text.ElideRight
                    font.pixelSize: 13
                    font.italic: entry.modelData.tag === -1
                    color: entry.modelData.count === 0 ? Theme.textFaint : Theme.text
                }
                CapsLabel {
                    id: count
                    anchors.right: parent.right
                    anchors.rightMargin: 10
                    anchors.verticalCenter: parent.verticalCenter
                    text: entry.modelData.count
                    color: Theme.textFaint
                }
            }
        }
        CapsLabel {
            visible: panel.page.areas.length === 0
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: "Tag resources in the library to group them here"
            color: Theme.textFaint
        }
        CapsLabel {
            visible: panel.rows.length === 0 && panel.query !== ""
            text: "No tag matches"
            color: Theme.textFaint
        }

        // how far along the resources are: click one to show only those
        CapsLabel {
            visible: panel.page.nodes.length > 0
            text: "Progress"
            color: Theme.textFaint
            font.letterSpacing: 0.8
        }
        Flow {
            visible: panel.page.nodes.length > 0
            Layout.fillWidth: true
            spacing: 6
            Repeater {
                model: panel.page.statusList
                Item {
                    id: chip
                    required property var modelData
                    readonly property bool selected: panel.page.focusStatus === modelData.key
                    readonly property int count: panel.page.statusCounts[modelData.key] || 0
                    width: chipRow.implicitWidth + 18
                    height: 26
                    Rectangle {
                        anchors.fill: parent
                        radius: height / 2
                        color: chip.selected ? Qt.alpha(Theme.statusColor(chip.modelData.key), 0.18)
                             : chipHover.hovered ? Qt.alpha(Theme.text, 0.07) : "transparent"
                        border.color: chip.selected ? Qt.alpha(Theme.statusColor(chip.modelData.key), 0.55)
                                                    : Theme.hairline
                    }
                    Row {
                        id: chipRow
                        anchors.centerIn: parent
                        spacing: 6
                        StatusDot { anchors.verticalCenter: parent.verticalCenter; status: chip.modelData.key; size: 11 }
                        Text {
                            anchors.verticalCenter: parent.verticalCenter
                            text: chip.modelData.label + "  " + chip.count
                            font.pixelSize: 11
                            color: chip.count > 0 ? Theme.text : Theme.textFaint
                        }
                    }
                    HoverHandler { id: chipHover; cursorShape: Qt.PointingHandCursor }
                    ClickHandler { onTapped: panel.page.focusStatus = chip.selected ? "" : chip.modelData.key }
                }
            }
        }
    }
}
