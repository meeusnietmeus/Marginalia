import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import DailyTodo.Style
import DailyTodo.Controls

// What is written in a presentation at one slide besides the slide: its speaker notes and comments.
// Read-only: they belong to the .pptx.
ColumnLayout {
    id: notes

    property var slide: null                 // { notes, comments }, or null
    property int page: 1

    spacing: 10

    SectionTitle {
        Layout.fillWidth: true
        Layout.leftMargin: 14
        text: "Slide notes"
        size: 22
    }
    Flickable {
        id: slideFlick
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.leftMargin: 14
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        contentHeight: slideColumn.height
        ScrollBar.vertical: AppScrollBar {}

        // a new slide / page starts at the top of its notes
        Connections {
            target: notes
            function onPageChanged() { slideFlick.contentY = 0 }
            function onSlideChanged() { slideFlick.contentY = 0 }
        }

        CapsLabel {
            visible: notes.slide === null
            width: slideFlick.width - 10
            topPadding: 6
            wrapMode: Text.Wrap
            text: "No speaker notes or comments on this slide"
            color: Theme.textFaint
        }
        Column {
            id: slideColumn
            width: slideFlick.width - 10
            spacing: 6

            // the speaker notes, on a card like the notes above
            Item {
                visible: notes.slide !== null && notes.slide.notes !== ""
                width: parent.width
                height: speakerNotes.implicitHeight + 20
                QuietCard { anchors.fill: parent }
                ReferenceText {
                    id: speakerNotes
                    x: 12
                    y: 10
                    width: parent.width - 24
                    source: notes.slide ? notes.slide.notes : ""
                    font.pixelSize: 13
                    baseColor: Theme.text
                }
            }
            // the comments; a reply hangs off the comment before it, like an answer
            Repeater {
                model: notes.slide ? notes.slide.comments : []
                Item {
                    id: comment
                    required property var modelData
                    width: slideColumn.width
                    height: commentColumn.implicitHeight + (modelData.isReply ? 8 : 20)

                    QuietCard {
                        visible: !comment.modelData.isReply
                        anchors.fill: parent
                    }
                    Rectangle {
                        visible: comment.modelData.isReply
                        x: 12
                        y: 2
                        width: 2
                        height: parent.height - 4
                        radius: 1
                        color: Qt.alpha(Theme.info, 0.6)
                    }
                    Column {
                        id: commentColumn
                        x: comment.modelData.isReply ? 34 : 12
                        y: comment.modelData.isReply ? 4 : 10
                        width: parent.width - x - 12
                        spacing: 4
                        CapsLabel {
                            width: parent.width
                            content: comment.modelData.author !== "" ? comment.modelData.author : "Comment"
                            elide: Text.ElideRight
                            color: Theme.info
                        }
                        ReferenceText {
                            width: parent.width
                            source: comment.modelData.text
                            font.pixelSize: 13
                            baseColor: Theme.text
                        }
                    }
                }
            }
        }
    }
}
