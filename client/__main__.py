"""Точка входа: python -m client [--host H] [--port P] [--user NAME]"""
import argparse
import logging
import os
import sys

from client import settings
from client.gui import PlannerApp


def main() -> None:
    saved = settings.load()
    parser = argparse.ArgumentParser(description="Клиент планировщика задач")
    parser.add_argument("--host", default=os.environ.get(
        "PLANNER_HOST", saved.get("host", "127.0.0.1")))
    parser.add_argument("--port", type=int, default=int(os.environ.get(
        "PLANNER_PORT", saved.get("port", 8765))))
    parser.add_argument("--user", default=os.environ.get(
        "PLANNER_USER", saved.get("username", "")))
    args = parser.parse_args()
    if sys.stderr is not None:  # в .exe без консоли stderr отсутствует
        logging.basicConfig(level=logging.INFO)
    PlannerApp(args.host, args.port, args.user).run()


if __name__ == "__main__":
    main()
