import QtQuick
import QtQuick.Shapes
import DailyTodo.Controls

// The dotted lines under the links of a ReferenceText. Qt Quick cannot draw a dotted underline, so the
// links' own underline is switched off (controller.styleLinks) and these are laid over the text, whose
// characters are asked for their place. A tag is a link without a line. Only made for texts with a
// link in them.
Item {
    id: underlines

    required property TextEdit textItem
    required property var pieces
    required property color textColor
    required property color linkColor

    property var lines: []                    // [{x1, x2, y, colour}], one per line a link is on

    // Taking the underline off edits the document, which reports a change again: ignore that echo.
    property bool styling: false
    // "Later" as timers, not Qt.callLater: a list that is rebuilt destroys its texts before a
    // queued call runs, and a timer goes with its text.
    Timer {
        id: restyle
        interval: 0
        running: true
        onTriggered: {
            underlines.styling = true
            TextLayers.engine.styleLinks(underlines.textItem.textDocument)
            underlines.styling = false
            underlines.lines = underlines.find()
        }
    }
    Timer { id: measure; interval: 0; onTriggered: underlines.lines = underlines.find() }
    Connections {
        target: underlines.textItem
        function onTextChanged() { if (!underlines.styling) restyle.restart() }
        function onWidthChanged() { measure.restart() }        // wrapping changed
        function onContentHeightChanged() { measure.restart() }
    }

    FontMetrics { id: metrics; font: underlines.textItem.font }

    function pictureHeight(p) {              // 0: not a formula, or not drawn yet
        if (!TextLayers.isFormula(p)) return 0
        const picture = TextLayers.picture(p.text, textColor, textItem.font.pixelSize, "")
        return picture.url ? picture.height : 0
    }
    // how many characters of the document a piece takes (a picture: one)
    function pieceLength(p) {
        // a tag chip and code have a no-break space on each side
        const spaces = (p.type === "tag" && !p.missing) || p.type === "code"
                     ? (p.first !== false ? 1 : 0) + (p.last !== false ? 1 : 0) : 0
        return spaces + (pictureHeight(p) > 0 ? 1 : TextLayers.isFormula(p) ? p.text.length + 2 : p.text.length)
    }

    function find() {
        const placed = []                      // every piece with where it starts and ends
        const tallest = ({})                   // y of a line -> its tallest formula
        let position = 0
        for (const p of pieces) {
            const end = position + pieceLength(p)
            placed.push({ piece: p, from: position, to: end })
            const h = pictureHeight(p)
            if (h > 0) {
                const y = textItem.positionToRectangle(position).y
                tallest[y] = Math.max(tallest[y] || 0, h)
            }
            position = end
        }

        const out = []
        for (const place of placed) {
            const p = place.piece
            if ((p.type !== "resource" && p.type !== "link") || p.missing) continue
            let start = place.from
            while (start < place.to) {
                const first = textItem.positionToRectangle(start)
                let last = start                           // the last character of it on this line
                while (last + 1 < place.to && textItem.positionToRectangle(last + 1).y === first.y) last++
                let right = textItem.positionToRectangle(last).x
                const after = textItem.positionToRectangle(last + 1)
                if (after.y === first.y && after.x > right) right = after.x
                else {                                     // it wraps here: not under the space it ends with
                    const ch = p.text.charAt(last - place.from)
                    if (ch.trim() !== "") right += metrics.advanceWidth(ch)
                }
                // Just under the letters: a formula makes the line reach further down than they do.
                const reach = ((tallest[first.y] || 0) - metrics.xHeight) / 2 - metrics.descent
                out.push({ x1: first.x, x2: right, colour: p.type === "link" ? linkColor : textColor,
                           y: Math.round(first.y + first.height - Math.max(0, reach)) - 1 })
                start = last + 1
            }
        }
        return out
    }

    Repeater {
        model: underlines.lines
        Shape {
            required property var modelData
            preferredRendererType: Shape.CurveRenderer
            ShapePath {
                strokeColor: Qt.alpha(modelData.colour, 0.85)
                strokeWidth: 1
                strokeStyle: ShapePath.DashLine
                dashPattern: [1, 2]                          // 1px dot, 2px gap
                capStyle: ShapePath.FlatCap
                fillColor: "transparent"
                startX: modelData.x1
                startY: modelData.y + 0.5
                PathLine { x: modelData.x2; y: modelData.y + 0.5 }
            }
        }
    }
}
