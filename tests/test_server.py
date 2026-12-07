"""Интеграционные тесты: настоящий сервер + настоящие TCP-клиенты."""
import json
import socket
import unittest

from common.protocol import MAX_MESSAGE_SIZE, encode
from tests.helpers import TIMEOUT, ServerThread, TestClient


class RawSocket:
    """Клиент «без обёрток» для проверки протокола на низком уровне."""

    def __init__(self, port):
        self.sock = socket.create_connection(("127.0.0.1", port), TIMEOUT)
        self.file = self.sock.makefile("rb")

    def send_raw(self, data: bytes):
        self.sock.sendall(data)

    def recv(self):
        return json.loads(self.file.readline())

    def close(self):
        self.file.close()
        self.sock.close()


class ServerTestCase(unittest.TestCase):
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

    def raw(self):
        c = RawSocket(self.server.port)
        self.clients.append(c)
        return c


class ProtocolLevelTest(ServerTestCase):
    def test_hello_returns_welcome_and_snapshot(self):
        c = self.raw()
        c.send_raw(encode("hello", {"username": "ann"}, 1))
        welcome = c.recv()
        self.assertEqual(welcome["type"], "welcome")
        self.assertEqual(welcome["request_id"], 1)
        snapshot = c.recv()
        self.assertEqual(snapshot["type"], "tasks")
        self.assertEqual(snapshot["payload"]["tasks"], [])
        self.assertEqual(snapshot["payload"]["online"], ["ann"])

    def test_commands_require_hello(self):
        c = self.raw()
        c.send_raw(encode("add_task", {"title": "x"}, 5))
        reply = c.recv()
        self.assertEqual(reply["type"], "error")
        self.assertEqual(reply["payload"]["code"], "unauthorized")
        self.assertEqual(reply["request_id"], 5)

    def test_invalid_json_does_not_break_connection(self):
        c = self.raw()
        c.send_raw(b"{broken json\n")
        self.assertEqual(c.recv()["payload"]["code"], "bad_request")
        c.send_raw(encode("hello", {"username": "ann"}))
        self.assertEqual(c.recv()["type"], "welcome")

    def test_unknown_type(self):
        c = self.raw()
        c.send_raw(encode("hello", {"username": "ann"}))
        c.recv(), c.recv()
        c.send_raw(encode("format_disk", {}, 2))
        self.assertEqual(c.recv()["payload"]["code"], "bad_request")

    def test_empty_username_rejected(self):
        c = self.raw()
        c.send_raw(encode("hello", {"username": "  "}))
        self.assertEqual(c.recv()["payload"]["code"], "validation_error")

    def test_too_long_message_closes_connection(self):
        c = self.raw()
        c.send_raw(b"x" * (MAX_MESSAGE_SIZE + 10) + b"\n")
        self.assertEqual(c.recv()["payload"]["code"], "bad_request")
        self.assertEqual(c.file.readline(), b"")  # сервер закрыл соединение


