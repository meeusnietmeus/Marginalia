import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl  // IconImage
import DailyTodo.Style
import DailyTodo.Controls

// The bookmarks of a document (`view` is its PdfViewerPage): pages marked with a title, with a field
// on top to bookmark the page that is showing. A click on one goes to its page; right-click renames or
// removes it.
AppPopup {
    id: popup

    required property var view

    // open with the field ready to name a bookmark for the page that is showing
    function show() {
        newBookmark.text = ""
        open()
        newBookmark.forceActiveFocus()
    }
    function add() {
        if (newBookmark.text.trim() === "") return
        popup.view.session.addBookmark(popup.view.currentPage, newBookmark.text)
        newBookmark.text = ""
    }

    width: Math.min(Math.max(popup.view.sideWidth, 300), 380)
    height: Math.min(newBookmark.height + 10 + bookmarksView.contentHeight
                     + (popup.view.bookmarkList.length === 0 ? emptyBookmarks.implicitHeight + 8 : 0)
                     + topPadding + bottomPadding, 380)
    padding: 8
    focus: true

    AppTextField {
        id: newBookmark
        width: parent.width
        implicitHeight: 34
        font.pixelSize: 13
        placeholderText: "Bookmark page " + popup.view.currentPage + "... (Enter)"
        onAccepted: popup.add()
    }
    Text {
        id: emptyBookmarks
        visible: popup.view.bookmarkList.length === 0
        y: newBookmark.height + 12
        width: parent.width
        leftPadding: 8
        text: "No bookmarks yet. Name the page above to add one."
        wrapMode: Text.Wrap
        font.pixelSize: 12
        color: Theme.textFaint
    }
    ListView {
        id: bookmarksView
        y: newBookmark.height + 10
        width: parent.width
        height: parent.height - y
        clip: true
        spacing: 2
        model: popup.view.bookmarkList
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: AppScrollBar {}

        delegate: Item {
            id: mark
            required property var modelData
            readonly property bool here: modelData.page === popup.view.currentPage
            property bool editing: false
            width: ListView.view.width - 8
            height: 36

            function startEdit() {
                renameField.text = modelData.title
                editing = true
                renameField.forceActiveFocus()
                renameField.selectAll()
            }
            function saveEdit() {
                if (renameField.text.trim() !== "" && renameField.text.trim() !== modelData.title)
                    popup.view.session.renameBookmark(modelData.id, renameField.text)
                editing = false
            }

            Rectangle {
                anchors.fill: parent
                radius: 9
                color: markHover.hovered ? Qt.alpha(Theme.text, 0.07)
                     : mark.here ? Qt.alpha(Theme.text, 0.04) : "transparent"
            }
            IconImage {
                x: 8
                anchors.verticalCenter: parent.verticalCenter
                source: mark.here ? Theme.iconBookmarkFilled : Theme.iconBookmark
                sourceSize: Qt.size(14, 14)
                color: mark.here ? Theme.accentHover : Theme.textMuted
            }
            ContentText {
                visible: !mark.editing
                x: 30
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width - x - markPage.width - 20
                content: mark.modelData.title
                elide: Text.ElideRight
                font.pixelSize: 13
                font.weight: mark.here ? Font.DemiBold : Font.Normal
                color: Theme.text
            }
            AppTextField {
                id: renameField
                visible: mark.editing
                x: 26
                anchors.verticalCenter: parent.verticalCenter
                width: parent.width - x - markPage.width - 16
                implicitHeight: 30
                font.pixelSize: 13
                onAccepted: mark.saveEdit()
                onActiveFocusChanged: if (!activeFocus && mark.editing) mark.saveEdit()
                Keys.onEscapePressed: (event) => {
                    mark.editing = false
                    newBookmark.forceActiveFocus()
                    event.accepted = true
                }
            }
            CapsLabel {
                id: markPage
                anchors.right: parent.right
                anchors.rightMargin: 10
                anchors.verticalCenter: parent.verticalCenter
                content: "p. " + mark.modelData.page
                color: Theme.textFaint
            }
            HoverHandler { id: markHover; cursorShape: Qt.PointingHandCursor }
            ClickHandler {
                enabled: !mark.editing
                onTapped: popup.view.goToPage(mark.modelData.page)
            }
            ClickHandler {
                enabled: !mark.editing
                acceptedButtons: Qt.RightButton
                onTapped: (eventPoint) => {
                    bookmarkMenu.mark = mark
                    bookmarkMenu.popup(mark, eventPoint.position.x, eventPoint.position.y)
                }
            }
        }
    }
    CrudMenu {
        id: bookmarkMenu
        property Item mark: null
        onEditTriggered: if (mark) mark.startEdit()
        onDeleteTriggered: if (mark) popup.view.session.deleteBookmark(mark.modelData.id)
    }
}
