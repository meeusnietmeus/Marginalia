import QtQuick
import QtQuick.Controls
import DailyTodo.Style
import DailyTodo.Controls

// The abbreviations of a document (`view` is its PdfViewerPage): its green highlights, in the order of
// the pages. A click on one goes to its page.
AppPopup {
    id: popup

    required property var view

    width: Math.min(Math.max(popup.view.sideWidth, 280), 360)
    height: Math.min((abbreviationsColumn.count > 0 ? abbreviationsColumn.contentHeight : none.implicitHeight)
                     + topPadding + bottomPadding, 340)

    Text {
        id: none
        visible: abbreviationsColumn.count === 0
        width: parent.width
        padding: 8
        text: "No abbreviations yet. Highlight one in green to add it."
        wrapMode: Text.Wrap
        font.pixelSize: 12
        color: Theme.textFaint
    }
    ListView {
        id: abbreviationsColumn
        anchors.fill: parent
        clip: true
        spacing: 2
        model: popup.view.abbreviations
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: AppScrollBar {}

        delegate: Item {
            id: abbr
            required property var modelData
            width: ListView.view.width - 8
            height: Math.max(36, abbrText.implicitHeight + 16)

            Rectangle {
                anchors.fill: parent
                radius: 9
                color: abbrHover.hovered ? Qt.alpha(Theme.text, 0.07) : "transparent"
            }
            Rectangle {
                x: 8
                y: 8
                width: 3
                height: parent.height - 16
                radius: 1.5
                color: Theme.highlightColor("green")
            }
            ContentText {
                id: abbrText
                x: 20
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width - x - abbrPage.width - 20
                content: abbr.modelData.text.replace(/\s+/g, " ").trim()
                wrapMode: Text.Wrap
                maximumLineCount: 3
                elide: Text.ElideRight
                font.pixelSize: 13
                color: Theme.text
            }
            CapsLabel {
                id: abbrPage
                anchors.right: parent.right
                anchors.rightMargin: 10
                anchors.verticalCenter: parent.verticalCenter
                content: "p. " + abbr.modelData.page
                color: Theme.textFaint
            }
            HoverHandler { id: abbrHover; cursorShape: Qt.PointingHandCursor }
            ClickHandler { onTapped: popup.view.goToPage(abbr.modelData.page) }
        }
    }
}
