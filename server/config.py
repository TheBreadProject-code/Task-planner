"""Конфигурация сервера.

Приоритет: аргументы командной строки > переменные окружения > умолчания.
Если адрес не задан ни аргументом --host, ни переменной PLANNER_HOST,
при запуске показывается интерактивное меню выбора адреса (отключается --no-menu).
"""
import argparse
import os
from dataclasses import dataclass
from typing import Optional, Sequence


@dataclass
class ServerConfig:
    host: str = "127.0.0.1"
    port: int = 8765
    db_path: str = "tasks.db"
    log_level: str = "INFO"
    show_menu: bool = False


def load_config(argv: Optional[Sequence[str]] = None) -> ServerConfig:
    env = os.environ
    parser = argparse.ArgumentParser(description="Сервер планировщика задач")
    parser.add_argument("--host", default=None,
                        help="адрес (0.0.0.0 - все адаптеры); если не задан - меню")
    parser.add_argument("--port", type=int,
                        default=int(env.get("PLANNER_PORT", ServerConfig.port)))
    parser.add_argument("--db", dest="db_path",
                        default=env.get("PLANNER_DB", ServerConfig.db_path),
                        help="путь к файлу SQLite (':memory:' - без сохранения)")
    parser.add_argument("--log-level",
                        default=env.get("PLANNER_LOG_LEVEL", ServerConfig.log_level),
                        choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    parser.add_argument("--no-menu", action="store_true",
                        help="не показывать меню выбора адреса")
    args = parser.parse_args(argv)
    host_given = args.host is not None or "PLANNER_HOST" in env
    return ServerConfig(
        host=args.host or env.get("PLANNER_HOST", ServerConfig.host),
        port=args.port,
        db_path=args.db_path,
        log_level=args.log_level,
        show_menu=not host_given and not args.no_menu,
    )
