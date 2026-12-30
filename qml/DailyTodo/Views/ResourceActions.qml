import QtQuick
import DailyTodo.Style
import DailyTodo.Controls

// What can be done to a resource, wherever it is shown: its context menu (Edit, Delete, Open link /
// Reveal in file explorer) and the dialogs those open. One of these lives in the window (Main.qml)
// and is handed to everything that shows resources: the library, "Jump back in", and the
// Connections of a resource's own tab. So the menu is the same everywhere, and there is one
// edit dialog and one "delete?" dialog for the whole app.
//
//   actions.showMenu(resourceId, item, x, y)   right-click on a resource (x, y in item's coordinates)
//   actions.create()                           the "New resource" dialog
//   actions.importFiles(paths)                 the "Import files" dialog, with these files (or empty)
//   actions.edit(resourceId)                   the edit dialog (also: a file that went missing)
Item {
    id: actions

    required property var controller

    // the resource the menu is open for (-1: none), e.g. to keep its card lit meanwhile
    readonly property bool menuOpen: menu.item !== null && menu.item.visible
    readonly property int menuResourceId: menuOpen ? info.id : -1
    property var info: ({ id: -1, uri: "", isPath: false })    // that resource

    signal edited(int resourceId, string name)    // renamed / changed: open tabs show the new name

    function showMenu(resourceId, item, x, y) {
        const found = controller.resourceInfo(resourceId)
        if (found.id === undefined) return
        info = found
        menu.get().popup(item, x, y)
    }
    function create() { dialog.get().openNew() }
    function importFiles(paths) { bulkImport.get().openWith(paths || []) }
    function edit(resourceId) {
        const r = controller.resourceInfo(resourceId)
        if (r.id !== undefined) dialog.get().openFor(r.id, r.uri, r.isPath, r.tagIds, r.name)
    }
    function remove(resourceId) {
        const r = controller.resourceInfo(resourceId)
        if (r.id !== undefined) confirmDelete.get().ask(r.id, controller.deleteResourceWarning(r.id, r.name))
    }

    // Each made when it is first needed.
    Lazy {
        id: menu
        sourceComponent: CrudMenu {
            onEditTriggered: actions.edit(actions.info.id)
            onDeleteTriggered: actions.remove(actions.info.id)

            // a link opens in its program, a file can be shown in the file explorer
            AppMenuItem {
                shown: !actions.info.isPath
                text: "Open link"
                iconSource: Theme.iconExternal
                onTriggered: {
                    actions.controller.openResource(actions.info.uri)
                    actions.controller.touchResource(actions.info.id)
                }
            }
            AppMenuItem {
                shown: actions.info.isPath
                text: "Reveal in file explorer"
                iconSource: Theme.iconFolder
                onTriggered: actions.controller.revealInExplorer(actions.info.uri)
            }

            // how far along it is (the graph shows it); "Not opened" turns into "Opened" by itself.
            // A flowchart has no such thing.
            AppMenuSeparator { shown: actions.info.kind !== "flowchart" }
            Repeater {
                model: actions.controller.statuses()
                StatusMenuItem {
                    required property var modelData
                    shown: actions.info.kind !== "flowchart"
                    status: modelData.key
                    text: modelData.label
                    current: actions.info.status === modelData.key
                    onTriggered: actions.controller.setResourceStatus(actions.info.id, modelData.key)
                }
            }
        }
    }
    Lazy {
        id: bulkImport
        sourceComponent: BulkImportDialog {
            controller: actions.controller
        }
    }
    Lazy {
        id: dialog
        sourceComponent: ResourceDialog {
            controller: actions.controller
            offerImport: true
            onImportRequested: { close(); actions.importFiles([]) }
            onCreateRequested: (uri, name, tagIds, moveFile) =>
                actions.controller.addResource(uri, name, tagIds, moveFile)
            onUpdateRequested: (id, uri, name, tagIds) => {
                actions.controller.updateResource(id, uri, name, tagIds)
                actions.edited(id, name)
            }
        }
    }
    Lazy {
        id: confirmDelete
        sourceComponent: ConfirmDialog {
            title: "Delete resource?"
            onConfirmed: (id) => actions.controller.deleteResource(id)
        }
    }
}
