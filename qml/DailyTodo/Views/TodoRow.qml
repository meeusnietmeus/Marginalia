import QtQuick
import QtQuick.Controls.impl  // IconImage
import QtQuick.Layouts
import DailyTodo.Style
import DailyTodo.Controls

// One todo: checkbox, text (right-click: TodoMenu), inline editor and row actions. A priority todo
// has an ember flag in front of its text; one in progress a half-filled amber checkbox.
// Only what every row shows is made with it: the menu, the editor and the calendar are made when
// they are first used (see Lazy). A day scrolling into view makes all its rows at once.
RowLayout {
    id: row

    required property var controller
    property var todo: ({ id: -1, text: "", done: false, priority: false, inProgress: false })
    property bool muted: false             // e.g. a past day: dimmer text
    property bool canMoveToToday: false
    property bool inBacklog: false         // a todo without a date: the menu offers the opposite move

    readonly property bool priority: todo.priority === true
    readonly property bool inProgress: todo.inProgress === true && !todo.done
    property bool editing: false
    readonly property bool menuOpen: (menu.item !== null && menu.item.visible)
                                     || (picker.item !== null && picker.item.opened)

    // What can be done with the todo (TodoMenu, the checkbox, the editor).
    function setDone(done) { controller.setDone(todo.id, done) }
    function setPriority(on) { controller.setPriority(todo.id, on) }
    function setInProgress(on) { controller.setInProgress(todo.id, on) }
    function copy() { controller.copyText(controller.toEditText(todo.text)) }
    function remove() { controller.deleteTodo(todo.id) }
    function moveToToday() { controller.moveToToday(todo.id) }
    function moveToBacklog() { controller.moveToBacklog(todo.id) }
    function askForDay() {
        const range = controller.timelineRange()
        picker.get().ask(null, range.min, range.max)
    }
    function startEdit() {
        editing = true
        editor.get().start(controller.toEditText(todo.text))
    }

    Layout.fillWidth: true
    spacing: 4

    // The row now shows another todo (one above it went away): an edit doesn't move along.
    readonly property int todoId: todo.id
    onTodoIdChanged: editing = false

    AppCheckBox {
        checked: row.todo.done
        inProgress: row.inProgress
        onToggled: row.setDone(checked)
    }

    // a priority: an ember flag in front of the text
    Loader {
        active: row.priority && !row.editing
        visible: active
        Layout.alignment: Qt.AlignVCenter
        Layout.leftMargin: 2
        sourceComponent: IconImage {
            source: Theme.iconFlag
            sourceSize: Qt.size(13, 13)
            color: row.todo.done ? Qt.alpha(Theme.priority, 0.45) : Theme.priority
        }
    }

    // ---- normal view ----
    ReferenceText {
        id: label
        visible: !row.editing
        Layout.fillWidth: true
        source: row.todo.text
        font.pixelSize: 14
        font.weight: row.priority && !row.todo.done ? Font.DemiBold : Font.Normal
        font.strikeout: row.todo.done
        baseColor: row.todo.done ? Theme.textDone
                 : row.muted ? Theme.textMuted : Theme.text

        ClickHandler {
            acceptedButtons: Qt.RightButton
            onTapped: (eventPoint) => menu.get().popup(label, eventPoint.position)
        }
    }

    Lazy { id: menu; sourceComponent: TodoMenu { todoRow: row } }
    Lazy {                                     // the calendar for "Move to..."
        id: picker
        sourceComponent: DatePicker {
            title: "Move to which day?"
            onPicked: (payload, iso) => row.controller.moveToTimeline(row.todo.id, iso)
        }
    }

    // ---- edit view ----
    // Multiline and growable: Enter saves, Shift+Enter starts a new line, Esc cancels.
    Lazy {
        id: editor
        visible: row.editing
        Layout.fillWidth: true
        sourceComponent: RowLayout {
            spacing: row.spacing
            property string original           // what it started with: saved only when that changed

            function start(text) {
                original = text
                field.text = text
                field.grabFocus()
                field.selectAll()
            }
            function save() {
                const text = field.text.trim()
                row.editing = false
                if (text !== "" && text !== original) row.controller.editTodo(row.todo.id, text)
            }

            NoteTextArea {
                id: field
                Layout.fillWidth: true
                lines: 1
                autoGrow: true
                enterSubmits: true
                references: row.controller
                onSubmitted: parent.save()
                onCancelled: row.editing = false
            }
            IconButton {
                filled: true
                iconSource: Theme.iconCheck
                onClicked: parent.save()
            }
            IconButton {
                iconSource: Theme.iconCancel
                onClicked: row.editing = false
            }
        }
    }

    // ---- row actions ----
    // A missed todo: a quiet "Today" chip that appears while the row is hovered.
    Loader {
        active: row.canMoveToToday && !row.editing
        visible: active
        Layout.alignment: Qt.AlignVCenter
        sourceComponent: Rectangle {
            implicitWidth: chipRow.implicitWidth + 16
            implicitHeight: 24
            radius: height / 2
            color: Qt.alpha(Theme.warning, chipHover.hovered ? 0.2 : 0.1)
            border.width: 1
            border.color: Qt.alpha(Theme.warning, chipHover.hovered ? 0.7 : 0.35)
            opacity: rowHover.hovered || chipHover.hovered || row.menuOpen ? 1 : 0
            Behavior on opacity { NumberAnimation { duration: 140; easing.type: Easing.OutCubic } }
            Behavior on color { ColorAnimation { duration: 120 } }

            Row {
                id: chipRow
                anchors.centerIn: parent
                spacing: 5
                IconImage {
                    anchors.verticalCenter: parent.verticalCenter
                    source: Theme.iconMoveToToday
                    sourceSize: Qt.size(13, 13)
                    color: Theme.warning
                }
                CapsLabel {
                    anchors.verticalCenter: parent.verticalCenter
                    text: "Today"
                    color: Theme.warning
                }
            }
            HoverHandler { id: chipHover; cursorShape: Qt.PointingHandCursor }
            ClickHandler { onTapped: row.moveToToday() }
        }
    }
    HoverHandler { id: rowHover }
}
