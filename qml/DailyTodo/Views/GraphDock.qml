import QtQuick
import QtQuick.Controls.impl  // IconImage
import DailyTodo.Style
import DailyTodo.Controls

// The toolbar of the resource graph: find a resource, the links, fold or unfold everything.
// `page` is the ResourceGraphPage.
Dock {
    id: dock

    required property var page
    readonly property string query: findField.text.trim().toLowerCase()
    readonly property var matches: {
        if (query === "") return []
        const at = n => n.name.toLowerCase().indexOf(query)
        return page.nodes.filter(n => at(n) >= 0)
                         .sort((a, b) => at(a) - at(b) || a.name.localeCompare(b.name)).slice(0, 7)
    }
    property int current: 0
    onQueryChanged: current = 0
    function choose(i) { if (matches[i]) page.goToResource(matches[i].id) }

    canvas: page
    keys: ["Click a resource", "open it",
           "Right-click a resource", "edit, progress, delete",
           "Click its link count", "show just its links, unfolded",
           "Click a tag", "fold or unfold it",
           "Hover a resource", "light up its links",
           "Drag (any mouse button)  ·  scroll", "move around  ·  zoom",
           "Esc, or click beside the cards", "show everything again"]

    // the resources found, above the bar
    Item {
        parent: dock
        visible: findField.activeFocus && dock.matches.length > 0
        anchors.bottom: parent.top
        anchors.bottomMargin: 8
        width: 420
        height: results.implicitHeight + 12
        InputBlocker {}
        Surface { anchors.fill: parent; elevation: 2; radius: 16 }
        Column {
            id: results
            x: 6
            y: 6
            width: parent.width - 12
            Repeater {
                model: dock.matches
                Item {
                    id: result
                    required property var modelData
                    required property int index
                    width: results.width
                    height: 34
                    Rectangle {
                        anchors.fill: parent
                        radius: 10
                        color: result.index === dock.current ? Qt.alpha(Theme.text, 0.08)
                             : resultHover.hovered ? Qt.alpha(Theme.text, 0.05) : "transparent"
                    }
                    KindTile {
                        x: 8
                        anchors.verticalCenter: parent.verticalCenter
                        width: 20
                        height: 20
                        kind: result.modelData.kind
                        missing: result.modelData.missing
                    }
                    ContentText {
                        x: 36
                        anchors.verticalCenter: parent.verticalCenter
                        width: parent.width - x - where.width - 18
                        content: result.modelData.name
                        elide: Text.ElideRight
                        font.pixelSize: 13
                        color: Theme.text
                    }
                    ContentText {
                        id: where
                        anchors.right: parent.right
                        anchors.rightMargin: 10
                        anchors.verticalCenter: parent.verticalCenter
                        width: Math.min(implicitWidth, 170)
                        content: result.modelData.path
                        elide: Text.ElideLeft
                        font.pixelSize: 11
                        color: dock.page.tint(result.modelData.color)
                    }
                    HoverHandler { id: resultHover; cursorShape: Qt.PointingHandCursor }
                    ClickHandler { onTapped: dock.choose(result.index) }
                }
            }
        }
    }

    Item {
        width: 32
        height: 32
        IconImage {
            anchors.centerIn: parent
            source: Theme.iconSearch
            sourceSize: Qt.size(16, 16)
            color: Theme.textMuted
        }
    }
    AppTextField {
        id: findField
        objectName: "graphFind"
        anchors.verticalCenter: parent.verticalCenter
        width: Math.max(130, Math.min(230, dock.page.width - 640))
        implicitHeight: 30
        placeholderText: "Find a resource..."
        color: dock.query !== "" && dock.matches.length === 0 ? Theme.danger : Theme.text
        Keys.onPressed: (event) => {
            switch (event.key) {
            case Qt.Key_Down: dock.current = Math.min(dock.matches.length - 1, dock.current + 1); break
            case Qt.Key_Up: dock.current = Math.max(0, dock.current - 1); break
            case Qt.Key_Return:
            case Qt.Key_Enter: dock.choose(dock.current); break
            case Qt.Key_Escape: text = ""; dock.page.takeKeys(); break
            default: return
            }
            event.accepted = true
        }
    }
    Dock.Separator {}
    DockTool {
        iconSource: Theme.iconCurve
        active: dock.page.allLinks
        tip: dock.page.allLinks ? "Links are drawn: click to only draw them on hover"
                                : "Links show on hover: click to always draw them"
        onClicked: dock.page.allLinks = !dock.page.allLinks
    }
    DockTool {
        enabled: dock.page.graph.canFold
        iconSource: dock.page.graph.allOpen ? Theme.iconShrink : Theme.iconListTree
        tip: dock.page.graph.allOpen ? "Fold everything" : "Unfold everything"
        onClicked: dock.page.foldAll(dock.page.graph.allOpen)
    }
}
