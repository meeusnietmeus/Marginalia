import QtQuick
import QtQuick.Layouts
import DailyTodo.Style
import DailyTodo.Controls

// The middle of the tab of a web link or a Word file (`view` is its PdfViewerPage). There is nothing to
// scroll, so it shows what it is, a button to open it, and the pages that have notes (click one to
// see them).
Item {
    id: middle

    required property var view
    readonly property bool isLink: /^[A-Za-z][A-Za-z0-9+.\-]+:\S+$/.test(middle.view.uri)

    Surface {
        anchors.fill: column
        anchors.margins: -28
        radius: 22
    }
    ColumnLayout {
        id: column
        anchors.centerIn: parent
        width: Math.min(parent.width - 96, 520)
        spacing: 14

        ContentText {
            content: middle.view.title
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            maximumLineCount: 3
            elide: Text.ElideRight
            font.family: Theme.serifFont
            font.pixelSize: 26
            color: Theme.text
        }
        CapsLabel {
            content: middle.view.uri
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            elide: Text.ElideMiddle
            font.capitalization: Font.MixedCase
            font.letterSpacing: 0.4
            color: Theme.textFaint
        }
        AppButton {
            text: middle.isLink ? "Open link" : "Open file"
            filled: true
            Layout.alignment: Qt.AlignHCenter
            onClicked: middle.view.controller.openResource(middle.view.uri)
        }
        Divider { Layout.topMargin: 6 }
        ContentText {
            content: "This resource has no pages to scroll. Type a page number above to see the "
                  + "notes of that page; a new note asks for its page."
            Layout.fillWidth: true
            horizontalAlignment: Text.AlignHCenter
            wrapMode: Text.Wrap
            font.pixelSize: 13
            color: Theme.textMuted
        }
        CapsLabel {
            visible: noted.count > 0
            text: "Pages with notes"
            Layout.topMargin: 4
            Layout.alignment: Qt.AlignHCenter
        }
        Flow {
            Layout.fillWidth: true
            spacing: 6
            Repeater {
                id: noted
                model: middle.view.session ? middle.view.session.notedPages : []
                delegate: AppButton {
                    required property var modelData
                    compact: true
                    text: "p. " + modelData.page + "  (" + modelData.count + ")"
                    active: modelData.page === middle.view.currentPage
                    onClicked: middle.view.goToPage(modelData.page)
                }
            }
        }
    }
}
