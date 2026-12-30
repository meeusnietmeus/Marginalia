import QtQuick
import DailyTodo.Style
import DailyTodo.Controls

// The right-click menu of an entry in a list of notes: edit, delete and, for a question, copy it for
// an LLM. One menu serves every entry (openFor); `entry` is the EntryCard it was opened on. What else
// can be done with it is up to the page (AppMenuItems, and ConvertItem: note <-> question).
CrudMenu {
    id: menu

    required property var controller
    required property var session
    property Item entry
    readonly property bool isAnswer: entry !== null && entry.isAnswer
    readonly property bool isQuestion: entry !== null && entry.isQuestion

    // `position` is in the entry's own coordinates.
    function openFor(card, position) {
        entry = card
        const p = card.mapToItem(parent, position.x, position.y)
        popup(p.x, p.y)
    }

    // A note can become a question, an unanswered question a note; answers stay answers.
    component ConvertItem: AppMenuItem {
        required property EntryMenu of
        shown: of.entry !== null && !of.isAnswer && !(of.isQuestion && of.entry.answered)
        text: of.isQuestion ? "Convert to note" : "Convert to question"
        onTriggered: of.session.setQuestion(of.entry.noteId, !of.isQuestion)
    }

    onEditTriggered: entry.edit()
    onDeleteTriggered: session.deleteNote(entry.noteId)
    topBefore: [
        MenuIconButton {
            visible: menu.isQuestion
            text: "Copy question for an LLM"
            iconSource: Theme.iconCopy
            onTriggered: menu.controller.copyQuestionForLlm(menu.entry.body, menu.entry.quote)
        }
    ]
}
