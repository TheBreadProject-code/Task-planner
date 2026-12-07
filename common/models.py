"""Модель предметной области, общая для клиента и сервера."""
from dataclasses import asdict, dataclass, field
from datetime import date
from enum import Enum
from typing import Any, Dict, List, Optional


class Status(str, Enum):
    """Статус задачи."""

    TODO = "todo"
    IN_PROGRESS = "in_progress"
    DONE = "done"


class Priority(str, Enum):
    """Приоритет задачи."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"


STATUS_TITLES = {
    Status.TODO.value: "К выполнению",
    Status.IN_PROGRESS.value: "В работе",
    Status.DONE.value: "Готово",
}

PRIORITY_TITLES = {
    Priority.LOW.value: "Низкий",
    Priority.MEDIUM.value: "Средний",
    Priority.HIGH.value: "Высокий",
}


@dataclass
class Task:
    """Задача общего списка.

    Обязательные по ТЗ поля: title, description, status.
    Остальные поля - расширенная функциональность (приоритет, срок,
    ответственный, голоса) и служебные данные (version, даты).
    """

    id: int
    title: str
    description: str = ""
    status: str = Status.TODO.value
    priority: str = Priority.MEDIUM.value
    assignee: str = ""
    due_date: str = ""
    created_by: str = ""
    created_at: str = ""
    updated_at: str = ""
    version: int = 1
    voters: List[str] = field(default_factory=list)

    @property
    def votes(self) -> int:
        return len(self.voters)

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["votes"] = self.votes
        return data

    def is_overdue(self, today: Optional[date] = None) -> bool:
        """Срок прошёл, а задача ещё не выполнена.

        Задача со сроком "сегодня" просроченной не считается.
        """
        if not self.due_date or self.status == Status.DONE.value:
            return False
        try:
            due = date.fromisoformat(self.due_date)
        except ValueError:
            return False
        return due < (today or date.today())

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Task":
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**known)
