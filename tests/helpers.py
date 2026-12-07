"""Вспомогательные средства для интеграционных тестов."""
import asyncio
import queue
import threading
from typing import Any, Callable, Dict, Optional

from client.connection import ServerConnection
from server.server import TaskServer
from server.service import TaskService
from server.storage import TaskRepository

TIMEOUT = 3.0


class ServerThread:
    """Запускает настоящий TaskServer на случайном порту в фоновом потоке."""

    def __init__(self) -> None:
        self.repo = TaskRepository(":memory:")
        self.server = TaskServer(TaskService(self.repo), "127.0.0.1", 0)
        self.loop = asyncio.new_event_loop()
        self._thread = threading.Thread(target=self.loop.run_forever, daemon=True)

    @property
    def port(self) -> int:
        return self.server.port

    def start(self) -> "ServerThread":
        self._thread.start()
        asyncio.run_coroutine_threadsafe(self.server.start(), self.loop).result(TIMEOUT)
        return self

    def stop(self) -> None:
        asyncio.run_coroutine_threadsafe(self.server.stop(), self.loop).result(TIMEOUT)
        self.loop.call_soon_threadsafe(self.loop.stop)
        self._thread.join(TIMEOUT)
        self.loop.close()
        self.repo.close()


class TestClient:
    """Обёртка над ServerConnection, складывающая входящие сообщения в очередь."""

    __test__ = False  # не тестовый класс для pytest

    def __init__(self, port: int, username: str) -> None:
        self.inbox: "queue.Queue[Dict[str, Any]]" = queue.Queue()
        self.conn = ServerConnection("127.0.0.1", port, username,
                                     on_message=self.inbox.put)
        self.conn.connect()
        self.wait_for("welcome")
        self.wait_for("tasks")

    def wait_for(self, msg_type: str,
                 predicate: Optional[Callable[[Dict[str, Any]], bool]] = None,
                 timeout: float = TIMEOUT) -> Dict[str, Any]:
        """Ждёт сообщение нужного типа, пропуская остальные."""
        while True:
            message = self.inbox.get(timeout=timeout)
            if message["type"] == msg_type and (predicate is None
                                                or predicate(message)):
                return message

    def close(self) -> None:
        self.conn.close()
