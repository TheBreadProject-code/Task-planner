"""Запоминание последних параметров подключения клиента."""
import json
from pathlib import Path

SETTINGS_FILE = Path.home() / ".task_planner.json"


def load() -> dict:
    try:
        return json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save(host: str, port: int, username: str) -> None:
    data = {"host": host, "port": port, "username": username}
    try:
        SETTINGS_FILE.write_text(json.dumps(data, ensure_ascii=False),
                                 encoding="utf-8")
    except OSError:
        pass  # не удалось сохранить: не критично
