"""Конфигурация сервера.

Приоритет: аргументы командной строки > переменные окружения > умолчания.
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


def load_config(argv: Optional[Sequence[str]] = None) -> ServerConfig:
    env = os.environ
    defaults = ServerConfig(
        host=env.get("PLANNER_HOST", ServerConfig.host),
        port=int(env.get("PLANNER_PORT", ServerConfig.port)),
        db_path=env.get("PLANNER_DB", ServerConfig.db_path),
        log_level=env.get("PLANNER_LOG_LEVEL", ServerConfig.log_level),
    )
    parser = argparse.ArgumentParser(description="Сервер планировщика задач")
    parser.add_argument("--host", default=defaults.host)
    parser.add_argument("--port", type=int, default=defaults.port)
    parser.add_argument("--db", dest="db_path", default=defaults.db_path,
                        help="путь к файлу SQLite (':memory:' - без сохранения)")
    parser.add_argument("--log-level", default=defaults.log_level,
                        choices=["DEBUG", "INFO", "WARNING", "ERROR"])
    args = parser.parse_args(argv)
    return ServerConfig(**vars(args))
