import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs
import DailyTodo.Style
import DailyTodo.Controls

// Settings of the active workspace, in sections: its name, its folder (moving it carries the files
// along, after a confirmation that shows what will happen), how its todos are ordered, and
// deleting it (with a confirmation step).
AppDialog {
    id: dialog

    required property var controller

    readonly property string workspaceName: {
        const w = controller.workspaces.find(w => w.id === controller.currentWorkspaceId)
        return w ? w.name : ""
    }
    readonly property bool canDelete: controller.workspaces.length > 1
    property bool confirming: false
    property string resourceFolder: controller.defaultResourceFolder()    // native path, "" = none
    property string newFolder: ""             // a folder picked to move the workspace to...
    property var moveInfo: ({})               // ...and what moving there would do (previewFolderRetarget)

    Connections {
        target: dialog.controller
        function onWorkspaceFolderChanged() { dialog.resourceFolder = dialog.controller.defaultResourceFolder() }
    }

    readonly property string name: field.text.trim()
    readonly property var sortChoices: [
        { text: "Order created", value: "created" },
        { text: "Priority first", value: "priority" },
        { text: "Group by tag", value: "tags" }
    ]

    function save() {
        if (name === "") return
        if (name !== workspaceName)
            controller.renameWorkspace(name)
        close()
    }
    function sortIndex(mode) {
        const i = sortChoices.findIndex(c => c.value === mode)
        return i >= 0 ? i : 0
    }

    width: Math.min(parent.width - 40, Math.max(480, parent.width * 0.4))

    onAboutToShow: {
        resourceFolder = controller.defaultResourceFolder()
        field.text = workspaceName
        confirming = false
        newFolder = ""
    }
    onResourceFolderChanged: newFolder = ""   // it moved (or the dialog was filled in again)
    onOpened: {
        field.forceActiveFocus()
        field.selectAll()
    }

    FolderDialog {
        id: folderDialog
        title: "New folder for the workspace"
        currentFolder: dialog.resourceFolder !== "" ? dialog.controller.fileUrl(dialog.resourceFolder) : ""
        onAccepted: {
            dialog.newFolder = dialog.controller.localPath(selectedFolder)
            dialog.moveInfo = dialog.controller.previewFolderRetarget(dialog.newFolder)
        }
    }

    // taller than the window (a small one): the content scrolls
    height: Math.min(implicitHeight, parent.height - 40)

    contentItem: ScrollView {
        id: scroll
        clip: true
        contentWidth: availableWidth
        ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
        ScrollBar.vertical: AppScrollBar {}

        ColumnLayout {
            width: scroll.availableWidth
            spacing: 18

            DialogHeader { title: "Workspace settings"; onCloseClicked: dialog.close() }

            // ---- name ----
            SettingsSection {
                title: "General"
                Layout.fillWidth: true

                ColumnLayout {
                    spacing: 6
                    Layout.fillWidth: true
                    Text { text: "Name"; font.pixelSize: 13; color: Theme.text }
                    RowLayout {
                        spacing: 8
                        AppTextField {
                            id: field
                            placeholderText: "Workspace name"
                            Layout.fillWidth: true
                            onAccepted: dialog.save()
                        }
                        AppButton {
                            text: "Save"
                            filled: true
                            enabled: dialog.name !== "" && dialog.name !== dialog.workspaceName
                            onClicked: dialog.save()
                        }
                    }
                }
            }

            // ---- folder ----
            SettingsSection {
                title: "Folder"
                note: "Where the files of this workspace's resources live, and its backups (in .backups)."
                Layout.fillWidth: true

                ColumnLayout {
                    spacing: 6
                    Layout.fillWidth: true
                    Text { text: "Workspace folder"; font.pixelSize: 13; color: Theme.text }
                    AppTextField {
                        readOnly: true
                        text: dialog.resourceFolder
                        placeholderText: "None"
                        Layout.fillWidth: true
                        onTextChanged: cursorPosition = 0      // show the start of a long path
                    }
                    RowLayout {
                        spacing: 8
                        Item { Layout.fillWidth: true }
                        AppButton {
                            text: "Open in File Explorer"
                            enabled: dialog.resourceFolder !== ""
                            onClicked: dialog.controller.openResource(dialog.resourceFolder)
                        }
                        AppButton {
                            text: "Retarget..."
                            onClicked: folderDialog.open()
                        }
                    }
                }

                // what moving the folder would do, to confirm
                ColumnLayout {
                    visible: dialog.newFolder !== ""
                    spacing: 8
                    Layout.fillWidth: true
                    Divider {}
                    ContentText {
                        content: dialog.moveInfo.ok === true
                              ? "Move the workspace folder to " + dialog.newFolder + "? "
                                + dialog.moveInfo.count + (dialog.moveInfo.count === 1 ? " file is" : " files are")
                                + " moved there and their links updated"
                                + (dialog.moveInfo.missing > 0
                                   ? " (" + dialog.moveInfo.missing + " link"
                                     + (dialog.moveInfo.missing === 1 ? "" : "s") + " whose file is missing only change)"
                                   : "")
                                + "."
                                + (dialog.moveInfo.backups > 0
                                   ? " The " + dialog.moveInfo.backups + " backup"
                                     + (dialog.moveInfo.backups === 1 ? "" : "s") + " in .backups move too."
                                   : "")
                                + " Resources outside the folder stay where they are."
                              : (dialog.moveInfo.error || "")
                        font.pixelSize: 12
                        color: dialog.moveInfo.ok === true ? Theme.textMuted : Theme.danger
                        wrapMode: Text.Wrap
                        Layout.fillWidth: true
                    }
                    DialogButtons {
                        acceptText: "Move"
                        acceptShown: dialog.moveInfo.ok === true
                        onCancelled: dialog.newFolder = ""
                        onAccepted: {
                            dialog.controller.retargetWorkspaceFolder(dialog.newFolder)
                            dialog.newFolder = ""
                        }
                    }
                }
            }

            // ---- how the todos are ordered ----
            SettingsSection {
                title: "Todos"
                note: "\"Group by tag\" puts the todos that start with the same tag together, in the order of your tag list."
                Layout.fillWidth: true

                SettingsRow {
                    label: "Timeline order"
                    AppComboBox {
                        model: dialog.sortChoices
                        currentIndex: dialog.sortIndex(dialog.controller.timelineSort)
                        onActivated: dialog.controller.setTimelineSort(currentValue)
                    }
                }
                SettingsRow {
                    label: "Show done todos last"
                    hint: "A todo you check moves to the bottom of its day"
                    AppCheckBox {
                        checked: dialog.controller.doneLast
                        onToggled: dialog.controller.setDoneLast(checked)
                    }
                }
                Divider {}
                SettingsRow {
                    label: "Backlog order"
                    AppComboBox {
                        model: dialog.sortChoices
                        currentIndex: dialog.sortIndex(dialog.controller.backlogSort)
                        onActivated: dialog.controller.setBacklogSort(currentValue)
                    }
                }
            }

            // ---- danger zone ----
            SettingsSection {
                title: "Danger zone"
                Layout.fillWidth: true

                SettingsRow {
                    visible: !dialog.confirming
                    label: "Delete this workspace"
                    hint: dialog.canDelete ? "Removes the workspace and all of its todos"
                                           : "You can't delete your only workspace"
                    AppButton {
                        enabled: dialog.canDelete
                        text: "Delete workspace"
                        textColor: Theme.danger
                        onClicked: dialog.confirming = true
                    }
                }
                RowLayout {
                    visible: dialog.confirming
                    spacing: 8
                    Label {
                        text: "This can't be undone."
                        font.pixelSize: 13
                        color: Theme.danger
                        Layout.fillWidth: true
                    }
                    AppButton {
                        text: "Cancel"
                        onClicked: dialog.confirming = false
                    }
                    AppButton {
                        text: "Delete"
                        textColor: Theme.danger
                        onClicked: {
                            dialog.controller.deleteWorkspace()
                            dialog.close()
                        }
                    }
                }
            }
        }
    }
}
