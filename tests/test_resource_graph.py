"""The resource graph without its page: what is listed where, folding, the layout, and the model."""
import threading
import unittest

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtGui import QGuiApplication

from dailytodo.core import UNTAGGED, Folding, GraphResource, GraphTag, arrange, build_graph, lay_out, merge_links
from dailytodo.core.resource_graph import BUSY, CARD_W, FLOW, HEADER_H, LIST_CAP, ORDERS, ROW_H
from dailytodo.storage import ClientState, SqliteTodoRepository
from dailytodo.ui import TodoController
from dailytodo.ui.resource_graph import _read_sorts, _write_sorts


def wait(ms):
    loop = QEventLoop()
    QTimer.singleShot(ms, loop.quit)
    loop.exec()


def opened(graph, *folded, **more):
    """Everything unfolded, but for these tags."""
    return Folding({t: t not in folded for t in graph.held}, **more)


def board_of(graph, folding=None):
    folding = folding or opened(graph)
    return lay_out(graph, folding, arrange(graph, folding))


def many(count, tag=1, start=0):
    return [GraphResource(start + i, f"Doc {start + i:03}", "pdf", own=(tag,) if tag else ()) for i in range(count)]


class LinksTest(unittest.TestCase):
    def test_mutual_links_merge(self):
        edges = merge_links([1, 2, 3], [(1, 2), (2, 3), (3, 1), (2, 1)])
        self.assertEqual([(e.a, e.b, e.a_to_b, e.b_to_a) for e in edges],
                         [(1, 2, True, True), (1, 3, False, True), (2, 3, True, False)])

    def test_links_to_unknown_resources_and_self_links_are_dropped(self):
        self.assertEqual(merge_links([1, 2], [(1, 1), (1, 99), (99, 2)]), ())


class BuildTest(unittest.TestCase):
    # Maths > Linear algebra, and Thesis
    TAGS = [GraphTag(1, "Maths"), GraphTag(2, "Linear algebra", 1), GraphTag(3, "Thesis"), GraphTag(4, "Empty", 1)]

    def graph(self):
        resources = [
            GraphResource(10, "Lecture 4", "pdf", tags=("Linear algebra", "Maths"), own=(2,), status="finished"),
            GraphResource(11, "Eigen video", "video", tags=("Linear algebra", "Maths"), own=(2,)),
            GraphResource(12, "Calculus notes", "pdf", tags=("Maths",), own=(1,)),
            # tagged twice: listed under the more specific tag, counted in both
            GraphResource(13, "Both", "web", tags=("Linear algebra", "Maths", "Thesis"), own=(3, 2)),
            GraphResource(14, "Outline", "word", tags=("Thesis",), own=(3,)),
            GraphResource(15, "Loner", "web"),
        ]
        return build_graph(resources, [(10, 11), (11, 14)], self.TAGS)

    def test_every_resource_is_listed_once_under_its_most_specific_tag(self):
        graph = self.graph()
        self.assertEqual({n.id: n.home for n in graph.nodes}, {10: 2, 11: 2, 12: 1, 13: 2, 14: 3, 15: UNTAGGED})
        rows = [r for r in board_of(graph).rows if r.type == "resource"]
        self.assertEqual(sorted(r.id for r in rows), [10, 11, 12, 13, 14, 15])

    def test_a_card_is_an_outline_of_its_tag(self):
        rows = [(r.type, r.name, r.indent) for r in board_of(self.graph()).rows if r.card == 1]
        self.assertEqual(rows, [
            ("tag", "Linear algebra", 0),
            ("resource", "Both", 1),  # the newest first
            ("resource", "Eigen video", 1),
            ("resource", "Lecture 4", 1),
            ("resource", "Calculus notes", 0),
        ])

    def test_a_family_shares_its_colour_and_other_families_are_told(self):
        graph = self.graph()
        cards = {c.tag: c for c in board_of(graph).cards}
        node = {n.id: n for n in graph.nodes}
        self.assertEqual(node[10].color, cards[1].color)
        self.assertNotEqual(cards[3].color, cards[1].color)
        self.assertEqual((node[13].others, node[10].others), ((cards[3].color,), ()))
        self.assertEqual(node[13].path, "Maths › Linear algebra")

    def test_counts(self):
        graph = self.graph()
        self.assertEqual([(a.name, a.depth, a.count, a.has_children) for a in graph.areas],
                         [("Maths", 0, 4, True), ("Empty", 1, 0, False), ("Linear algebra", 1, 3, False),
                          ("Thesis", 0, 2, False)])
        self.assertEqual({c.name: c.count for c in board_of(graph).cards}, {"Maths": 4, "Thesis": 1, "Untagged": 1})
        self.assertEqual(graph.statuses[1], {"finished": 1, "unopened": 3})

    def test_damaged_tags_still_build(self):
        loop = [GraphTag(1, "A", 2), GraphTag(2, "B", 1), GraphTag(3, "C", 99)]
        graph = build_graph([GraphResource(1, "x", "web", own=(1,)), GraphResource(2, "y", "web", own=(3,))],
                            [], loop)
        self.assertEqual(sum(r.type == "resource" for r in board_of(graph).rows), 2)

    def test_empty_workspace(self):
        graph = build_graph([], [])
        board = board_of(graph)
        self.assertEqual((graph.nodes, board.cards, board.links, board.width, board.height), ((), (), (), 0.0, 0.0))


