import os
import tempfile
import unittest

from server.storage import TaskRepository


class TaskRepositoryTest(unittest.TestCase):
    def setUp(self):
        self.repo = TaskRepository(":memory:")

    def tearDown(self):
        self.repo.close()

    def test_empty_on_start(self):
        self.assertEqual(self.repo.list_all(), [])

    def test_add_and_get(self):
        task = self.repo.add("Написать ТЗ", "черновик", created_by="ann")
        self.assertEqual(task.id, 1)
        self.assertEqual(task.version, 1)
        self.assertEqual(task.created_by, "ann")
        self.assertTrue(task.created_at)
        self.assertEqual(self.repo.get(1), task)

    def test_get_missing_returns_none(self):
        self.assertIsNone(self.repo.get(42))

    def test_list_sorted_by_id(self):
        for title in ("a", "b", "c"):
            self.repo.add(title)
        self.assertEqual([t.title for t in self.repo.list_all()], ["a", "b", "c"])

    def test_update_increments_version(self):
        self.repo.add("a")
        task = self.repo.update(1, {"status": "done", "description": "x"})
        self.assertEqual((task.status, task.description, task.version),
                         ("done", "x", 2))

    def test_update_missing_returns_none(self):
        self.assertIsNone(self.repo.update(5, {"title": "x"}))

    def test_update_rejects_unknown_fields(self):
        self.repo.add("a")
        with self.assertRaises(ValueError):
            self.repo.update(1, {"version": 100})

    def test_update_without_fields_changes_nothing(self):
        self.repo.add("a")
        self.assertEqual(self.repo.update(1, {}).version, 1)

    def test_delete(self):
        self.repo.add("a")
        self.assertTrue(self.repo.delete(1))
        self.assertFalse(self.repo.delete(1))
        self.assertIsNone(self.repo.get(1))

    def test_toggle_vote(self):
        self.repo.add("a")
        self.assertTrue(self.repo.toggle_vote(1, "ann"))
        self.assertTrue(self.repo.toggle_vote(1, "bob"))
        self.assertEqual(self.repo.get(1).voters, ["ann", "bob"])
        self.assertFalse(self.repo.toggle_vote(1, "ann"))
        self.assertEqual(self.repo.get(1).voters, ["bob"])

    def test_vote_for_missing_task(self):
        self.assertIsNone(self.repo.toggle_vote(9, "ann"))

    def test_delete_cascades_votes(self):
        self.repo.add("a")
        self.repo.toggle_vote(1, "ann")
        self.repo.delete(1)
        self.repo.add("b")  # новая задача не должна унаследовать голоса
        self.assertEqual(self.repo.list_all()[0].voters, [])

    def test_sql_injection_is_harmless(self):
        title = "x'); DROP TABLE tasks; --"
        self.repo.add(title)
        self.assertEqual(self.repo.get(1).title, title)


class PersistenceTest(unittest.TestCase):
    def test_data_survives_restart(self):
        fd, path = tempfile.mkstemp(suffix=".db")
        os.close(fd)
        try:
            repo = TaskRepository(path)
            repo.add("persist", "me")
            repo.close()
            repo = TaskRepository(path)
            self.assertEqual(repo.get(1).description, "me")
            repo.close()
        finally:
            os.remove(path)


if __name__ == "__main__":
    unittest.main()
