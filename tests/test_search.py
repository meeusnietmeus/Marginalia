"""Finding things: matching words, ranking, and what each filter shows (no Qt, no threads)."""
import unittest
from datetime import datetime

from dailytodo.core import Tag, describe
from dailytodo.core.models import Resource
from dailytodo.core.search_index import SearchIndex, SearchRows, build_entries, pick, place_label
from dailytodo.core.text_match import Vocabulary, distance, marked_html, parse_query, snippet, spans_in

T = datetime(2026, 1, 1)
VIDEO = "https://www.youtube.com/watch?v=abcdefghijk"


def card(rid, name, uri, tags=()):
    return describe(Resource(rid, name, uri, T, T), lambda p: True, tags)


CARDS = {1: card(1, "Linear algebra", "C:/a.pdf", [1]), 2: card(2, "Lecture on trees", VIDEO),
         3: card(3, "Some page", "https://x.example/a")}
TAGS = [Tag(1, "Mathematics", None)]
ROWS = SearchRows(
    notes=[
        (1, 1, 4, "The basis theorem", 0, None, None, "2026-01-01"),
        (2, 1, None, "a general remark on the basic idea", 0, None, None, "2026-01-02"),
        (3, 2, 65, "What is a spanning tree?", 1, None, None, "2026-01-03"),
        (4, 2, 65, "One that reaches every node", 0, 3, None, "2026-01-04"),
        (5, 1, 7, "why does this hold?", 1, None, 10, "2026-01-05"),
        (6, 1, 7, "remember this eigenvalue", 0, None, 10, "2026-01-06"),
        (7, 9, 1, "basis in a resource that is gone", 0, None, None, "2026-01-07"),
    ],
    highlights=[(10, 1, 7, "Every symmetric matrix is diagonalisable", "green", "2026-01-05"),
                (11, 1, 8, "An orthogonal matrix keeps lengths", "yellow", "2026-01-08")],
    bookmarks=[(20, 1, 30, "Matrix chapter", "2026-01-01")],
    todos=[(30, "Read about the matrix", 0, "2026-01-09"), (31, "Buy bread", 1, None)],
)


def index(rows=ROWS, cards=CARDS, tags=TAGS, plain=lambda body: body):
    made = SearchIndex()
    made.set_context(cards, tags)
    made.update(build_entries(rows, cards, tags, plain))
    return made


class MatchingTest(unittest.TestCase):
    words = Vocabulary(["art", "article", "particle", "eigenvalue", "cafe", "the", "then"])

    def test_a_word_its_start_and_a_part_of_it_in_that_order(self):
        found = self.words.literal("art")
        self.assertEqual(set(found), {"art", "article", "particle"})
        self.assertGreater(found["art"], found["article"])
        self.assertGreater(found["article"], found["particle"])

    def test_full_words_only(self):
        self.assertEqual(set(self.words.literal("art", whole_word=True)), {"art"})
        self.assertEqual(self.words.literal("artic", whole_word=True), {})

    def test_typos(self):
        for typed in ("eigenvlaue", "eigenvaule", "eigenvalu", "eigenvallue", "eigemvalue", "egenvalue"):
            self.assertIn("eigenvalue", {**self.words.literal(typed), **self.words.near(typed)}, typed)
        self.assertEqual(self.words.near("teh"), {})        # too short to guess at
        self.assertNotIn("eigenvalue", self.words.near("eigenspace"))

    def test_numbers_are_never_typos(self):
        self.assertEqual(Vocabulary(["2024"]).near("2025"), {})

    def test_two_swapped_letters_are_one_typo(self):
        self.assertEqual(distance("tere", "tree", 2)[0], 1)

    def test_accents_and_capitals_do_not_matter(self):
        self.assertEqual(parse_query("CAFÉ").words, ("cafe",))
        self.assertEqual(spans_in("Un Café noir", {"cafe": {"cafe"}}, ()), [(3, 7)])

    def test_quotes_and_symbols_are_taken_literally(self):
        self.assertEqual(parse_query('"basis theorem" x').literals, ("basis theorem",))
        self.assertEqual(parse_query("c++").literals, ("c++",))
        self.assertEqual(parse_query("well-known, isn't").literals, ())
        self.assertTrue(parse_query("  ").empty)

    def test_a_snippet_shows_the_match_and_marks_it(self):
        text = "filler " * 100 + "the needle is here " + "filler " * 100
        shown, spans = snippet(text, {"needle": {"needle"}})
        self.assertLess(len(shown), 240)
        self.assertEqual([shown[a:b] for a, b in spans], ["needle"])
        self.assertTrue(shown.startswith("…") and shown.endswith("…"))

    def test_marked_text_is_escaped(self):
        self.assertEqual(marked_html("a<b>c", [(1, 4)], "red"), 'a<b><font color="red">&lt;b&gt;</font></b>c')


