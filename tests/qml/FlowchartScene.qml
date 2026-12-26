import QtQuick
import QtQuick.Controls
import DailyTodo.Style
import DailyTodo.Controls
import DailyTodo.Views

// A flowchart's page in a window of its own, for tests/test_flowchart_page.py.
ApplicationWindow {
    id: root
    required property var controller
    Binding { target: TextLayers; property: "engine"; value: root.controller }
    readonly property Item page: thePage
    width: 1100
    height: 760
    visible: true
    color: Theme.window
    FocusClearTapHandler { hostWindow: root }
    FlowchartPage {
        id: thePage
        anchors.fill: parent
        controller: root.controller
        actions: null
        title: "Chart"
    }
}