class ScenarioTest(ServerTestCase):
    """Сценарии прецедентов через клиентский ServerConnection."""

    def test_add_task_is_broadcast_to_all_clients(self):
        ann, bob = self.client("ann"), self.client("bob")
        rid = ann.conn.add_task("Сделать отчёт", "глава 1")
        ok = ann.wait_for("ok")
        self.assertEqual(ok["request_id"], rid)
        msg = bob.wait_for("tasks", lambda m: m["payload"]["tasks"])
        task = msg["payload"]["tasks"][0]
        self.assertEqual((task["title"], task["created_by"]),
                         ("Сделать отчёт", "ann"))
        self.assertEqual(bob.conn.tasks[0].description, "глава 1")

    def test_full_lifecycle(self):
        ann, bob = self.client("ann"), self.client("bob")
        ann.conn.add_task("T")
        task_id = ann.wait_for("ok")["payload"]["id"]

        bob.conn.set_status(task_id, "in_progress")
        bob.wait_for("ok")
        ann.wait_for("tasks", lambda m: m["payload"]["tasks"][0]["status"]
                     == "in_progress")

        bob.conn.set_description(task_id, "новое описание")
        bob.wait_for("ok")
        ann.wait_for("tasks", lambda m: m["payload"]["tasks"][0]["description"]
                     == "новое описание")

        ann.conn.delete_task(task_id)
        ann.wait_for("ok")
        bob.wait_for("tasks", lambda m: m["payload"]["tasks"] == [])
        self.assertEqual(bob.conn.tasks, [])

    def test_assign_and_vote(self):
        ann, bob = self.client("ann"), self.client("bob")
        ann.conn.add_task("T", priority="high")
        task_id = ann.wait_for("ok")["payload"]["id"]
        ann.conn.update_task(task_id, assignee="bob")
        ann.wait_for("ok")
        bob.conn.vote(task_id)
        self.assertTrue(bob.wait_for("ok")["payload"]["voted"])
        ann.conn.vote(task_id)
        ann.wait_for("ok")
        msg = bob.wait_for("tasks", lambda m: m["payload"]["tasks"][0]["votes"] == 2)
        task = msg["payload"]["tasks"][0]
        self.assertEqual(task["assignee"], "bob")
        self.assertEqual(task["voters"], ["ann", "bob"])

    def test_concurrent_edit_conflict(self):
        ann, bob = self.client("ann"), self.client("bob")
        ann.conn.add_task("T")
        task_id = ann.wait_for("ok")["payload"]["id"]
        # оба видят версию 1 и пытаются изменить задачу
        ann.conn.update_task(task_id, expected_version=1, title="ann's")
        self.assertEqual(ann.wait_for("ok")["payload"]["version"], 2)
        bob.conn.update_task(task_id, expected_version=1, title="bob's")
        err = bob.wait_for("error")
        self.assertEqual(err["payload"]["code"], "conflict")
        self.assertEqual(self.server.repo.get(task_id).title, "ann's")

    def test_errors_are_sent_only_to_sender(self):
        ann, bob = self.client("ann"), self.client("bob")
        ann.conn.delete_task(777)
        self.assertEqual(ann.wait_for("error")["payload"]["code"], "not_found")
        bob.conn.list_tasks()
        bob.wait_for("tasks")
        types = [bob.inbox.get_nowait()["type"] for _ in range(bob.inbox.qsize())]
        self.assertNotIn("error", types)

    def test_new_client_receives_current_list(self):
        ann = self.client("ann")
        for i in range(3):
            ann.conn.add_task(f"T{i}")
            ann.wait_for("ok")
        carl = self.client("carl")
        self.assertEqual([t.title for t in carl.conn.tasks], ["T0", "T1", "T2"])

    def test_online_list_updates_on_disconnect(self):
        ann, bob = self.client("ann"), self.client("bob")
        ann.wait_for("tasks", lambda m: m["payload"]["online"] == ["ann", "bob"])
        bob.close()
        self.clients.remove(bob)
        ann.wait_for("tasks", lambda m: m["payload"]["online"] == ["ann"])

    def test_many_clients_get_same_state(self):
        clients = [self.client(f"user{i}") for i in range(5)]
        for i, c in enumerate(clients):
            c.conn.add_task(f"task from {i}")
            c.wait_for("ok")
        for c in clients:
            c.wait_for("tasks", lambda m: len(m["payload"]["tasks"]) == 5)
            c.conn.list_tasks()
            c.wait_for("tasks")
        revisions = {c.conn.revision for c in clients}
        self.assertEqual(revisions, {5})

    def test_client_detects_server_shutdown(self):
        import threading
        lost = threading.Event()
        ann = self.client("ann")
        ann.conn.on_disconnect = lost.set
        self.server.stop()
        self.assertTrue(lost.wait(TIMEOUT))
        self.assertFalse(ann.conn.connected)
        with self.assertRaises(ConnectionError):
            ann.conn.list_tasks()
        self.server = ServerThread().start()  # для tearDown


if __name__ == "__main__":
    unittest.main()
