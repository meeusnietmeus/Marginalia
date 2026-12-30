import QtQuick
import DailyTodo.Style
import DailyTodo.Controls

// The right-click menu of a todo (a TodoRow): Copy / Edit / Delete, its flags, and where it can go.
CrudMenu {
    id: menu

    required property TodoRow todoRow

    onEditTriggered: todoRow.startEdit()
    onDeleteTriggered: todoRow.remove()
    topBefore: [
        MenuIconButton {
            text: "Copy"
            iconSource: Theme.iconCopy
            onTriggered: menu.todoRow.copy()
        }
    ]

    // its flags, each a switch in its own colour
    AppMenuToggle {
        text: "Priority"
        iconSource: Theme.iconFlag
        onColor: Theme.priority
        active: menu.todoRow.priority
        onSwitched: (on) => menu.todoRow.setPriority(on)
    }
    AppMenuToggle {
        text: "In progress"
        iconSource: Theme.iconProgress
        onColor: Theme.inProgress
        active: menu.todoRow.inProgress
        onSwitched: (on) => menu.todoRow.setInProgress(on)
    }
    AppMenuSeparator {}

    AppMenuItem {
        shown: menu.todoRow.canMoveToToday
        text: "Move to today"
        iconSource: Theme.iconMoveToToday
        onTriggered: menu.todoRow.moveToToday()
    }
    // A backlog todo can only go to the timeline; a dated one to the backlog or another day.
    AppMenuItem {
        shown: !menu.todoRow.inBacklog
        text: "Move to backlog"
        iconSource: Theme.iconInbox
        onTriggered: menu.todoRow.moveToBacklog()
    }
    AppMenuItem {
        text: menu.todoRow.inBacklog ? "Move to timeline..." : "Move to..."
        iconSource: Theme.iconCalendar
        onTriggered: menu.todoRow.askForDay()
    }
}
