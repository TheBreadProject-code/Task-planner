"""Сетевой слой клиента. Не зависит от GUI, поэтому легко тестируется."""
import itertools
import logging
import socket
import threading
from typing import Any, Callable, Dict, List, Optional

from common.models import Task
from common.protocol import (MAX_RESPONSE_SIZE, MsgType, ProtocolError,
                             decode, encode)

log = logging.getLogger("client")

MessageHandler = Callable[[Dict[str, Any]], None]


class ServerConnection:
    """Соединение с сервером.

    Отправка команд выполняется в вызывающем потоке, приём сообщений -
    в фоновом потоке. Каждое входящее сообщение передаётся в on_message
    (внимание: вызывается из фонового потока!).
    """

    def __init__(self, host: str, port: int, username: str,
                 on_message: Optional[MessageHandler] = None,
                 on_disconnect: Optional[Callable[[], None]] = None) -> None:
        self.host = host
        self.port = port
        self.username = username
        self.on_message = on_message
        self.on_disconnect = on_disconnect
        self.tasks: List[Task] = []
        self.online: List[str] = []
        self.revision = -1
        self.authorized = False  # сервер ответил welcome
        self._sock: Optional[socket.socket] = None
        self._reader: Optional[threading.Thread] = None
        self._send_lock = threading.Lock()
        self._ids = itertools.count(1)
        self._closing = False

    @property
    def connected(self) -> bool:
        return self._sock is not None

    def connect(self, timeout: float = 5.0) -> None:
        self._sock = socket.create_connection((self.host, self.port), timeout)
        self._sock.settimeout(None)
        self._closing = False
        self._reader = threading.Thread(target=self._read_loop,
                                        name="server-reader", daemon=True)
        self._reader.start()
        self.send(MsgType.HELLO, {"username": self.username})

    def close(self) -> None:
        self._closing = True
        if self._sock is not None:
            try:
                self._sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self._sock.close()
        if self._reader is not None and self._reader is not threading.current_thread():
            self._reader.join(timeout=2)
        self._sock = None

    # ---- команды ------------------------------------------------------
    def send(self, msg_type: str, payload: Optional[Dict[str, Any]] = None) -> int:
        if self._sock is None:
            raise ConnectionError("Нет соединения с сервером")
        request_id = next(self._ids)
        data = encode(msg_type, payload, request_id)
        with self._send_lock:
            self._sock.sendall(data)
        return request_id

    def list_tasks(self) -> int:
        return self.send(MsgType.LIST_TASKS)

    def add_task(self, title: str, description: str = "", **extra: Any) -> int:
        return self.send(MsgType.ADD_TASK,
                         {"title": title, "description": description, **extra})

    def update_task(self, task_id: int, expected_version: Optional[int] = None,
                    **fields: Any) -> int:
        payload: Dict[str, Any] = {"id": task_id, **fields}
        if expected_version is not None:
            payload["expected_version"] = expected_version
        return self.send(MsgType.UPDATE_TASK, payload)

    def set_status(self, task_id: int, status: str) -> int:
        return self.update_task(task_id, status=status)

    def set_description(self, task_id: int, description: str) -> int:
        return self.update_task(task_id, description=description)

    def delete_task(self, task_id: int) -> int:
        return self.send(MsgType.DELETE_TASK, {"id": task_id})

    def vote(self, task_id: int) -> int:
        return self.send(MsgType.VOTE, {"id": task_id})

    # ---- приём ---------------------------------------------------------
    def _read_loop(self) -> None:
        sock = self._sock
        if sock is None:
            return
        stream = sock.makefile("rb")
        try:
            while True:
                # сообщения сервера со списком задач могут быть большими
                line = stream.readline(MAX_RESPONSE_SIZE + 1)
                if not line:
                    break
                try:
                    message = decode(line, max_size=MAX_RESPONSE_SIZE)
                except ProtocolError as exc:
                    log.warning("Некорректное сообщение от сервера: %s", exc)
                    continue
                self._handle(message)
        except (OSError, ValueError):
            pass
        finally:
            stream.close()
            if not self._closing:
                sock, self._sock = self._sock, None
                if sock is not None:
                    sock.close()
                if self.on_disconnect:
                    self.on_disconnect()

    def _handle(self, message: Dict[str, Any]) -> None:
        if message["type"] == MsgType.WELCOME:
            self.authorized = True
        elif message["type"] == MsgType.TASKS:
            payload = message["payload"]
            self.tasks = [Task.from_dict(t) for t in payload.get("tasks", [])]
            self.online = payload.get("online", [])
            self.revision = payload.get("revision", self.revision)
        if self.on_message:
            self.on_message(message)

    def find_task(self, task_id: int) -> Optional[Task]:
        return next((t for t in self.tasks if t.id == task_id), None)