class LayoutTest(unittest.TestCase):
    def big(self, links=()):
        """Four top tags with three levels under each, and 240 resources over all of them."""
        tags, resources = [], []
        for top in range(4):
            ids = [top * 10 + k for k in range(1, 7)]
            parents = [None, ids[0], ids[0], ids[1], ids[3], ids[2]]
            tags += [GraphTag(i, f"Tag {i}", p) for i, p in zip(ids, parents)]
            for i in ids:
                resources += many(10, i, len(resources))
        return build_graph(resources, links, tags)

    def test_everything_starts_folded(self):
        for graph in (self.big(), build_graph(many(3), [], [GraphTag(1, "A")])):
            board = board_of(graph, Folding())
            self.assertEqual((len(board.cards), board.rows), (len(graph.tops), ()))
            self.assertEqual({c.height for c in board.cards}, {HEADER_H})

    def test_unfolding_a_card_shows_its_sub_tags_folded(self):
        graph = self.big()
        rows = board_of(graph, Folding({1: True})).rows
        self.assertEqual({r.card for r in rows}, {1})
        self.assertEqual([r.id for r in rows if r.type == "tag"], [2, 3])
        self.assertFalse([r for r in rows if r.indent > 0])

    def test_a_folded_tag_takes_over_the_links_of_what_is_in_it(self):
        tags = [GraphTag(1, "A"), GraphTag(2, "Sub", 1), GraphTag(3, "B")]
        graph = build_graph(many(3, 2) + many(1, 3, 10), [(0, 10), (10, 1), (0, 1)], tags)
        lines = {(k.a, k.b, k.count) for k in board_of(graph).links}
        self.assertEqual(lines, {("r0", "r10", 1), ("r1", "r10", 1), ("r0", "r1", 1)})
        (folded,) = board_of(graph, opened(graph, 2)).links  # (and the one inside it is gone)
        self.assertEqual(({folded.a, folded.b}, folded.count), ({"t2", "r10"}, 2))
        self.assertEqual(folded.heads.count("Z"), 2)  # one goes there, the other comes from there
        (card,) = board_of(graph, opened(graph, 1)).links
        self.assertEqual({card.a, card.b}, {"t1", "r10"})

    def test_a_long_list_is_cut_and_the_rest_can_be_shown(self):
        graph = build_graph(many(30), [(29, 28)], [GraphTag(1, "A")])
        rows = board_of(graph).rows
        self.assertEqual([r.id for r in rows[:2]], [29, 28])  # the newest come first
        self.assertEqual((len(rows), rows[-1].type, rows[-1].name), (LIST_CAP + 1, "more", f"{30 - LIST_CAP} more"))
        found = board_of(graph, opened(graph, extra={20})).rows
        self.assertIn(20, [r.id for r in found if r.type == "resource"])
        full = board_of(graph, opened(graph, full={1})).rows
        self.assertEqual(sum(r.type == "resource" for r in full), 30)
        self.assertEqual(full[-1].name, "Show fewer")
        nine = build_graph(many(LIST_CAP + 1), [], [GraphTag(1, "A")])
        self.assertFalse([r for r in board_of(nine).rows if r.type == "more"])  # never "1 more"

    def test_no_card_is_a_long_strip(self):
        graph = self.big()
        tag = GraphTag(1, "A")
        loaded = build_graph(many(300), [], [tag])
        for board in (board_of(graph), board_of(loaded, opened(loaded, full={1}))):
            for card in board.cards:
                self.assertLessEqual(card.height, HEADER_H + (FLOW + 6) * ROW_H, card.name)
                self.assertLess(card.height / card.width, 2.8, card.name)

    def test_a_further_column_says_which_tag_goes_on_there(self):
        tags = [GraphTag(1, "A"), GraphTag(2, "B", 1), GraphTag(3, "C", 2)]
        graph = build_graph(many(40, 3), [], tags)
        rows = board_of(graph, opened(graph, full={3})).rows
        path = [r for r in rows if r.type == "path"]
        self.assertEqual([p.name for p in path], ["B › C"])
        self.assertEqual(path[0].y, HEADER_H)

    def test_nothing_overlaps(self):
        graph = self.big()
        for folding in (Folding(), Folding(dict.fromkeys(graph.tops, True)), opened(graph)):
            board = board_of(graph, folding)
            boxes = [(c.x, c.y, c.width, c.height) for c in board.cards]
            rows = [(r.x, r.y, CARD_W, ROW_H) for r in board.rows]
            for group in (boxes, rows):
                for i, (x, y, w, h) in enumerate(group):
                    for x2, y2, w2, h2 in group[i + 1:]:
                        self.assertTrue(x + w <= x2 or x2 + w2 <= x or y + h <= y2 or y2 + h2 <= y)
            card_of = {c.tag: c for c in board.cards}
            for r in board.rows:  # inside its card
                c = card_of[r.card]
                self.assertTrue(c.x <= r.x and r.x + CARD_W <= c.x + c.width and r.y + ROW_H <= c.y + c.height)
            self.assertEqual(board.width, max(x + w for x, _, w, _ in boxes))
            self.assertEqual(board.height, max(y + h for _, y, _, h in boxes))
            self.assertEqual(len({r.key for r in board.rows}), len(board.rows))

    def test_folding_leaves_what_comes_before_it_in_place(self):
        graph = self.big()
        cards = dict.fromkeys(graph.tops, True)
        columns = arrange(graph, Folding())
        before = lay_out(graph, Folding(cards), columns)
        tag = next(r for r in before.rows if r.type == "tag")
        after = lay_out(graph, Folding({**cards, tag.id: True}), columns)
        spot = {r.key: (r.x, r.y) for r in after.rows}
        for row in before.rows[: before.rows.index(tag) + 1]:
            self.assertEqual(spot[row.key], (row.x, row.y))
        self.assertGreater(len(after.rows), len(before.rows))

    def test_cards_that_link_a_lot_are_neighbours(self):
        tags = [GraphTag(i, f"T{i}") for i in range(1, 6)]
        resources = [r for i in range(1, 6) for r in many(9, i, i * 100)]
        links = [(100 + k, 500 + k) for k in range(9)]
        columns = arrange(build_graph(resources, links, tags), Folding())
        at = {t: i for i, column in enumerate(columns) for t in column}
        self.assertLessEqual(abs(at[1] - at[5]), 1)

    def test_too_many_lines_are_drawn_per_pair_of_cards(self):
        tags = [GraphTag(1, "A"), GraphTag(2, "B")]
        resources = many(8) + many(8, 2, 10)
        links = [(a, 10 + b) for a in range(8) for b in range(8)]
        few = board_of(build_graph(resources, links[:BUSY], tags))
        self.assertEqual((len(few.links), few.bands), (BUSY, ()))
        busy = board_of(build_graph(resources, links, tags))
        self.assertEqual(len(busy.links), 64)  # each can still be lit
        self.assertEqual([(b.a, b.b, b.count) for b in busy.bands], [("t1", "t2", 64)])


