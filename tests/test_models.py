import unittest

from common.models import Task


class TaskModelTest(unittest.TestCase):
    def test_defaults(self):
        task = Task(id=1, title="A")
        self.assertEqual(task.status, "todo")
        self.assertEqual(task.priority, "medium")
        self.assertEqual(task.votes, 0)

    def test_to_dict_contains_votes(self):
        data = Task(id=1, title="A", voters=["ann", "bob"]).to_dict()
        self.assertEqual(data["votes"], 2)
        self.assertEqual(data["voters"], ["ann", "bob"])

    def test_from_dict_ignores_unknown_fields(self):
        task = Task.from_dict({"id": 3, "title": "B", "votes": 5, "junk": 1})
        self.assertEqual((task.id, task.title, task.votes), (3, "B", 0))

    def test_roundtrip(self):
        task = Task(id=2, title="T", description="d", status="done",
                    voters=["x"])
        self.assertEqual(Task.from_dict(task.to_dict()), task)


if __name__ == "__main__":
    unittest.main()
