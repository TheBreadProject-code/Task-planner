"""Точка входа сервера.

    python -m server                      # меню выбора адреса и настройки порта
    python -m server --host 0.0.0.0       # сразу запуск, без меню
    python -m server --no-menu            # запуск на 127.0.0.1 без меню
"""
import asyncio
import logging
import sys
from typing import Optional, Sequence

from server.config import load_config
from server.menu import ServerMenu
from server.server import TaskServer
from server.service import TaskService
from server.storage import TaskRepository

log = logging.getLogger("server")


def _is_interactive() -> bool:
    """Есть ли консоль для меню (в CI, при перенаправлении ввода - нет)."""
    return sys.stdin is not None and sys.stdin.isatty()


def _pause() -> None:
    """Не дать окну .exe закрыться сразу — чтобы было видно ошибку."""
    try:
        input("Нажмите Enter, чтобы закрыть окно...")
    except (EOFError, KeyboardInterrupt):
        pass


def main(argv: Optional[Sequence[str]] = None) -> int:
    config = load_config(argv)
    interactive = config.show_menu and _is_interactive()
    if interactive:
        choice = ServerMenu(config.port, config.db_path).run()
        if choice is None:
            return 0
        config.host, config.port = choice

    logging.basicConfig(
        level=config.log_level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    repo = TaskRepository(config.db_path)
    server = TaskServer(TaskService(repo), config.host, config.port)
    code = 0
    try:
        asyncio.run(server.serve_forever())
    except KeyboardInterrupt:
        log.info("Остановка по Ctrl+C")
    except OSError as exc:  # порт занят, адрес недоступен и т.п.
        log.error("Не удалось запустить сервер на %s:%s: %s",
                  config.host, config.port, exc)
        code = 1
        if interactive:
            _pause()
    finally:
        repo.close()
    return code


if __name__ == "__main__":
    sys.exit(main())