class SortTest(unittest.TestCase):
    TAGS = [GraphTag(1, "Maths"), GraphTag(2, "Algebra", 1)]

    def names(self, graph, **more):
        return [r.name for r in board_of(graph, opened(graph, **more)).rows if r.type == "resource"]

    def graph(self):
        return build_graph([GraphResource(i, name, "pdf", own=(tag,), added=added) for i, name, tag, added in [
            (1, "b", 2, 30.0), (2, "C", 2, 10.0), (3, "a", 2, 20.0), (4, "z", 1, 5.0), (5, "y", 1, 9.0)]], [], self.TAGS)

    def test_the_newest_come_first_and_each_tag_has_its_own_order(self):
        graph = self.graph()
        self.assertEqual(self.names(graph), ["b", "a", "C", "y", "z"])
        self.assertEqual(self.names(graph, orders={2: "name"}), ["a", "b", "C", "y", "z"])
        self.assertEqual(self.names(graph, orders={2: "oldest"}), ["C", "a", "b", "y", "z"])
        self.assertEqual(self.names(graph, orders={1: "oldest"}), ["b", "a", "C", "z", "y"])

    def test_only_an_unfolded_tag_with_something_to_sort_has_a_button(self):
        graph = self.graph()
        board = board_of(graph, opened(graph, orders={2: "name"}))
        self.assertEqual((board.cards[0].order, board.rows[0].order), ("added", "name"))
        folded = board_of(graph, opened(graph, 2))
        self.assertEqual((folded.cards[0].order, folded.rows[0].order), ("added", ""))
        single = build_graph([GraphResource(1, "a", "pdf", own=(1,))], [], self.TAGS)
        self.assertEqual(board_of(single).cards[0].order, "")

    def test_the_order_decides_what_a_long_list_shows(self):
        graph = build_graph(many(20), [], [GraphTag(1, "A")])
        self.assertEqual(self.names(graph)[0], "Doc 019")
        self.assertEqual(self.names(graph, orders={1: "name"}), [f"Doc {i:03}" for i in range(LIST_CAP)])


