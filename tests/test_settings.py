"""Тесты сохранения параметров подключения клиента."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from client import settings


class SettingsTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.path = Path(self._tmp.name) / "settings.json"
        patcher = mock.patch.object(settings, "SETTINGS_FILE", self.path)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self._tmp.cleanup)

    def test_load_without_file_returns_empty(self):
        self.assertEqual(settings.load(), {})

    def test_save_and_load_roundtrip(self):
        settings.save("192.168.42.134", 8765, "Виктор")
        self.assertEqual(settings.load(), {"host": "192.168.42.134",
                                           "port": 8765, "username": "Виктор"})

    def test_corrupted_file_returns_empty(self):
        self.path.write_text("{не json", encoding="utf-8")
        self.assertEqual(settings.load(), {})

    def test_save_error_is_ignored(self):
        self.path.mkdir()  # путь занят каталогом - запись невозможна
        settings.save("h", 1, "u")  # не должно быть исключения
        self.assertEqual(settings.load(), {})


if __name__ == "__main__":
    unittest.main()
