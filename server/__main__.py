"""Точка входа: python -m server [--host H] [--port P] [--db FILE]"""
import asyncio
import logging

from server.config import load_config
from server.server import TaskServer
from server.service import TaskService
from server.storage import TaskRepository


def main() -> None:
    config = load_config()
    logging.basicConfig(
        level=config.log_level,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    repo = TaskRepository(config.db_path)
    server = TaskServer(TaskService(repo), config.host, config.port)
    try:
        asyncio.run(server.serve_forever())
    except KeyboardInterrupt:
        logging.getLogger("server").info("Остановка по Ctrl+C")
    finally:
        repo.close()


if __name__ == "__main__":
    main()
