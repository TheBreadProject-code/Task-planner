"""Протокол обмена клиент-сервер.

Транспорт - TCP. Каждое сообщение - один JSON-объект в кодировке UTF-8,
завершающийся символом перевода строки (формат JSON Lines):

    {"type": "add_task", "request_id": 3, "payload": {"title": "..."}}

Ограничения размера разные для двух направлений:
* клиент -> сервер: команды маленькие, лимит защищает сервер от засорения памяти;
* сервер -> клиент: сообщение tasks содержит весь список задач, поэтому
  лимит рассчитан на MAX_TASKS задач максимального размера с запасом.
"""
import json
from typing import Any, Dict, Optional

PROTOCOL_VERSION = 1
ENCODING = "utf-8"
MAX_REQUEST_SIZE = 64 * 1024            # байт, клиент -> сервер
MAX_RESPONSE_SIZE = 16 * 1024 * 1024    # байт, сервер -> клиент
MAX_MESSAGE_SIZE = MAX_REQUEST_SIZE     # старое имя, оставлено для совместимости


class MsgType:
    """Типы сообщений."""

    # клиент -> сервер
    HELLO = "hello"
    LIST_TASKS = "list_tasks"
    ADD_TASK = "add_task"
    UPDATE_TASK = "update_task"
    DELETE_TASK = "delete_task"
    VOTE = "vote"
    # сервер -> клиент
    WELCOME = "welcome"
    TASKS = "tasks"
    OK = "ok"
    ERROR = "error"

    CLIENT_TYPES = frozenset(
        {HELLO, LIST_TASKS, ADD_TASK, UPDATE_TASK, DELETE_TASK, VOTE}
    )
    SERVER_TYPES = frozenset({WELCOME, TASKS, OK, ERROR})


class ErrorCode:
    BAD_REQUEST = "bad_request"
    UNAUTHORIZED = "unauthorized"
    VALIDATION = "validation_error"
    NOT_FOUND = "not_found"
    CONFLICT = "conflict"
    INTERNAL = "internal_error"


class ProtocolError(Exception):
    """Сообщение не соответствует протоколу."""


def encode(msg_type: str, payload: Optional[Dict[str, Any]] = None,
           request_id: Optional[int] = None,
           max_size: int = MAX_REQUEST_SIZE) -> bytes:
    """Сериализует сообщение в строку JSON Lines."""
    message: Dict[str, Any] = {"type": msg_type, "payload": payload or {}}
    if request_id is not None:
        message["request_id"] = request_id
    data = (json.dumps(message, ensure_ascii=False) + "\n").encode(ENCODING)
    if len(data) > max_size:
        raise ProtocolError("Сообщение превышает максимальный размер")
    return data


def decode(line: bytes, max_size: int = MAX_REQUEST_SIZE) -> Dict[str, Any]:
    """Разбирает и проверяет одно сообщение."""
    if len(line) > max_size:
        raise ProtocolError("Сообщение превышает максимальный размер")
    try:
        message = json.loads(line.decode(ENCODING))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProtocolError(f"Некорректный JSON: {exc}") from exc
    if not isinstance(message, dict):
        raise ProtocolError("Сообщение должно быть JSON-объектом")
    msg_type = message.get("type")
    if not isinstance(msg_type, str) or not msg_type:
        raise ProtocolError("Поле 'type' обязательно")
    payload = message.setdefault("payload", {})
    if not isinstance(payload, dict):
        raise ProtocolError("Поле 'payload' должно быть объектом")
    request_id = message.get("request_id")
    if request_id is not None and not isinstance(request_id, int):
        raise ProtocolError("Поле 'request_id' должно быть целым числом")
    return message
