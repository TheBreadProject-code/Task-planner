import unittest

from server.service import (ConflictError, NotFoundError, TaskService,
                            ValidationError, validate_username)
from server.storage import TaskRepository


class TaskServiceTest(unittest.TestCase):
    def setUp(self):
        self.repo = TaskRepository(":memory:")
        self.service = TaskService(self.repo)

    def tearDown(self):
        self.repo.close()

    # --- добавление -------------------------------------------------------
    def test_add_minimal(self):
        task = self.service.add_task({"title": "  Задача  "}, "ann")
        self.assertEqual(task.title, "Задача")  # пробелы обрезаются
        self.assertEqual(task.status, "todo")
        self.assertEqual(task.created_by, "ann")
        self.assertEqual(self.service.revision, 1)

    def test_add_full(self):
        task = self.service.add_task({
            "title": "T", "description": "D", "status": "in_progress",
            "priority": "high", "assignee": "bob", "due_date": "2026-12-31",
        }, "ann")
        self.assertEqual((task.status, task.priority, task.assignee, task.due_date),
                         ("in_progress", "high", "bob", "2026-12-31"))

    def test_add_ignores_service_fields(self):
        task = self.service.add_task({"title": "T", "version": 99, "id": 5}, "a")
        self.assertEqual((task.id, task.version), (1, 1))

    def test_add_invalid(self):
        cases = [{}, {"title": ""}, {"title": "   "}, {"title": 5},
                 {"title": "x" * 201}, {"title": "T", "description": "x" * 2001},
                 {"title": "T", "status": "closed"},
                 {"title": "T", "priority": "urgent"},
                 {"title": "T", "due_date": "31.12.2026"},
                 {"title": "T", "due_date": "2026-02-30"},
                 {"title": "T", "assignee": "x" * 51}]
        for data in cases:
            with self.subTest(data=str(data)[:60]):
                with self.assertRaises(ValidationError):
                    self.service.add_task(data, "ann")
        self.assertEqual(self.service.list_tasks(), [])
        self.assertEqual(self.service.revision, 0)

    # --- изменение --------------------------------------------------------
    def test_update_status_and_description(self):
        self.service.add_task({"title": "T"}, "ann")
        task = self.service.update_task({"id": 1, "status": "done",
                                         "description": "готово"})
        self.assertEqual((task.status, task.description, task.version),
                         ("done", "готово", 2))

    def test_update_with_correct_version(self):
        self.service.add_task({"title": "T"}, "ann")
        task = self.service.update_task({"id": 1, "title": "N",
                                         "expected_version": 1})
        self.assertEqual(task.title, "N")

    def test_update_conflict(self):
        self.service.add_task({"title": "T"}, "ann")
        self.service.update_task({"id": 1, "status": "done"})  # версия 2
        with self.assertRaises(ConflictError):
            self.service.update_task({"id": 1, "title": "old",
                                      "expected_version": 1})
        self.assertEqual(self.repo.get(1).title, "T")

    def test_update_errors(self):
        self.service.add_task({"title": "T"}, "ann")
        with self.assertRaises(NotFoundError):
            self.service.update_task({"id": 99, "title": "x"})
        for data in ({"title": "x"}, {"id": "1", "title": "x"},
                     {"id": 0, "title": "x"}, {"id": True, "title": "x"},
                     {"id": 1}, {"id": 1, "title": ""},
                     {"id": 1, "status": "x"},
                     {"id": 1, "title": "x", "expected_version": "1"}):
            with self.subTest(data=data):
                with self.assertRaises(ValidationError):
                    self.service.update_task(data)

    # --- удаление и голосование -----------------------------------------
    def test_delete(self):
        self.service.add_task({"title": "T"}, "ann")
        self.assertEqual(self.service.delete_task({"id": 1}), 1)
        self.assertEqual(self.service.list_tasks(), [])
        with self.assertRaises(NotFoundError):
            self.service.delete_task({"id": 1})

    def test_vote(self):
        self.service.add_task({"title": "T"}, "ann")
        self.assertTrue(self.service.vote({"id": 1}, "bob"))
        self.assertFalse(self.service.vote({"id": 1}, "bob"))
        with self.assertRaises(NotFoundError):
            self.service.vote({"id": 2}, "bob")

    def test_revision_grows_on_every_change(self):
        self.service.add_task({"title": "T"}, "ann")
        self.service.update_task({"id": 1, "status": "done"})
        self.service.vote({"id": 1}, "ann")
        self.service.delete_task({"id": 1})
        self.assertEqual(self.service.revision, 4)


class UsernameTest(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(validate_username(" Анна "), "Анна")

    def test_invalid(self):
        for value in (None, "", "  ", 1, "x" * 51):
            with self.subTest(value=value):
                with self.assertRaises(ValidationError):
                    validate_username(value)


if __name__ == "__main__":
    unittest.main()
