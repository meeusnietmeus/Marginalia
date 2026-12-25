import QtQuick
import QtQuick.Controls.impl  // IconImage
import DailyTodo.Style

// How the resources of an unfolded tag are sorted, on its row or card title: a clock with an arrow down
// (newest first) or up (oldest first), or A to Z. It only looks like a button: clicks and hover are the page's (ResourceGraphPage.look).
Rectangle {
    id: button

    required property string order               // "added", "oldest", "name", or "" (nothing to sort: no button)
    property bool near: false                    // the pointer is on its row
    property bool hot: false                     // ... on the button itself

    visible: order !== ""
    width: 24
    height: 22
    radius: 7
    color: hot ? Qt.alpha(Theme.text, 0.14) : "transparent"
    IconImage {
        anchors.centerIn: parent
        width: 13
        height: 13
        sourceSize: Qt.size(26, 26)
        source: button.order === "name" ? Theme.iconSortName
              : button.order === "oldest" ? Theme.iconSortOldest : Theme.iconSortAdded
        color: button.hot ? Theme.text : button.near ? Theme.textMuted : Theme.textFaint
    }
}
