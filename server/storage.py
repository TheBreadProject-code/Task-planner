"""Слой хранения данных (SQLite)."""
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from common.models import Task

SCHEMA = """
CREATE TABLE IF NOT EXISTS tasks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT    NOT NULL,
    description TEXT    NOT NULL DEFAULT '',
    status      TEXT    NOT NULL DEFAULT 'todo',
    priority    TEXT    NOT NULL DEFAULT 'medium',
    assignee    TEXT    NOT NULL DEFAULT '',
    due_date    TEXT    NOT NULL DEFAULT '',
    created_by  TEXT    NOT NULL DEFAULT '',
    created_at  TEXT    NOT NULL,
    updated_at  TEXT    NOT NULL,
    version     INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS votes (
    task_id  INTEGER NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
    username TEXT    NOT NULL,
    PRIMARY KEY (task_id, username)
);
"""

UPDATABLE_FIELDS = ("title", "description", "status", "priority",
                    "assignee", "due_date")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class TaskRepository:
    """Репозиторий задач. Инкапсулирует всю работу с SQL."""

    def __init__(self, db_path: str = ":memory:") -> None:
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.executescript(SCHEMA)
        self._conn.commit()

    def close(self) -> None:
        self._conn.close()

    # ---- чтение ---------------------------------------------------------
    def _voters(self, task_id: int) -> List[str]:
        rows = self._conn.execute(
            "SELECT username FROM votes WHERE task_id = ? ORDER BY username",
            (task_id,),
        ).fetchall()
        return [r["username"] for r in rows]

    def _row_to_task(self, row: sqlite3.Row) -> Task:
        data = dict(row)
        data["voters"] = self._voters(row["id"])
        return Task.from_dict(data)

    def get(self, task_id: int) -> Optional[Task]:
        row = self._conn.execute(
            "SELECT * FROM tasks WHERE id = ?", (task_id,)
        ).fetchone()
        return self._row_to_task(row) if row else None

    def list_all(self) -> List[Task]:
        rows = self._conn.execute("SELECT * FROM tasks ORDER BY id").fetchall()
        return [self._row_to_task(r) for r in rows]

    def count(self) -> int:
        return self._conn.execute("SELECT COUNT(*) FROM tasks").fetchone()[0]

    # ---- запись ---------------------------------------------------------
    def add(self, title: str, description: str = "", status: str = "todo",
            priority: str = "medium", assignee: str = "", due_date: str = "",
            created_by: str = "") -> Task:
        now = _now()
        with self._conn:
            cur = self._conn.execute(
                "INSERT INTO tasks (title, description, status, priority, "
                "assignee, due_date, created_by, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (title, description, status, priority, assignee, due_date,
                 created_by, now, now),
            )
        return self.get(cur.lastrowid)  # type: ignore[return-value]

    def update(self, task_id: int, fields: Dict[str, Any]) -> Optional[Task]:
        """Обновляет поля задачи и увеличивает version."""
        unknown = set(fields) - set(UPDATABLE_FIELDS)
        if unknown:
            raise ValueError(f"Нельзя изменить поля: {sorted(unknown)}")
        if not fields:
            return self.get(task_id)
        columns = ", ".join(f"{name} = ?" for name in fields)
        params = list(fields.values()) + [_now(), task_id]
        with self._conn:
            cur = self._conn.execute(
                f"UPDATE tasks SET {columns}, updated_at = ?, "
                f"version = version + 1 WHERE id = ?",
                params,
            )
        return self.get(task_id) if cur.rowcount else None

    def delete(self, task_id: int) -> bool:
        with self._conn:
            cur = self._conn.execute("DELETE FROM tasks WHERE id = ?",
                                     (task_id,))
        return cur.rowcount > 0

    def toggle_vote(self, task_id: int, username: str) -> Optional[bool]:
        """Голос за приоритет задачи. Повторный вызов отменяет голос.

        Возвращает True - голос добавлен, False - снят,
        None - задача не найдена.
        """
        if self.get(task_id) is None:
            return None
        with self._conn:
            cur = self._conn.execute(
                "DELETE FROM votes WHERE task_id = ? AND username = ?",
                (task_id, username),
            )
            if cur.rowcount:
                return False
            self._conn.execute(
                "INSERT INTO votes (task_id, username) VALUES (?, ?)",
                (task_id, username),
            )
        return True