class SearchTest(unittest.TestCase):
    def find(self, typed, name="all", **options):
        results = index().search(parse_query(typed), **options)
        return [h.entry.key for h in pick(results.hits, name)]

    def test_everything_can_be_found(self):
        self.assertEqual(set(self.find("matrix")), {"bookmark:20", "highlight:10", "highlight:11", "todo:30"})
        self.assertEqual(self.find("mathematics"), ["tag:1"])
        self.assertEqual(self.find("lecture"), ["resource:2"])
        self.assertEqual(self.find("reaches"), ["answer:4"])

    def test_the_filters(self):
        self.assertEqual(self.find("theorem", "notes"), ["note:1"])
        self.assertEqual(self.find("spanning", "questions"), ["question:3"])
        self.assertEqual(set(self.find("matrix", "highlights")), {"highlight:10", "highlight:11"})
        self.assertEqual(self.find("matrix", "annotated"), ["annotated:10"])
        self.assertEqual(self.find("matrix", "library"), ["bookmark:20"])
        self.assertEqual(self.find("matrix", "todos"), ["todo:30"])

    def test_an_annotated_highlight_is_also_found_by_its_notes_and_questions(self):
        self.assertEqual(self.find("eigenvalue", "annotated"), ["annotated:10"])
        self.assertEqual(self.find("hold", "annotated"), ["annotated:10"])

    def test_the_counts_are_what_the_filters_show(self):
        results = index().search(parse_query("matrix"))
        for name, number in results.counts.items():
            self.assertEqual(len(pick(results.hits, name)), number, name)

    def test_read_and_watch(self):
        self.assertEqual(self.find("spanning", media="watch"), ["question:3"])
        self.assertEqual(self.find("spanning", media="read"), [])
        self.assertNotIn("todo:30", self.find("matrix", media="read"))

    def test_full_words(self):
        self.assertIn("note:2", self.find("bas"))
        self.assertEqual(self.find("bas", whole_word=True), [])
        self.assertEqual(self.find("basis", whole_word=True), ["note:1"])

    def test_near_misses_come_after_real_matches(self):
        results = index().search(parse_query("basis"))
        self.assertEqual([h.entry.key for h in results.hits], ["note:1", "note:2"])   # basis, then basic
        self.assertTrue(results.near)
        self.assertEqual(self.find("spaning tre", "questions"), ["question:3"])

    def test_every_word_has_to_match_but_the_resource_may_have_some(self):
        self.assertEqual(self.find("basis orthogonal"), [])
        self.assertEqual(self.find("algebra basis theorem"), ["note:1"])
        self.assertEqual(self.find("mathematics theorem"), ["note:1"])          # by its tag

    def test_a_phrase(self):
        self.assertEqual(self.find('"basis theorem"'), ["note:1"])
        self.assertEqual(self.find('"theorem basis"'), [])

    def test_what_is_searched_is_what_was_typed_not_the_stored_form(self):
        rows = SearchRows(notes=[(1, 1, 1, "see @{5|Doc}", 0, None, None, "")])
        made = index(rows, plain=lambda body: "see @{Doc}")
        self.assertEqual(len(made.search(parse_query("doc")).hits), 1)
        self.assertEqual(len(made.search(parse_query("5")).hits), 0)

    def test_without_a_search_the_newest_come_first(self):
        self.assertEqual([h.entry.key for h in index().newest("highlights").hits], ["highlight:11", "highlight:10"])
        self.assertEqual([h.entry.id for h in index().newest("notes").hits], [6, 2, 1])

    def test_status_and_what_a_note_is_about(self):
        entries = {e.key: e for e in build_entries(ROWS, CARDS, TAGS)}
        self.assertEqual((entries["question:3"].status, entries["question:5"].status), ("answered", "open"))
        self.assertEqual(entries["answer:4"].about, "What is a spanning tree?")
        self.assertEqual((entries["note:6"].about, entries["note:6"].highlight),
                         ("Every symmetric matrix is diagonalisable", 10))
        self.assertNotIn("note:7", entries)

    def test_places(self):
        entries = {e.key: e for e in build_entries(ROWS, CARDS, TAGS)}
        self.assertEqual(place_label(entries["note:1"], CARDS[1]), "Page 4")
        self.assertEqual(place_label(entries["note:2"], CARDS[1]), "General")
        self.assertIn("1:05", place_label(entries["question:3"], CARDS[2]))

    def test_changes_are_picked_up_and_nothing_else_is_done_again(self):
        made = index()
        self.assertEqual(made.update(build_entries(ROWS, CARDS, TAGS)), 0)
        changed = SearchRows(notes=[(1, 1, 4, "Another theorem", 0, None, None, "")] + list(ROWS.notes[2:]),
                             highlights=ROWS.highlights, bookmarks=ROWS.bookmarks, todos=ROWS.todos)
        self.assertEqual(made.update(build_entries(changed, CARDS, TAGS)), 2)      # one changed, one gone
        self.assertEqual(made.search(parse_query("basis"), whole_word=True).hits, [])
        self.assertEqual([h.entry.key for h in made.search(parse_query("another")).hits], ["note:1"])


if __name__ == "__main__":
    unittest.main()
