"""Регрессионные тесты на исправленные дефекты.

Каждый класс соответствует одному баг-репорту. Тест падал на старой
версии кода и проходит после исправления.
"""
import json
import socket
import unittest
from datetime import date
from unittest import mock

from common.models import Task
from common.protocol import (MAX_REQUEST_SIZE, MAX_RESPONSE_SIZE,
                             ProtocolError, decode, encode)
from server.service import TaskService, ValidationError
from server.storage import TaskRepository
from tests.helpers import TIMEOUT, ServerThread, TestClient


class ServerCase(unittest.TestCase):
    def setUp(self):
        self.server = ServerThread().start()
        self.clients = []

    def tearDown(self):
        for c in self.clients:
            c.close()
        self.server.stop()

    def client(self, name):
        c = TestClient(self.server.port, name)
        self.clients.append(c)
        return c

    def raw_hello(self, name):
        """Отправляет hello через «голый» сокет и возвращает первый ответ."""
        sock = socket.create_connection(("127.0.0.1", self.server.port), TIMEOUT)
        stream = sock.makefile("rb")
        try:
            sock.sendall(encode("hello", {"username": name}, 1))
            return json.loads(stream.readline())
        finally:
            stream.close()
            sock.close()


class Bug1LargeTaskListTest(ServerCase):
    """Баг 1 (критичный): при большом списке задач (> 64 КиБ) сервер
    переставал рассылать список, а новые клиенты получали ошибку."""

    COUNT = 40  # 40 задач x 2000 символов кириллицы ~ 175 КиБ

    def test_large_list_is_broadcast_and_delivered_to_new_client(self):
        ann = self.client("ann")
        for i in range(self.COUNT):
            ann.conn.add_task(f"Задача {i}", "я" * 2000)
            ann.wait_for("ok")
        ann.wait_for("tasks", lambda m: len(m["payload"]["tasks"]) == self.COUNT)
        size = len(json.dumps([t.to_dict() for t in ann.conn.tasks],
                              ensure_ascii=False).encode())
        self.assertGreater(size, MAX_REQUEST_SIZE)  # действительно «большой»
        bob = self.client("bob")                      # новый клиент
        self.assertEqual(len(bob.conn.tasks), self.COUNT)
        self.assertEqual(bob.conn.tasks[0].description, "я" * 2000)

    def test_response_limit_is_separate_from_request_limit(self):
        big = {"x": "a" * (MAX_REQUEST_SIZE * 2)}
        with self.assertRaises(ProtocolError):
            encode("tasks", big)  # команда клиента такого размера запрещена
        data = encode("tasks", big, max_size=MAX_RESPONSE_SIZE)
        self.assertEqual(decode(data, max_size=MAX_RESPONSE_SIZE)["payload"], big)

    def test_task_limit(self):
        repo = TaskRepository(":memory:")
        service = TaskService(repo)
        with mock.patch("server.service.MAX_TASKS", 3):
            for i in range(3):
                service.add_task({"title": f"T{i}"}, "ann")
            with self.assertRaises(ValidationError):
                service.add_task({"title": "лишняя"}, "ann")
        self.assertEqual(repo.count(), 3)
        repo.close()

    def test_worst_case_fits_response_limit(self):
        """MAX_TASKS задач максимального размера помещаются в лимит ответа."""
        from server.service import MAX_DESCRIPTION, MAX_NAME, MAX_TASKS, MAX_TITLE
        task = Task(id=MAX_TASKS, title="\x01" * MAX_TITLE,
                    description="\x01" * MAX_DESCRIPTION,  # худший случай: \u0001
                    assignee="я" * MAX_NAME, created_by="я" * MAX_NAME,
                    due_date="2026-12-31", created_at="2026-12-07T00:00:00+00:00",
                    updated_at="2026-12-07T00:00:00+00:00", version=10 ** 6,
                    voters=["я" * MAX_NAME] * 10)
        one = len(json.dumps(task.to_dict(), ensure_ascii=False).encode()) + 2
        self.assertLess(one * MAX_TASKS, MAX_RESPONSE_SIZE)


class Bug2DuplicateNameTest(ServerCase):
    """Баг 2 (высокий): два клиента могли войти под одним именем."""

    def test_second_client_with_same_name_rejected(self):
        self.client("Виктор")
        reply = self.raw_hello("Виктор")
        self.assertEqual(reply["type"], "error")
        self.assertEqual(reply["payload"]["code"], "validation_error")
        self.assertIn("уже используется", reply["payload"]["message"])

    def test_name_check_ignores_case_and_spaces(self):
        self.client("Виктор")
        self.assertEqual(self.raw_hello("  виктор ")["type"], "error")

    def test_other_names_still_allowed(self):
        self.client("Виктор")
        self.assertEqual(self.raw_hello("Юрий")["type"], "welcome")

    def test_name_is_released_after_disconnect(self):
        viktor, arsen = self.client("Виктор"), self.client("Арсен")
        viktor.close()
        self.clients.remove(viktor)
        arsen.wait_for("tasks", lambda m: m["payload"]["online"] == ["Арсен"])
        self.client("Виктор")  # не должно быть исключения

    def test_rejected_client_is_not_shown_online(self):
        arsen = self.client("Арсен")
        self.raw_hello("АРСЕН")
        arsen.conn.list_tasks()
        msg = arsen.wait_for("tasks")
        self.assertEqual(msg["payload"]["online"], ["Арсен"])


class Bug4OverdueTest(unittest.TestCase):
    """Баг 4 (средний): просроченные задачи не выделялись.

    Отрисовка проверяется вручную, здесь - правило «что считать просрочкой».
    """

    TODAY = date(2026, 11, 8)

    def check(self, due, status="todo"):
        return Task(id=1, title="T", due_date=due, status=status).is_overdue(self.TODAY)

    def test_past_date_is_overdue(self):
        self.assertTrue(self.check("2026-11-07"))
        self.assertTrue(self.check("2026-11-07", "in_progress"))

    def test_today_and_future_are_not_overdue(self):
        self.assertFalse(self.check("2026-11-08"))
        self.assertFalse(self.check("2026-12-31"))

    def test_done_task_is_never_overdue(self):
        self.assertFalse(self.check("2020-01-01", "done"))

    def test_no_or_bad_date_is_not_overdue(self):
        self.assertFalse(self.check(""))
        self.assertFalse(self.check("07.11.2026"))


if __name__ == "__main__":
    unittest.main()
