import QtQuick
import DailyTodo.Style
import DailyTodo.Controls

// The text of a todo, note, question or answer, with its links to click:
//   * a resource is normal-coloured text with a dotted underline (click to open it, like a card
//     in the library)
//   * a tag is normal-coloured text on a slightly lighter background, like a chip (click to see
//     it in the Resource graph)
//   * a reference to something that was deleted stays as dim, struck-through text
//   * a web address, written bare or as [name](address), is accent coloured
// What the text looks like is up to TextLayers, like everywhere; ContentText is for text without links.
// A read-only TextEdit rather than a Text, because it can tell where each character is drawn, which
// the dotted lines need (LinkUnderlines). Most texts have no markup at all: those are shown as they
// are, without asking Python anything, which is what keeps a long list scrolling smoothly.
TextEdit {
    id: label

    readonly property var controller: TextLayers.engine
    property string source                    // the stored text
    property color baseColor: Theme.text
    readonly property color linkColor: Theme.accent      // web links; resources keep the text colour

    readonly property bool laidOut: !TextLayers.plainWithLinks(source)
    readonly property var pieces: laidOut ? TextLayers.pieces(source) : []
    // Once rich text, always rich text: a row can get another todo, and a TextEdit that goes back to
    // plain text shows the HTML of what was in it.
    property bool rich: false
    onLaidOutChanged: if (laidOut) rich = true
    Component.onCompleted: if (laidOut) rich = true

    text: !laidOut ? (rich ? TextLayers.esc(source) : source)
        : TextLayers.html(pieces, { color: baseColor, pixelSize: font.pixelSize, markColor: Theme.warning,
                                    links: true, simple: false, tallest: 0 })
    textFormat: laidOut || rich ? TextEdit.RichText : TextEdit.PlainText
    wrapMode: TextEdit.Wrap
    readOnly: true
    activeFocusOnPress: false
    selectByMouse: false
    color: baseColor

    Loader {                                             // (a tag has no line, but its own must go too)
        active: label.pieces.some(p => !p.missing && ["resource", "link", "tag"].includes(p.type))
        sourceComponent: LinkUnderlines {
            textItem: label
            pieces: label.pieces
            textColor: label.baseColor
            linkColor: label.linkColor
        }
    }

    // A resource opens like its card in the library, a tag in the Resource graph, a web address
    // in the browser.
    onLinkActivated: (link) => controller.openLink(link.indexOf("link:") === 0 ? link.substring(5) : link)
    HoverHandler {
        cursorShape: label.hoveredLink !== "" ? Qt.PointingHandCursor : Qt.ArrowCursor
    }
}
