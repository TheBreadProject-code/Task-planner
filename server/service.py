"""Бизнес-логика: валидация и правила работы с задачами."""
from datetime import date
from typing import Any, Dict, List, Optional

from common.models import Priority, Status, Task
from server.storage import UPDATABLE_FIELDS, TaskRepository

MAX_TITLE = 200
MAX_DESCRIPTION = 2000
MAX_NAME = 50
# Верхняя граница числа задач. Даже если все задачи заполнены по максимуму,
# сообщение tasks остаётся меньше protocol.MAX_RESPONSE_SIZE (16 МиБ).
MAX_TASKS = 1000


class ServiceError(Exception):
    code = "internal_error"


class ValidationError(ServiceError):
    code = "validation_error"


class NotFoundError(ServiceError):
    code = "not_found"


class ConflictError(ServiceError):
    code = "conflict"


def _validate_str(name: str, value: Any, max_len: int,
                  required: bool = False) -> str:
    if not isinstance(value, str):
        raise ValidationError(f"Поле '{name}' должно быть строкой")
    value = value.strip()
    if required and not value:
        raise ValidationError(f"Поле '{name}' не может быть пустым")
    if len(value) > max_len:
        raise ValidationError(
            f"Поле '{name}' длиннее {max_len} символов")
    return value


def _validate_enum(name: str, value: Any, enum_cls) -> str:
    allowed = [item.value for item in enum_cls]
    if value not in allowed:
        raise ValidationError(
            f"Поле '{name}' должно быть одним из: {', '.join(allowed)}")
    return value


def _validate_date(value: Any) -> str:
    value = _validate_str("due_date", value, 10)
    if value:
        try:
            date.fromisoformat(value)
        except ValueError as exc:
            raise ValidationError(
                "Поле 'due_date' должно иметь формат ГГГГ-ММ-ДД") from exc
    return value


VALIDATORS = {
    "title": lambda v: _validate_str("title", v, MAX_TITLE, required=True),
    "description": lambda v: _validate_str("description", v, MAX_DESCRIPTION),
    "status": lambda v: _validate_enum("status", v, Status),
    "priority": lambda v: _validate_enum("priority", v, Priority),
    "assignee": lambda v: _validate_str("assignee", v, MAX_NAME),
    "due_date": _validate_date,
}


def validate_username(value: Any) -> str:
    return _validate_str("username", value, MAX_NAME, required=True)


def _validate_id(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValidationError("Поле 'id' должно быть положительным числом")
    return value


class TaskService:
    """Фасад бизнес-логики над репозиторием.

    Счётчик revision увеличивается при каждом изменении списка и
    передаётся клиентам вместе со снимком списка задач.
    """

    def __init__(self, repository: TaskRepository) -> None:
        self._repo = repository
        self.revision = 0

    def list_tasks(self) -> List[Task]:
        return self._repo.list_all()

    def add_task(self, data: Dict[str, Any], author: str) -> Task:
        if "title" not in data:
            raise ValidationError("Поле 'title' обязательно")
        fields = self._clean_fields(data)
        if self._repo.count() >= MAX_TASKS:
            raise ValidationError(
                f"Достигнуто максимальное число задач ({MAX_TASKS}). "
                f"Удалите выполненные задачи")
        task = self._repo.add(created_by=author, **fields)
        self.revision += 1
        return task

    def update_task(self, data: Dict[str, Any]) -> Task:
        task_id = _validate_id(data.get("id"))
        expected: Optional[int] = data.get("expected_version")
        if expected is not None and (isinstance(expected, bool)
                                     or not isinstance(expected, int)):
            raise ValidationError("Поле 'expected_version' должно быть числом")
        fields = self._clean_fields(
            {k: v for k, v in data.items() if k in UPDATABLE_FIELDS})
        if not fields:
            raise ValidationError("Не указано ни одного поля для изменения")
        current = self._repo.get(task_id)
        if current is None:
            raise NotFoundError(f"Задача #{task_id} не найдена")
        if expected is not None and expected != current.version:
            raise ConflictError(
                f"Задача #{task_id} уже изменена другим участником "
                f"(версия {current.version}, ожидалась {expected})")
        task = self._repo.update(task_id, fields)
        self.revision += 1
        return task  # type: ignore[return-value]

    def delete_task(self, data: Dict[str, Any]) -> int:
        task_id = _validate_id(data.get("id"))
        if not self._repo.delete(task_id):
            raise NotFoundError(f"Задача #{task_id} не найдена")
        self.revision += 1
        return task_id

    def vote(self, data: Dict[str, Any], username: str) -> bool:
        task_id = _validate_id(data.get("id"))
        result = self._repo.toggle_vote(task_id, username)
        if result is None:
            raise NotFoundError(f"Задача #{task_id} не найдена")
        self.revision += 1
        return result

    @staticmethod
    def _clean_fields(data: Dict[str, Any]) -> Dict[str, Any]:
        return {name: VALIDATORS[name](value)
                for name, value in data.items() if name in VALIDATORS}
