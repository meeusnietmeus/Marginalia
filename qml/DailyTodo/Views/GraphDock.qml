import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl  // IconImage
import DailyTodo.Style
import DailyTodo.Controls

// The one toolbar of the resource graph, at the bottom like the flowcharts' (FlowDock): find a
// resource, the links, fold or unfold everything, the zoom, and the mouse and keys on request.
// `page` is the ResourceGraphPage.
Item {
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

    width: row.implicitWidth + 12
    height: 44

    InputBlocker {}
    Surface { anchors.fill: parent; elevation: 2; radius: height / 2 }

    component Tool: IconButton {
        id: tool
        property string tip
        implicitWidth: 32
        implicitHeight: 32
        focusPolicy: Qt.NoFocus
        textColor: hovered || active ? Theme.text : Theme.textMuted
        AppToolTip { text: tool.tip; shown: tool.hovered && tool.tip !== "" }
    }
    component Divider: Item {
        width: 13
        height: 32
        Rectangle { anchors.centerIn: parent; width: 1; height: 18; color: Theme.hairlineStrong }
    }

    // the resources found, above the bar
    Item {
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
                    Text {
                        x: 36
                        anchors.verticalCenter: parent.verticalCenter
                        width: parent.width - x - where.width - 18
                        text: result.modelData.name
                        textFormat: Text.PlainText
                        elide: Text.ElideRight
                        font.pixelSize: 13
                        color: Theme.text
                    }
                    Text {
                        id: where
                        anchors.right: parent.right
                        anchors.rightMargin: 10
                        anchors.verticalCenter: parent.verticalCenter
                        width: Math.min(implicitWidth, 170)
                        text: result.modelData.path
                        textFormat: Text.PlainText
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

    Row {
        id: row
        anchors.centerIn: parent
        spacing: 2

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
        Divider {}
        Tool {
            iconSource: Theme.iconCurve
            active: dock.page.allLinks
            tip: dock.page.allLinks ? "Links are drawn: click to only draw them on hover"
                                    : "Links show on hover: click to always draw them"
            onClicked: dock.page.allLinks = !dock.page.allLinks
        }
        Tool {
            enabled: dock.page.graph.canFold
            iconSource: dock.page.graph.allOpen ? Theme.iconShrink : Theme.iconListTree
            tip: dock.page.graph.allOpen ? "Fold all sub-tags" : "Unfold all sub-tags"
            onClicked: dock.page.foldAll(dock.page.graph.allOpen)
        }
        Divider {}
        Tool {
            iconSource: Theme.iconZoomOut
            tip: "Zoom out"
            onClicked: dock.page.zoomAt(dock.page.viewCentre, 1 / 1.2)
        }
        AppButton {
            id: zoomLabel
            compact: true
            implicitHeight: 32
            implicitWidth: 52
            leftPadding: 0
            rightPadding: 0
            focusPolicy: Qt.NoFocus
            text: Math.round(dock.page.zoom * 100) + "%"
            textColor: hovered ? Theme.text : Theme.textMuted
            onClicked: dock.page.zoomAt(dock.page.viewCentre, 1 / dock.page.zoom)
            AppToolTip { text: "Back to 100%"; shown: zoomLabel.hovered }
        }
        Tool {
            iconSource: Theme.iconZoomIn
            tip: "Zoom in"
            onClicked: dock.page.zoomAt(dock.page.viewCentre, 1.2)
        }
        Tool {
            iconSource: Theme.iconFit
            tip: "Fit everything"
            onClicked: dock.page.fit(true)
        }
        Divider {}
        Tool {
            id: helpButton
            iconSource: Theme.iconHelp
            tip: help.visible ? "" : "Mouse and keys"
            active: help.visible
            onClicked: help.visible ? help.close() : help.open()

            Popup {
                id: help
                x: helpButton.width - width + 6
                y: -height - 16
                padding: 18
                focus: true
                closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
                background: Surface { elevation: 2; radius: 16 }
                contentItem: Grid {
                    columns: 2
                    columnSpacing: 22
                    rowSpacing: 8
                    Repeater {
                        model: ["Click a resource", "open it",
                                "Right-click a resource", "edit, progress, delete",
                                "Click its link count", "show just its links, unfolded",
                                "Click a tag", "fold or unfold it",
                                "Hover anything", "light up its links",
                                "Drag (any mouse button)  ·  scroll", "move around  ·  zoom",
                                "Esc, or click beside the cards", "show everything again"]
                        Text {
                            required property int index
                            required property string modelData
                            text: modelData
                            font.pixelSize: 12
                            color: index % 2 === 0 ? Theme.text : Theme.textMuted
                        }
                    }
                }
            }
        }
    }
}