class FlowchartTest(unittest.TestCase):
    """A flowchart that belongs to a document."""

    TAGS = [GraphTag(1, "Maths"), GraphTag(2, "Thesis"), GraphTag(3, "Algebra", 1)]

    def graph(self, chart_tag, links=(), docs=3, attached=0):
        return build_graph(many(docs) + [
            GraphResource(90, "Chart", "flowchart", own=(chart_tag,), added=99.0, attached=attached)], links, self.TAGS)

    def test_it_is_listed_under_its_document_whatever_the_order(self):
        graph = self.graph(1)
        for order in ORDERS:
            board = board_of(graph, opened(graph, orders={1: order}))
            rows = [r for r in board.rows if r.type == "resource"]
            at = [r.id for r in rows].index(90)
            self.assertEqual((rows[at - 1].id, rows[at].nested, rows[at].last, rows[at].indent), (0, True, True, 1))
            self.assertEqual(board.belongs, ())

    def test_it_stays_with_its_document_in_a_long_list(self):
        graph = self.graph(1, docs=20)  # (document 0 is the oldest: past the cap)
        rows = board_of(graph).rows
        self.assertNotIn("r90", [r.key for r in rows])
        self.assertEqual(rows[-1].count, 13)
        keys = [r.key for r in board_of(graph, opened(graph, extra={90})).rows]
        self.assertEqual(keys[keys.index("r90") - 1], "r0")

    def test_under_another_tag_a_line_joins_them(self):
        graph = self.graph(2)
        self.assertEqual([(k.a, k.b) for k in board_of(graph).belongs], [("r90", "r0")])
        self.assertEqual([(k.a, k.b) for k in board_of(graph, opened(graph, 1)).belongs], [("r90", "t1")])
        self.assertEqual([(k.a, k.b) for k in board_of(graph, opened(graph, 2)).belongs], [("t2", "r0")])
        self.assertEqual(board_of(graph, Folding()).belongs, ())  # neither is shown
        self.assertEqual(board_of(graph).links, ())  # it is no link

    def test_the_line_is_not_hidden_by_a_link_between_the_same_two(self):
        board = board_of(self.graph(2, links=[(90, 0)]))
        self.assertNotEqual(board.belongs[0].line, board.links[0].line)

    def test_a_document_that_is_not_there_is_ignored(self):
        for attached in (777, 90, None):
            graph = self.graph(1, attached=attached)
            self.assertEqual((dict(graph.nested), board_of(graph).belongs), ({}, ()))


class ModelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def setUp(self):
        self.repo = SqliteTodoRepository(":memory:")
        self.ctl = TodoController(self.repo)
        for name in ("One", "Two", "Three"):
            self.ctl.addResource(f"https://{name}.example", name, [])
        ids = {r.name: r.id for r in self.repo.list_resources(self.ctl.currentWorkspaceId)}
        self.repo.add_note(ids["One"], None, f"@{{{ids['Two']}|Two}}")
        self.kg = self.ctl.resourceGraph

    def tearDown(self):
        self.repo.close()

    def test_builds_off_the_main_thread_result_arrives_later(self):
        self.assertFalse(self.kg.built)
        self.kg.rebuild()
        wait(300)
        self.assertTrue(self.kg.built)
        self.assertEqual(len(self.kg.nodes), 3)
        self.assertEqual(len(self.kg.edges), 1)

    def test_nothing_is_rebuilt_when_nothing_changed(self):
        calls = []
        real = self.kg._compute
        self.kg._compute = lambda *a: (calls.append(1), real(*a))[1]
        self.kg.rebuild()
        wait(200)
        self.kg.rebuild()
        wait(200)
        self.assertEqual(len(calls), 1)

    def test_the_order_is_remembered_per_workspace(self):
        client = ClientState(":memory:")
        self.addCleanup(client.close)
        home, other = self.repo.list_workspaces()[0].id, self.repo.create_workspace("Other").id
        first = TodoController(self.repo, client_state=client)
        first.resourceGraph.rebuild()
        wait(200)
        first.resourceGraph.cycleSort(UNTAGGED)
        self.assertEqual(client.workspace_setting(home, "graph_sorted_by_name"), "-1:oldest")

        again = TodoController(self.repo, client_state=client)  # the app is opened again
        graph = again.resourceGraph
        for workspace, order in ((home, "oldest"), (other, None), (home, "oldest")):
            again.setWorkspace(workspace)
            graph.rebuild()
            wait(200)
            graph.setAllOpen(True)
            self.assertEqual([c.order for c in graph.cards.rows], [order] if order else [])
        for order in ("name", "added"):
            graph.cycleSort(UNTAGGED)
            self.assertEqual(graph.cards.rows[0].order, order)
        self.assertIsNone(client.workspace_setting(home, "graph_sorted_by_name"))

    def test_orders_saved_before_there_were_three_still_count(self):
        self.assertEqual(_read_sorts("3,-1"), {3: "name", -1: "name"})
        orders = {-1: "oldest", 3: "name", 8: "oldest"}
        self.assertEqual(_read_sorts(_write_sorts(orders)), orders)
        self.assertEqual(_read_sorts("x,4:sideways,,"), {})

    def test_loading_shows_only_when_it_takes_long(self):
        real = self.kg._compute
        release = threading.Event()
        self.kg._compute = lambda *a: (release.wait(2), real(*a))[1]
        self.kg._delay.setInterval(60)
        shown = []
        self.kg.loadingChanged.connect(lambda: shown.append(self.kg.loading))
        self.kg.rebuild()
        self.assertFalse(self.kg.loading)  # not at once
        wait(200)
        self.assertTrue(self.kg.loading)
        release.set()
        wait(300)
        self.assertFalse(self.kg.loading)
        self.assertTrue(self.kg.built)
        self.assertEqual(shown, [True, False])

    def test_a_quick_build_never_shows_the_indicator(self):
        shown = []
        self.kg.loadingChanged.connect(lambda: shown.append(self.kg.loading))
        self.kg.rebuild()
        wait(300)
        self.assertEqual(shown, [])

    def test_the_point_under_the_mouse(self):
        self.kg.rebuild()
        wait(200)
        title = self.kg.rowAt(10, 10)
        self.assertEqual((title["type"], title["name"]), ("card", "Untagged"))
        self.assertEqual(self.kg.rowAt(10, HEADER_H + ROW_H / 2), {})  # folded
        self.kg.toggle(UNTAGGED)
        self.kg.cycleSort(UNTAGGED)
        self.kg.cycleSort(UNTAGGED)  # by name
        row = self.kg.rowAt(10, HEADER_H + ROW_H / 2)
        self.assertEqual((row["type"], row["name"], row["count"]), ("resource", "One", 1))
        self.assertEqual(self.kg.rowAt(-5, 10), {})
        self.assertEqual([n["name"] for n in self.kg.neighbours(row["id"])], ["Two"])

    def test_folding_survives_other_data(self):
        self.kg.rebuild()
        wait(200)
        self.assertEqual(len(self.kg.rows.rows), 0)
        self.kg.toggle(UNTAGGED)
        self.assertEqual(len(self.kg.rows.rows), 3)
        self.ctl.addResource("https://four.example", "Four", [])
        self.kg.rebuild()
        wait(200)
        self.assertEqual((len(self.kg.rows.rows), self.kg.cards.rows[0].count), (4, 4))
        self.kg.setAllOpen(False)
        self.assertEqual(len(self.kg.rows.rows), 0)
        self.kg.reveal([self.kg.nodes[0]["id"]])
        self.assertEqual(len(self.kg.rows.rows), 4)

    def test_failures_are_reported_and_retried(self):
        errors = []
        self.kg.error.connect(errors.append)
        real = self.kg._compute

        def boom(*a):
            raise RuntimeError("boom")

        self.kg._compute = boom
        self.kg.rebuild()
        wait(300)
        self.assertEqual(len(errors), 1)
        self.assertFalse(self.kg.loading)
        self.kg._compute = real
        self.kg.rebuild()  # the failed input was forgotten, so this builds
        wait(300)
        self.assertTrue(self.kg.built)


if __name__ == "__main__":
    unittest.main()
