import QtQuick
import QtQuick.Controls
import QtQuick.Controls.impl    // IconImage (tinted icon)
import QtQuick.Layouts
import DailyTodo.Style
import DailyTodo.Controls

// "Today   2 OF 4 DONE": the day's name in serif, and how far along it is as a small uppercase
// label (the date itself is on the day's dial on the ruler). Today is set in bold.
RowLayout {
    id: header

    property string title                 // "Yesterday" / "Today" / "Tomorrow" / weekday name
    property string dateIso               // "2026-10-02"
    property string dateLabel             // "2 Oct"
    property bool isToday: false
    property bool isPast: false
    property bool showLateNightWarning: false
    property int done: 0
    property int total: 0
    spacing: 10

    ContentText {
        id: titleLabel
        content: header.title
        font.family: Theme.serifFont
        font.pixelSize: 17
        font.bold: header.isToday
        color: header.isPast ? Theme.textFaint : Theme.text
    }
    CapsLabel {
        visible: header.total > 0
        content: header.done === header.total ? "all done" : header.done + " of " + header.total + " done"
        color: header.done === header.total ? Theme.ringDone : header.isPast ? Theme.textFaint : Theme.textMuted
        Layout.alignment: Qt.AlignVCenter
        Layout.topMargin: 2
    }
    // Late at night "Today" is easy to mix up with "late yesterday": show a red clock.
    Loader {
        active: header.showLateNightWarning
        visible: active
        Layout.preferredWidth: 15
        Layout.preferredHeight: 15
        Layout.leftMargin: 3
        sourceComponent: IconImage {
            source: Theme.iconClockAlert
            sourceSize: Qt.size(15, 15)
            color: Theme.danger

            HoverHandler { id: lateHover }
            AppToolTip {
                text: "It's getting late, you're starting to blend days!"
                shown: lateHover.hovered
            }
        }
    }
    Item { Layout.fillWidth: true }
}
