import QtQuick
import DailyTodo.Style
import DailyTodo.Controls

// One entry of a notes list, for every page that has them (PDF, presentation, video): a plain note
// or a question (bold) on a quiet card, or one of a question's answers (no card: indented, hanging
// off the question by a thin line). A note or question about a highlighted passage shows the
// passage above its text. A question without an answer shows a box to type the answer in; an
// answer is edited in place. Notes and questions are edited by whoever hosts the card (edit() asks
// for it: editRequested). Right-click asks for the context menu: menuRequested.
//
// In a delegate, mark the optional roles you need as required (`required highlightId`) so the
// model fills them in.
Item {
    id: card

    required property var controller
    required property var session              // the tab's notes: takes the answers
    required property int noteId
    required property string body
    required property bool isQuestion
    required property bool answered
    required property int parentId
    property bool isGlobal: false
    property int highlightId: -1               // >= 0: about this highlighted passage
    property string quote: ""                  // ... which reads like this
    property string quoteColor: "yellow"
    property bool marked: false                // lit up (e.g. the entry that was jumped to)

    readonly property bool isAnswer: !isQuestion && parentId > 0       // (ids start at 1)
    readonly property bool needsAnswer: isQuestion && !answered
    // only a local note or question can be tied to a highlight (an answer belongs to its question)
    readonly property bool canLink: !isAnswer && !isGlobal
    readonly property bool hovered: hover.hovered
    readonly property real indent: isAnswer ? 22 : 0
    property bool editing: false               // an answer being edited in place

    signal editRequested(string kind, string text)     // kind: note | question
    signal menuRequested(point position)

    function edit() {
        if (!isAnswer) { editRequested(isQuestion ? "question" : "note", controller.toEditText(body)); return }
        editing = true
        editor.get().start(controller.toEditText(body))
    }

    readonly property real pad: isAnswer ? 6 : 10
    height: content.y + (editing && editor.item ? editor.item.height : label.implicitHeight) + pad
            + (answerBox.item ? answerBox.item.height + 10 : 0)

    HoverHandler { id: hover }

    QuietCard {
        visible: !card.isAnswer
        anchors.fill: parent
        lit: card.hovered || card.editing || (answerBox.item !== null && answerBox.item.writing)
        border.color: card.marked ? Qt.alpha(Theme.ringDone, 0.6) : lit ? Theme.hairlineStrong : Theme.hairline
        Rectangle {                             // marks the entry that was jumped to
            visible: card.marked
            anchors.fill: parent
            radius: parent.radius
            color: Qt.alpha(Theme.ringDone, 0.10)
        }
    }
    Rectangle {                                 // an answer hangs off its question by a thin line
        visible: card.isAnswer
        x: 12
        y: 2
        width: 2
        height: parent.height - 4
        radius: 1
        color: Qt.alpha(Theme.info, 0.6)
    }

    QuoteLine {
        id: quoteLine
        visible: card.quote !== ""
        x: 12
        y: 10
        width: parent.width - 24
        text: card.quote
        barColor: Theme.highlightBar(card.quoteColor)
    }

    Item {
        id: content
        x: 12 + card.indent
        y: quoteLine.visible ? quoteLine.y + quoteLine.height + 8 : card.pad
        width: parent.width - x - 12
    }
    ReferenceText {
        id: label
        visible: !card.editing
        x: content.x
        y: content.y
        width: content.width
        source: card.body
        font.pixelSize: 13
        font.bold: card.isQuestion
        baseColor: card.isAnswer ? Qt.lighter(Theme.textMuted, 1.15) : Theme.text
    }
    Lazy {                                      // editing an answer (Ctrl+Enter saves, Esc cancels)
        id: editor
        visible: card.editing
        x: content.x
        y: content.y - 2
        width: content.width
        sourceComponent: NoteTextArea {
            function start(body) {
                text = body
                grabFocus()
            }
            autoGrow: true
            placeholderText: "Edit the answer..."
            references: card.controller
            onSubmitted: {
                if (text.trim() !== "") card.session.editNote(card.noteId, text)
                card.editing = false
            }
            onCancelled: card.editing = false
        }
    }

    Loader {                                    // not answered yet: type the answer right here
        id: answerBox
        active: card.needsAnswer
        x: 12
        y: label.y + label.height + 10
        width: parent.width - x - 10
        sourceComponent: Item {
            readonly property bool writing: answerArea.activeFocus
            height: answerArea.height
            Rectangle {
                width: 2
                height: parent.height
                radius: 1
                color: Qt.alpha(Theme.info, 0.6)
            }
            NoteTextArea {
                id: answerArea
                x: 10
                width: parent.width - x
                autoGrow: true
                placeholderText: "Write an answer... (Ctrl+Enter)"
                references: card.controller
                onSubmitted: {
                    if (text.trim() !== "") card.session.addAnswer(card.noteId, text)
                }
                onCancelled: focus = false
            }
        }
    }

    ClickHandler {
        acceptedButtons: Qt.RightButton
        onTapped: (eventPoint) => card.menuRequested(eventPoint.position)
    }
}
