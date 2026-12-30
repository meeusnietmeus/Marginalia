import QtQuick
import QtQuick.Controls
import DailyTodo.Style
import DailyTodo.Controls

// The page and view controls of a document (`view` is its PdfViewerPage), floating over the top of it:
// out of sight until the pointer comes near the top edge. (A document without pages to show, the notes
// tab of a web link, keeps it in view: that is where the page is typed.)
Item {
    id: bar

    required property var view
    readonly property bool shown: !view.hasDocument || zoneHover.hovered || barHover.hovered
                                  || pageField.activeFocus

    height: 76
    HoverHandler { id: zoneHover }

    // some buttons that belong together, sunk into the bar, after a thin divider
    component Group: Row {
        id: group
        default property alias buttons: tools.data
        property bool divided: true
        spacing: 14
        Divider {
            visible: group.divided
            upright: true
            anchors.verticalCenter: parent.verticalCenter
            height: 20
            color: Theme.hairlineStrong
        }
        Item {
            width: tools.width + 8
            height: 34
            Well { anchors.fill: parent; radius: height / 2 }
            Row { id: tools; anchors.centerIn: parent; spacing: 2 }
        }
    }
    component Tool: IconButton {
        compact: true
        implicitWidth: 26
        implicitHeight: 26
    }
    component TextTool: AppButton {
        compact: true
        implicitHeight: 26
        font.pixelSize: 12
    }

    Item {
        anchors.horizontalCenter: parent.horizontalCenter
        y: bar.shown ? 12 : -4
        width: groups.implicitWidth + 24
        height: groups.implicitHeight + 16
        opacity: bar.shown ? 1 : 0
        visible: opacity > 0
        Behavior on opacity { NumberAnimation { duration: Theme.listEnterDuration; easing.type: Easing.OutCubic } }
        Behavior on y { NumberAnimation { duration: Theme.listEnterDuration; easing.type: Easing.OutCubic } }

        GlassPanel {                                   // no backdrop: a solid face
            anchors.fill: parent
            radius: height / 2
        }
        HoverHandler { id: barHover }

        Row {
            id: groups
            anchors.centerIn: parent
            spacing: 14

            Row {
                height: 34
                spacing: 8
                CapsLabel {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "Page"
                }
                AppTextField {
                    id: pageField
                    anchors.verticalCenter: parent.verticalCenter
                    width: 46
                    implicitHeight: 28
                    font.pixelSize: 12
                    font.bold: true
                    horizontalAlignment: TextInput.AlignHCenter
                    leftPadding: 4
                    rightPadding: 4
                    validator: IntValidator { bottom: 1; top: bar.view.maxPage }
                    inputMethodHints: Qt.ImhDigitsOnly
                    text: bar.view.currentPage
                    onAccepted: {
                        bar.view.goToPage(parseInt(text))
                        focus = false
                    }
                    onActiveFocusChanged: {
                        if (!activeFocus) text = bar.view.currentPage
                        else selectAll()
                    }
                    Connections {
                        target: bar.view
                        function onCurrentPageChanged() {
                            if (!pageField.activeFocus) pageField.text = bar.view.currentPage
                        }
                    }
                    // Wheel down = next page, wheel up = previous page.
                    WheelHandler {
                        onWheel: (event) => bar.view.goToPage(bar.view.currentPage + (event.angleDelta.y < 0 ? 1 : -1))
                    }
                }
                CapsLabel {
                    visible: bar.view.hasDocument
                    anchors.verticalCenter: parent.verticalCenter
                    content: "of " + bar.view.pageCount
                }
            }

            Group {
                visible: bar.view.hasDocument && !bar.view.textLayout
                TextTool {
                    text: Math.round(bar.view.zoom * 100) + "%"
                    textColor: Theme.textMuted
                    tip: "Back to 100%"
                    onClicked: bar.view.resetZoom()
                }
                Tool {
                    visible: !bar.view.reading                  // (reading mode has its own width)
                    iconSource: bar.view.wide ? Theme.iconShrink : Theme.iconExpand
                    active: bar.view.wide
                    tip: bar.view.wide ? "Narrower" : "Wider"
                    onClicked: bar.view.wide = !bar.view.wide
                }
            }
            Group {
                visible: bar.view.hasDocument && !bar.view.textLayout
                Tool {
                    iconSource: Theme.iconMoon
                    active: bar.view.dark
                    tip: bar.view.dark ? "Light pages" : "Dark pages"
                    onClicked: bar.view.dark = !bar.view.dark
                }
            }
            Group {                                             // full screen, only the document
                visible: bar.view.hasDocument
                Tool {
                    iconSource: Theme.iconReading
                    active: bar.view.reading
                    tip: bar.view.reading ? "Leave reading mode (Esc)" : "Reading mode (R)"
                    onClicked: bar.view.setReading(!bar.view.reading)
                }
            }
            Group {                                             // what reading mode can do
                visible: bar.view.reading
                divided: false
                TextTool {
                    text: bar.view.readingText ? "Pages" : "Text"
                    tip: bar.view.readingText ? "Show the pages (T)" : "Only the text, reflowed (T)"
                    onClicked: bar.view.setReadingText(!bar.view.readingText)
                }
                TextTool {
                    text: "Focus"
                    active: bar.view.readingHaze
                    tip: "Haze what is below the pointer (F)"
                    onClicked: bar.view.readingHaze = !bar.view.readingHaze
                }
                TextTool {
                    visible: bar.view.textLayout
                    text: "A−"
                    tip: "Smaller text (Ctrl + wheel)"
                    onClicked: bar.view.setReadingSize(bar.view.readingSize - 2)
                }
                TextTool {
                    visible: bar.view.textLayout
                    text: "A+"
                    tip: "Bigger text (Ctrl + wheel)"
                    onClicked: bar.view.setReadingSize(bar.view.readingSize + 2)
                }
                TextTool {
                    text: bar.view.readingTone.charAt(0).toUpperCase() + bar.view.readingTone.slice(1)
                    tip: "Dark, sepia or light"
                    onClicked: bar.view.cycleTone()
                }
            }
        }
    }
}
