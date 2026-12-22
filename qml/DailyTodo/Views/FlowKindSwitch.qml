import QtQuick
import DailyTodo.Style
import DailyTodo.Controls

// The two kinds of arrow of a flowchart, side by side, the current one raised.
//   ""          a sequence: first this, then that (a solid line)
//   "relation"  this belongs to that, e.g. is a kind of it (a dashed line with an open head)
Row {
    id: kinds

    property string current: ""
    property string prefix: ""                   // before the tooltips
    property real size: 28
    signal picked(string kind)

    spacing: 2

    Repeater {
        model: [{ kind: "", icon: Theme.iconArrowRight, tip: "Sequence: first this, then that" },
                { kind: "relation", icon: Theme.iconRelation, tip: "Relation: this belongs to that, or is a kind of it" }]
        IconButton {
            id: button
            required property var modelData
            implicitWidth: kinds.size
            implicitHeight: kinds.size
            focusPolicy: Qt.NoFocus
            iconSource: modelData.icon
            active: kinds.current === modelData.kind
            textColor: active || hovered ? Theme.text : Theme.textMuted
            onClicked: kinds.picked(modelData.kind)
            AppToolTip { text: kinds.prefix + button.modelData.tip; shown: button.hovered }
        }
    }
}
