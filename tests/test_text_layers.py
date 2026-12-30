"""The layers all text goes through on its way to the screen, and that nothing goes around them."""
import re
import unittest
from pathlib import Path

from PySide6.QtCore import Property, QObject, QUrl, Signal, Slot
from PySide6.QtGui import QGuiApplication
from PySide6.QtQml import QQmlComponent, QQmlEngine
from PySide6.QtQuick import QQuickItem

from dailytodo.core import segments
from dailytodo.core.markdown import cut_at, mark, split_marks

QML = Path(__file__).resolve().parent.parent / "qml"


def pieces(text):
    return segments(text, lambda kind, id_: {("resource", 1): "Paper *one*"}.get((kind, id_)))


def brief(text, *flags):
    return [(p["type"], p["text"], *(p[f] for f in flags)) for p in pieces(text)]


class LayersTest(unittest.TestCase):
    def test_formulas_and_code_are_taken_out_before_the_rest(self):
        self.assertEqual(brief("$a*b*c$ and `*x*` and *y*", "italic"), [
            ("math", "a*b*c", False), ("text", " and ", False), ("code", "*x*", False), ("text", " and ", False),
            ("text", "y", True)])

    def test_a_formula_on_its_own_may_have_double_dollars(self):
        self.assertEqual(brief("so $$ x^2 $$."), [("text", "so "), ("math", "x^2"), ("text", ".")])
        self.assertEqual(brief("$5 and $6"), [("text", "$5 and $6")])

    def test_headings(self):
        self.assertEqual(brief("## The *end*\nmore # text", "heading", "bold"), [
            ("text", "The ", 2, True), ("text", "end", 2, True), ("text", "\nmore # text", 0, False)])
        self.assertEqual(brief("#1 priority", "heading"), [("text", "#1 priority", 0)])

    def test_code_over_several_lines(self):
        self.assertEqual(brief("so:\n```python\n# not a heading\n- x\n```"),
                         [("text", "so:\n"), ("code", "# not a heading\n- x")])

    def test_both_kinds_of_bullets(self):
        self.assertEqual(brief("- a\n* b"), [("text", "• a\n• b")])

    def test_a_mentioned_name_is_laid_out_too(self):
        found = segments("see @{7|old}!", lambda kind, id_: "Why $x$ is *it*")
        self.assertEqual([(p["type"], p["text"], p.get("inner"), p.get("first"), p["italic"]) for p in found], [
            ("text", "see ", None, None, False), ("resource", "Why ", "text", True, False),
            ("resource", "x", "math", False, False), ("resource", " is ", "text", False, False),
            ("resource", "it", "text", False, True), ("text", "!", None, None, False)])

    def test_marks_survive_the_other_layers(self):
        text = "find **the needle** in $x+y$"
        found = pieces(mark(text, [(11, 17), (24, 25)]))
        self.assertEqual([(p["text"], p["marked"], p["bold"]) for p in found], [
            ("find ", False, False), ("the ", False, True), ("needle", True, True), (" in ", False, False),
            ("x+y", True, False)])

    def test_text_out_of_a_document_only_gets_marks(self):
        found = split_marks([{"type": "text", "text": mark("a *b* $c$", [(3, 4)])}])
        self.assertEqual([(p["text"], p["marked"]) for p in found], [("a *", False), ("b", True), ("* $c$", False)])

    def test_nothing_is_cut_in_half(self):
        text = "the formula $a + b$ here"
        self.assertEqual([cut_at(text, i) for i in (5, 12, 15, 19)], [5, 12, 12, 19])


class Engine(QObject):
    """What TextLayers asks of the controller."""

    changed = Signal()
    formulasDrawn = Signal()

    def __init__(self):
        super().__init__()
        self.ready = False

    @Property(int, notify=changed)
    def referencesRevision(self):
        return 0

    @Slot(str, int, result="QVariantList")
    def segments(self, text, revision):
        return pieces(text)

    @Slot(str, result="QVariantList")
    def markedPieces(self, text):
        return split_marks([{"type": "text", "text": text}])

    @Slot(str, str, float, str, result="QVariantMap")
    def formulaImage(self, latex, colour, size, family):
        return {"url": "file:///none.png", "label": "file:///none.png", "width": 40.4, "height": 50.0} if self.ready else {"waiting": True}


SCENE = """import QtQuick
import DailyTodo.Controls
Item {
    property var engine
    Binding { target: TextLayers; property: "engine"; value: engine }
    ContentText { objectName: "label"; width: 300; font.pixelSize: 10; color: "#ffffff" }
}"""


class ContentTextTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def setUp(self):
        self.engine, self.source = QQmlEngine(), Engine()
        self.engine.addImportPath(str(QML))
        self.component = component = QQmlComponent(self.engine)  # (what it made goes with it)
        component.setData(SCENE.encode(), QUrl())
        self.scene = component.createWithInitialProperties({"engine": self.source})
        self.assertIsNotNone(self.scene, component.errorString())
        self.label = self.scene.findChild(QQuickItem, "label")

    def tearDown(self):
        self.scene.deleteLater()

    def shown(self, content, **properties):
        for name, value in {"content": content, **properties}.items():
            self.label.setProperty(name, value)
        return self.label.property("text")

    def test_text_without_markup_is_left_alone(self):
        self.assertEqual(self.shown("R&D <plan> 2 * 3"), "R&amp;D &lt;plan&gt; 2 * 3")
        self.assertEqual(self.shown("R&D <plan>"), "R&D <plan>")

    def test_a_formula_shows_as_typed_until_its_picture_is_there(self):
        self.assertEqual(self.shown("see $x^2$", wrapMode=1), "see $x^2$")
        self.source.ready = True
        self.source.formulasDrawn.emit()
        self.assertIn('<img src="file:///none.png" width="40" height="50"', self.label.property("text"))

    def test_on_one_line_a_tall_formula_is_made_to_fit(self):
        self.source.ready = True
        self.assertIn('width="19" height="23"', self.shown("$x$", maximumLineCount=1))

    def test_bold_code_and_references(self):
        text = self.shown("**b** `c<d` @{1|old} @{2|gone}")
        self.assertIn("<b>b</b>", text)
        self.assertIn("font-family:Consolas;", text)
        self.assertIn("c&lt;d", text)
        self.assertIn("Paper <i>one</i>", text)
        self.assertIn("<s>gone</s>", text)

    def test_what_was_found_is_coloured_and_escaped(self):
        text = self.shown(mark("a <b> c", [(2, 5)]), literal=True, elide=1, markColor="#ff0000")
        self.assertEqual(text, 'a <b><font color="#ff0000">&lt;b&gt;</font></b> c')


def _texts(source):
    """(line, type, binding) of the `text:` of every bare text element in a QML file."""
    for found in re.finditer(r"(?<![\w.])(Text|Label|CapsLabel|DialogTitle)\s*\{", source):
        if "//" in source[source.rfind("\n", 0, found.start()) + 1:found.start()]:
            continue
        i, depth, quote = found.end(), 1, None
        while depth:
            c = source[i]
            if quote:
                if c == "\\":
                    i += 1
                elif c == quote:
                    quote = None
            elif c in "\"'":
                quote = c
            elif source.startswith("//", i):
                i = source.index("\n", i)
            elif c in "{}":
                depth += 1 if c == "{" else -1
            elif depth == 1 and re.match(r"text\s*:", source[i:]) and not re.match(r"[\w.]", source[i - 1]):
                yield source.count("\n", 0, i) + 1, found.group(1), source[source.index(":", i) + 1:]
                break
            i += 1


class NothingGoesAroundTest(unittest.TestCase):
    FIXED = re.compile(r'\s*"(?:[^"\\]|\\.)*"\s*(;|\}|\n(?!\s*[+?:]))')

    def test_only_fixed_words_are_a_bare_text(self):
        """Anything else is `ContentText { content: ... }` (or `content:` on a CapsLabel or DialogTitle), so
        that formulas and markup in it are drawn. See qml/DailyTodo/Controls/TextLayers.qml."""
        around = []
        for path in QML.rglob("*.qml"):
            if path.name == "ContentText.qml":
                continue
            source = path.read_text(encoding="utf-8")
            around += [f"{path.name}:{line} {kind}" for line, kind, binding in _texts(source)
                       if not self.FIXED.match(binding)]
        self.assertEqual(around, [])

    def test_the_check_finds_what_it_should(self):
        found = [(kind, bool(self.FIXED.match(b))) for _, kind, b in _texts(
            'Item { Text { text: "Fixed" }\nText { id: a; text: thing.name }\n Label {\n text: "a" + b\n } }')]
        self.assertEqual(found, [("Text", True), ("Text", False), ("Label", False)])

    def test_nobody_formats_text_by_himself(self):
        around = [path.name for path in QML.rglob("*.qml") if path.name != "ContentText.qml"
                  and re.search(r"textFormat: *Text\.(Markdown|Styled|Rich|Auto)", path.read_text(encoding="utf-8"))]
        self.assertEqual(around, [])


if __name__ == "__main__":
    unittest.main()
