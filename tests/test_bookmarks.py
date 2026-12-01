import unittest

from PySide6.QtGui import QGuiApplication

from dailytodo.storage import RepositoryError, SqliteTodoRepository
from dailytodo.ui import NotesSession


class BookmarkRepositoryTest(unittest.TestCase):
    def setUp(self):
        self.repo = SqliteTodoRepository(":memory:")
        ws = self.repo.list_workspaces()[0].id
        self.res = self.repo.add_resource(ws, r"C:\a.pdf", "a").id
        self.other = self.repo.add_resource(ws, r"C:\b.pdf", "b").id

    def tearDown(self):
        self.repo.close()

    def test_bookmarks_are_listed_by_page_per_resource(self):
        self.repo.add_bookmark(self.res, 12, "Results")
        self.repo.add_bookmark(self.res, 3, "  Intro  ")
        self.repo.add_bookmark(self.other, 1, "Elsewhere")
        listed = self.repo.list_bookmarks(self.res)
        self.assertEqual([(b.page, b.title) for b in listed], [(3, "Intro"), (12, "Results")])

    def test_a_bookmark_needs_a_title_and_a_page(self):
        with self.assertRaises(RepositoryError):
            self.repo.add_bookmark(self.res, 1, "   ")
        with self.assertRaises(RepositoryError):
            self.repo.add_bookmark(self.res, 0, "Nowhere")
        b = self.repo.add_bookmark(self.res, 1, "Start")
        with self.assertRaises(RepositoryError):
            self.repo.rename_bookmark(b.id, "")

    def test_rename_delete_and_restore(self):
        b = self.repo.add_bookmark(self.res, 4, "Old")
        self.repo.rename_bookmark(b.id, "New")
        self.assertEqual(self.repo.list_bookmarks(self.res)[0].title, "New")
        renamed = self.repo.list_bookmarks(self.res)[0]
        self.repo.delete_bookmark(b.id)
        self.assertEqual(self.repo.list_bookmarks(self.res), [])
        self.repo.restore_bookmark(renamed)
        self.assertEqual(self.repo.list_bookmarks(self.res), [renamed])

    def test_bookmarks_go_with_their_resource(self):
        self.repo.add_bookmark(self.res, 2, "Gone soon")
        self.repo.delete_resource(self.res)
        self.assertEqual(self.repo.list_bookmarks(self.res), [])


class BookmarkSessionTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QGuiApplication.instance() or QGuiApplication([])

    def setUp(self):
        self.repo = SqliteTodoRepository(":memory:")
        ws = self.repo.list_workspaces()[0].id
        self.res = self.repo.add_resource(ws, r"C:\a.pdf", "a").id
        self.repo.add_bookmark(self.res, 5, "Five")
        self.undo = []
        self.session = NotesSession(self.repo, self.res, debounce_ms=30,
                                    undo_sink=lambda msg, restore: self.undo.append(restore))
        self.errors = []
        self.session.error.connect(self.errors.append)

    def tearDown(self):
        self.repo.close()

    def test_loads_adds_renames_and_deletes_with_undo(self):
        self.session.loadNow(1)
        self.assertEqual([b["title"] for b in self.session.bookmarks], ["Five"])
        new_id = self.session.addBookmark(2, "Two")
        self.assertGreater(new_id, 0)
        self.assertEqual([(b["page"], b["title"]) for b in self.session.bookmarks],
                         [(2, "Two"), (5, "Five")])
        self.session.renameBookmark(new_id, "Second")
        self.assertEqual(self.session.bookmarks[0]["title"], "Second")
        self.session.deleteBookmark(new_id)
        self.assertEqual([b["title"] for b in self.session.bookmarks], ["Five"])
        self.undo.pop()()
        self.assertEqual([b["title"] for b in self.session.bookmarks], ["Second", "Five"])
        self.assertEqual(self.errors, [])

    def test_an_empty_title_is_reported_not_saved(self):
        self.session.loadNow(1)
        self.assertEqual(self.session.addBookmark(3, " "), -1)
        self.assertEqual(len(self.errors), 1)
        self.assertEqual(len(self.session.bookmarks), 1)


if __name__ == "__main__":
    unittest.main()
