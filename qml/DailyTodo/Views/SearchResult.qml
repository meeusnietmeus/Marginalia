import QtQuick
import DailyTodo.Style
import DailyTodo.Controls

// One result of the search overlay: what was found with the matches coloured, and under it what it is
// and where. Lists reuse these, so nothing here keeps a state of its own.
Item {
    id: result

    required property string key
    required property string kind                // see core/search_index.py: FILTER_OF
    required property string body
    required property string resource
    required property string resourceKind
    required property bool missing
    required property string place
    required property string about
    required property string tint
    required property string status
    required property int more
    property bool current: false

    signal clicked()
    signal moreClicked()

    readonly property bool named: kind === "resource" || kind === "tag"
    readonly property bool marked: kind === "highlight" || kind === "annotated"
    readonly property var names: ({ note: "Note", question: "Question", answer: "Answer", highlight: "Highlight",
                                    annotated: "Annotated", text: "Text", bookmark: "Bookmark", tag: "Tag", todo: "Todo" })
    readonly property color kindColor: kind === "question" ? Theme.accentHover : kind === "answer" ? Theme.info
                                     : kind === "todo" ? Theme.inProgress : Theme.textMuted

    height: column.height + 22

    Rectangle {
        anchors.fill: parent
        anchors.bottomMargin: 2
        radius: 14
        color: result.current ? Qt.alpha(Theme.text, 0.10) : hover.hovered ? Qt.alpha(Theme.text, 0.045) : "transparent"
        border.color: result.current ? Theme.hairlineStrong : "transparent"
    }
    HoverHandler { id: hover; cursorShape: Qt.PointingHandCursor }
    ClickHandler { onTapped: result.clicked() }

    // the kind of the resource it is in; a tag or a todo has an icon of its own
    KindTile {
        visible: result.resourceKind !== ""
        x: 14
        y: 12
        width: 26
        height: 26
        kind: result.resourceKind
        missing: result.missing
    }
    IconButton {
        visible: result.resourceKind === ""
        enabled: false
        opacity: 1
        x: 13
        y: 11
        compact: true
        iconSource: result.kind === "tag" ? Theme.iconTag : Theme.iconCalendar
        textColor: Theme.textMuted
    }

    Column {
        id: column
        x: 54
        y: 10
        width: parent.width - x - 16
        spacing: 5

        // an answer's question, or the passage a note is about
        Item {
            visible: result.about !== "" && result.kind !== "tag"
            width: parent.width
            height: aboutText.implicitHeight
            Rectangle {
                visible: result.tint !== ""
                width: 3
                height: parent.height
                radius: 1.5
                color: Theme.highlightBar(result.tint)
            }
            Text {
                id: aboutText
                x: result.tint !== "" ? 10 : 0
                width: parent.width - x
                text: (result.kind === "answer" ? "Re: " : "") + result.about
                textFormat: Text.PlainText
                elide: Text.ElideRight
                font.pixelSize: 12
                font.italic: true
                color: Theme.textFaint
            }
        }
        Item {
            width: parent.width
            height: bodyText.height
            Rectangle {
                visible: result.marked
                width: 3
                height: parent.height
                radius: 1.5
                color: Theme.highlightBar(result.tint)
            }
            Text {
                id: bodyText
                x: result.marked ? 12 : 0
                width: parent.width - x
                text: result.body
                textFormat: Text.StyledText
                wrapMode: Text.Wrap
                maximumLineCount: result.named ? 1 : 2
                elide: Text.ElideRight
                lineHeight: 1.12
                font.family: result.named ? Theme.serifFont : Qt.application.font.family
                font.pixelSize: result.named ? 16 : 14
                color: result.kind === "text" ? Qt.lighter(Theme.textMuted, 1.2) : Theme.text
            }
        }
        Row {
            spacing: 8
            width: parent.width
            CapsLabel {
                id: kindLabel
                visible: text !== ""
                text: result.kind === "text" && result.resourceKind === "flowchart" ? "Node" : result.names[result.kind] || ""
                color: result.kindColor
            }
            CapsLabel {
                id: statusLabel
                visible: text !== "" && (result.kind === "question" || result.status === "done")
                text: result.status
                color: result.status === "open" ? Theme.warning : Theme.ringDone
            }
            Text {
                visible: text !== ""
                width: Math.min(implicitWidth, Math.max(40, parent.width - kindLabel.width - placeLabel.width
                                - (statusLabel.visible ? statusLabel.width + 8 : 0) - (moreLabel.visible ? moreLabel.width + 8 : 0) - 24))
                anchors.verticalCenter: placeLabel.verticalCenter
                text: result.kind === "resource" ? "" : result.kind === "tag" ? result.about : result.resource
                textFormat: Text.PlainText
                elide: Text.ElideRight
                font.pixelSize: 12
                color: Theme.textMuted
            }
            CapsLabel {
                id: placeLabel
                text: result.place
                color: Theme.textFaint
            }
            CapsLabel {
                id: moreLabel
                visible: result.more > 0
                text: "+ " + result.more + (result.more === 1 ? " more page" : " more pages")
                color: moreHover.hovered ? Theme.text : Theme.accentHover
                HoverHandler { id: moreHover; cursorShape: Qt.PointingHandCursor }
                ClickHandler { onTapped: result.moreClicked() }
            }
        }
    }
}
