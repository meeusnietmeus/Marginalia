import QtQuick
import QtQuick.Controls
import DailyTodo.Style
import DailyTodo.Controls
import DailyTodo.Views

// The resource graph in a window of its own, for tests/test_resource_graph_page.py.
ApplicationWindow {
    id: root
    required property var controller
    Binding { target: TextLayers; property: "engine"; value: root.controller }
    readonly property Item page: thePage
    property int menuFor: -1                 // the resource whose menu was asked for
    width: 1300
    height: 800
    visible: true
    color: Theme.window
    FocusClearTapHandler { hostWindow: root }
    QtObject {
        id: actions
        function showMenu(id, item, x, y) { root.menuFor = id }
    }
    ResourceGraphPage {
        id: thePage
        anchors.fill: parent
        controller: root.controller
        actions: actions
    }
}
