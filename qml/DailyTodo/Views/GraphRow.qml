import QtQuick
import QtQuick.Controls.impl  // IconImage
import DailyTodo.Style
import DailyTodo.Controls

// One line of a card on the resource graph: a sub-tag (it folds), a resource, or "12 more"; or, on top of a
// further column of a long card, the path of the tag that goes on there. Lines on the left show which
// tag a row is under. A resource shows its kind, how far along it is, a dot for every other tag family it is in, and
// how many resources it is linked with. A flowchart under the document it belongs to hangs from it by a
// line in the flowcharts' colour. Clicks and hover are the page's (ResourceGraphPage).
//
// What is in a row is made when it comes near the visible part, a few at a time, so opening the page
// or unfolding everything never blocks the window.
Item {
    id: row

    required property var page
    required property string key
    required property string type            // "tag", "resource", "more" or "path"
    required property int rowId
    required property int indent
    required property real rowX
    required property real rowY
    required property string name
    required property int tint
    required property int count
    required property bool open
    required property string kind
    required property bool missing
    required property string status
    required property var others
    required property var tags
    required property var byStatus
    required property string order
    required property bool nested
    required property bool last

    readonly property color ink: page.tint(tint)
    readonly property bool hovered: page.hoverKey === key
    readonly property bool lit: page.litRows[key] === true       // linked with the one pointed at, or that one
    // the one pointed at (or pinned, or just found) stands out; what it is linked with only a little
    readonly property bool strong: found || type === "resource" && (hovered || page.pinnedId === rowId)
    readonly property bool found: type === "resource" && page.foundId === rowId
    readonly property bool stands: page.pinnedId >= 0 ? lit
                                 : type === "resource" ? page.resourceStands(tags, status)
                                 : type === "tag" || type === "path" ? page.tagStands(rowId) : true

    x: rowX
    y: rowY
    width: page.graph.rowWidth
    height: page.graph.rowHeight
    opacity: arrived ? (stands ? 1 : 0.32) : 0
    property bool arrived: false
    Component.onCompleted: arrived = true
    Behavior on opacity { NumberAnimation { duration: 160 } }
    Behavior on x { enabled: row.page.settled; NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }
    Behavior on y { enabled: row.page.settled; NumberAnimation { duration: 220; easing.type: Easing.OutCubic } }

    readonly property bool near: rowY > page.nearTop && rowY < page.nearBottom
                                 && rowX > page.nearLeft && rowX < page.nearRight
    property bool wanted: near
    onNearChanged: if (near) wanted = true       // once made, it stays

    Loader {
        anchors.fill: parent
        asynchronous: true
        active: row.wanted
        sourceComponent: content
    }

    Component {
        id: content
        Item {
            Rectangle {                          // under the pointer, linked with what is, or just found
                visible: row.hovered || row.lit || row.strong
                anchors.fill: parent
                anchors.margins: 1
                anchors.leftMargin: 6 + row.indent * 18
                anchors.rightMargin: 6
                radius: 8
                color: row.strong ? Qt.alpha(row.ink, 0.24) : Qt.alpha(Theme.text, row.hovered ? 0.07 : 0.045)
                border.width: row.found || row.page.pinnedId === row.rowId && row.type === "resource" ? 1.5 : 0
                border.color: row.ink
            }
            Repeater {                           // the tags it is under
                model: row.nested ? row.indent - 1 : row.indent
                Rectangle {
                    required property int index
                    x: 21 + index * 18
                    width: 1
                    height: parent.height
                    color: Qt.alpha(row.ink, 0.32)
                }
            }

            Loader {                             // from the document above it to this flowchart
                active: row.nested
                x: 21 + (row.indent - 1) * 18
                y: -5                            // (up to the document's tile)
                sourceComponent: Item {
                    readonly property color ink: Qt.tint(Theme.panelRaised, Qt.alpha(Theme.resourceColor("flowchart"), 0.75))
                    width: 9
                    height: row.height / 2 + 6
                    clip: row.last
                    Rectangle {                  // (its bottom left corner is the bend)
                        y: -10
                        width: 30
                        height: parent.height + 10
                        radius: 7
                        color: "transparent"
                        border.width: 1.5
                        border.color: parent.ink
                        visible: row.last
                    }
                    Rectangle {                  // more flowcharts follow
                        visible: !row.last
                        width: 1.5
                        height: row.height + 5
                        color: parent.ink
                    }
                    Rectangle {
                        visible: !row.last
                        y: parent.height - 1.5
                        width: parent.width
                        height: 1.5
                        color: parent.ink
                    }
                }
            }

            // the kind of a resource / the fold of a tag
            Rectangle {
                id: mark
                visible: row.type !== "path"
                x: 12 + row.indent * 18
                anchors.verticalCenter: parent.verticalCenter
                width: 19
                height: 19
                radius: 6
                color: row.type !== "resource" ? "transparent"
                     : row.missing ? Theme.danger : Theme.resourceColor(row.kind)
                IconImage {
                    anchors.centerIn: parent
                    readonly property real size: row.type === "resource" ? 12 : 14
                    width: size
                    height: size
                    sourceSize: Qt.size(2 * size, 2 * size)
                    source: row.type === "resource" ? (row.missing ? Theme.iconWarning : Theme.resourceIcon(row.kind))
                                                    : Theme.iconChevronDown
                    color: row.type === "resource" ? "white" : row.type === "tag" ? row.ink : Theme.textFaint
                    rotation: row.type === "resource" ? 0 : row.type === "tag" ? (row.open ? 0 : -90) : (row.open ? 180 : 0)
                    Behavior on rotation { NumberAnimation { duration: 160; easing.type: Easing.OutCubic } }
                }
            }
            ContentText {
                anchors.left: row.type === "path" ? parent.left : mark.right
                anchors.leftMargin: row.type === "path" ? 14 : 9
                anchors.right: sortButton.visible ? sortButton.left : marks.left
                anchors.rightMargin: 8
                anchors.verticalCenter: parent.verticalCenter
                content: row.name
                elide: row.type === "path" ? Text.ElideLeft : Text.ElideRight
                font.pixelSize: row.type === "more" || row.type === "path" ? 12 : 13
                font.italic: row.type === "path"
                font.weight: row.type === "tag" ? Font.DemiBold : Font.Normal
                font.strikeout: row.missing
                color: row.type === "tag" ? Qt.tint(row.ink, Qt.alpha(Theme.text, 0.45))
                     : row.type !== "resource" || row.missing ? Theme.textFaint : Theme.text
            }
            GraphSortButton {
                id: sortButton
                anchors.right: parent.right
                anchors.rightMargin: row.page.sortMargin("tag")
                anchors.verticalCenter: parent.verticalCenter
                order: row.order
                near: row.hovered
                hot: row.hovered && row.page.hoverSort
            }
            Row {
                id: marks
                anchors.right: parent.right
                anchors.rightMargin: 13
                height: parent.height
                spacing: 8
                Row {                            // the other tags it has
                    visible: row.others.length > 0
                    anchors.verticalCenter: parent.verticalCenter
                    spacing: 3
                    Repeater {
                        model: row.others
                        Rectangle {
                            required property int modelData
                            width: 6
                            height: 6
                            radius: 3
                            color: row.page.tint(modelData)
                        }
                    }
                }
                StatusDot {                      // (a flowchart has no status)
                    visible: row.type === "resource" && row.kind !== "flowchart"
                    anchors.verticalCenter: parent.verticalCenter
                    status: row.type === "resource" ? row.status : "unopened"
                    size: 12
                }
                ContentText {
                    visible: row.type === "tag"
                    anchors.verticalCenter: parent.verticalCenter
                    content: row.type === "tag" ? row.page.countText(row.count, row.byStatus) : ""
                    font.pixelSize: 11
                    color: Theme.textFaint
                }
                Rectangle {                      // its links: click to see just those
                    readonly property bool hot: row.page.hoverChip && row.hovered
                    visible: row.type === "resource"
                    anchors.verticalCenter: parent.verticalCenter
                    width: row.page.chipWidth
                    height: 20
                    radius: 10
                    color: row.count === 0 ? "transparent" : Qt.alpha(hot ? row.ink : Theme.text, hot ? 0.45 : 0.08)
                    Row {
                        visible: row.count > 0
                        anchors.centerIn: parent
                        spacing: 3
                        IconImage {
                            anchors.verticalCenter: parent.verticalCenter
                            width: 9
                            height: 9
                            sourceSize: Qt.size(18, 18)
                            source: Theme.iconLink
                            color: Theme.textMuted
                        }
                        ContentText {
                            anchors.verticalCenter: parent.verticalCenter
                            content: row.count
                            font.pixelSize: 11
                            color: Theme.text
                        }
                    }
                }
            }
        }
    }
}
