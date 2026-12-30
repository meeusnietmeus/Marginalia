pragma Singleton
import QtQuick
import DailyTodo.Style

// How stored text gets on the screen. ALL text that can hold something a person wrote goes through
// here, by way of one of two components:
//   * ContentText: any label, one line or more (names, tags, buttons, menus, tooltips, cards...)
//   * ReferenceText (Views): the text of todos, notes, questions and answers, with links to click
//
//   stored text
//     -> references and links     @{3|Paper}, !{2|Maths}, [name](address)       core/references.py
//     -> code and $formulas$      taken out whole, so what is in them is left alone  core/markdown.py
//     -> bullets, headings, **bold**, *italic*                                  core/markdown.py
//     -> marks                    what a search found                           core/markdown.py
//     -> HTML, with a picture for every formula                                 html(), here
//
// The first four make "pieces" (controller.segments). A new kind of markup is a layer there and a
// line in html(), and then works everywhere at once.
QtObject {
    id: layers

    property var engine: null                    // the TodoController; without one, text shows as it is

    // Is there anything in it to lay out? Most text has nothing, and then it costs nothing.
    readonly property var markup: /[$*`{\[\ue000]|^\s*(?:-|#{1,6}) /m
    function plain(source) { return engine === null || !markup.test(source) }

    // ... and in a text whose links can be clicked, where a bare web address is something too?
    readonly property var address: /https?:\/\/|www\./i
    function plainWithLinks(source) { return plain(source) && (engine === null || !address.test(source)) }

    function pieces(source) {
        // (names of what is mentioned can change)
        return engine.segments(source, source.indexOf("{") >= 0 ? engine.referencesRevision : 0)
    }

    // ---- formulas: pictures, made in the background the first time ----
    property int drawn: 0                        // goes up when new pictures are there
    property Connections waiting: Connections {
        target: layers.engine
        function onFormulasDrawn() { layers.drawn++ }
    }
    function isFormula(p) { return p.type === "math" || p.inner === "math" }
    // family: the font when it is for a Text.StyledText, "" for rich text (they place a picture differently)
    function picture(latex, color, pixelSize, family) {
        const image = engine.formulaImage(latex, "" + color, pixelSize, family)
        if (image.waiting) drawn                 // (whoever asked is told: only these are laid out again)
        return image
    }

    function esc(s) {
        return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
                .replace(/\n +/g, m => "\n" + "&nbsp;".repeat(m.length - 1)).replace(/\n/g, "<br>")
    }

    // look: { color, pixelSize, family, markColor,
    //         links: a link can be clicked (an <a> around it),
    //         simple: for Text.StyledText, which can be cut off with "..." but knows few tags,
    //         tallest: formulas higher than this are made smaller (0: no limit) }
    function html(pieces, look) {
        const ink = (color, inner) => look.simple ? "<font color=\"" + color + "\">" + inner + "</font>"
                                                  : "<span style=\"color:" + color + ";\">" + inner + "</span>"
        const chip = (p, inner, font) => look.simple ? (p.type === "code" ? ink(Theme.textMuted, inner) : inner)
            : "<span style=\"" + font + "background-color:" + Theme.hover + ";color:" + look.color + ";\">"
              + (p.first !== false ? "&nbsp;" : "") + inner + (p.last !== false ? "&nbsp;" : "") + "</span>"
        // the colour goes on a span inside a link: rich text would make a link blue
        const link = (where, color, inner) => look.links
            ? "<a href=\"" + where.replace(/&/g, "&amp;").replace(/"/g, "%22") + "\">" + ink(color, inner) + "</a>" : inner
        let out = ""
        for (const p of pieces) {
            const color = p.marked ? look.markColor : look.color
            let s = isFormula(p) ? formula(p.text, color, look) : esc(p.text)
            if (p.marked && !isFormula(p)) s = "<b>" + ink(color, s) + "</b>"
            if (p.missing) s = ink(Theme.textFaint, "<s>" + s + "</s>")
            else if (p.type === "link") s = link("link:" + p.url, Theme.accent, s)
            else if (p.type === "resource") s = link("resource:" + p.id, look.color, s)
            else if (p.type === "tag") s = link("tag:" + p.id, look.color, chip(p, s, ""))
            else if (p.type === "code") s = chip(p, s, "font-family:Consolas;")
            if (p.heading > 0 && look.simple === false)
                s = "<span style=\"font-size:" + Math.round(look.pixelSize * [1.35, 1.2, 1.08][Math.min(p.heading, 3) - 1]) + "px;\">" + s + "</span>"
            // **bold** and *italic* wrap whatever the piece became (also a link or a chip)
            if (p.bold) s = "<b>" + s + "</b>"
            if (p.italic) s = "<i>" + s + "</i>"
            out += s
        }
        return out
    }
    function formula(latex, color, look) {
        const image = picture(latex, color, look.pixelSize, look.simple ? look.family : "")
        if (!image.url) return esc("$" + latex + "$")        // not drawn yet, or not a formula
        const k = look.tallest > 0 ? Math.min(1, look.tallest / image.height) : 1
        // (whole pixels: StyledText ignores a size with a fraction)
        return "<img src=\"" + (look.simple ? image.label : image.url) + "\" width=\"" + Math.round(image.width * k)
             + "\" height=\"" + Math.round(image.height * k)
             + (look.simple ? "\" align=\"middle\">" : "\" style=\"vertical-align:middle;\">")
    }
}
