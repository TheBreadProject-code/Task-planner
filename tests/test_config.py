import os
import unittest
from unittest import mock

from server.config import load_config


class ConfigTest(unittest.TestCase):
    def load(self, argv, env=None):
        with mock.patch.dict(os.environ, env or {}, clear=True):
            return load_config(argv)

    def test_defaults(self):
        cfg = self.load([])
        self.assertEqual((cfg.host, cfg.port, cfg.db_path),
                         ("127.0.0.1", 8765, "tasks.db"))

    def test_env_overrides_defaults(self):
        cfg = self.load([], {"PLANNER_PORT": "9000", "PLANNER_DB": "x.db"})
        self.assertEqual((cfg.port, cfg.db_path), (9000, "x.db"))

    def test_args_override_env(self):
        cfg = self.load(["--port", "7000", "--host", "0.0.0.0"],
                        {"PLANNER_PORT": "9000", "PLANNER_HOST": "10.0.0.1"})
        self.assertEqual((cfg.host, cfg.port), ("0.0.0.0", 7000))

    def test_menu_shown_when_host_not_given(self):
        self.assertTrue(self.load([]).show_menu)

    def test_menu_hidden_when_host_given(self):
        self.assertFalse(self.load(["--host", "0.0.0.0"]).show_menu)
        self.assertFalse(self.load([], {"PLANNER_HOST": "0.0.0.0"}).show_menu)
        self.assertFalse(self.load(["--no-menu"]).show_menu)


if __name__ == "__main__":
    unittest.main()
