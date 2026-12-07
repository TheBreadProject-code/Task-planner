import os
import unittest
from unittest import mock

from server.config import load_config


class ConfigTest(unittest.TestCase):
    def test_defaults(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            cfg = load_config([])
        self.assertEqual((cfg.host, cfg.port, cfg.db_path), ("127.0.0.1", 8765, "tasks.db"))

    def test_env_overrides_defaults(self):
        env = {"PLANNER_PORT": "9000", "PLANNER_DB": "x.db"}
        with mock.patch.dict(os.environ, env, clear=True):
            cfg = load_config([])
        self.assertEqual((cfg.port, cfg.db_path), (9000, "x.db"))

    def test_args_override_env(self):
        with mock.patch.dict(os.environ, {"PLANNER_PORT": "9000"}, clear=True):
            cfg = load_config(["--port", "7000", "--host", "0.0.0.0"])
        self.assertEqual((cfg.host, cfg.port), ("0.0.0.0", 7000))


if __name__ == "__main__":
    unittest.main()
