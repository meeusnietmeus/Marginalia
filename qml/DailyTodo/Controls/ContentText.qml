import QtQuick
import DailyTodo.Style

// Text that can hold something a person wrote: a name, a tag, a note, or a sentence with one of those
// in it. Use it like a Text, with `content` instead of `text`: formulas, bold, code, bullets... in
// it are drawn (see TextLayers). A bare Text is only for fixed words (tests/test_text_layers.py
// checks that). For text with links to click, use ReferenceText.
Text {
    id: label

    property string content
    property bool literal: false                 // only show what a search marked: text out of a document,
                                                 // where $ and * mean themselves
    property color markColor: Theme.warning

    readonly property bool laidOut: !TextLayers.plain(content)
    readonly property var pieces: !laidOut ? []
        : literal ? TextLayers.engine.markedPieces(content) : TextLayers.pieces(content)
    readonly property bool pictured: laidOut && pieces.some(TextLayers.isFormula)
    // Cut off with "...", or free to use everything rich text can do?
    readonly property bool simple: elide !== Text.ElideNone || maximumLineCount < 1000

    text: !laidOut ? content
        : TextLayers.html(pieces, { color: color, pixelSize: font.pixelSize, family: font.family,
                                    markColor: markColor, links: false, simple: simple,
                                    tallest: wrapMode === Text.NoWrap || maximumLineCount === 1 ? font.pixelSize * 2.3 : 0 })
    textFormat: !laidOut ? Text.PlainText : simple ? Text.StyledText : Text.RichText
    clip: pictured && truncated                  // (pictures don't take part in cutting off)
}
