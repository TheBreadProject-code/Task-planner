import unittest

from server.menu import ServerMenu
from server.netinfo import Adapter


class FakeNet:
    def __init__(self, adapters):
        self.adapters = adapters

    def list_adapters(self):
        return list(self.adapters)

    def hostname(self):
        return "TEST-PC"


class FakeFirewall:
    def __init__(self, free=True, rule=False, blocking=None):
        self.free, self.rule, self.blocking = free, rule, blocking or []
        self.opened = self.closed = self.unblocked = 0

    def is_port_free(self, port, host="0.0.0.0"):
        return self.free

    def rule_exists(self, port):
        return self.rule

    def rule_name(self, port):
        return f"TaskPlanner-TCP-{port}"

    def is_admin(self):
        return False

    def blocking_rules(self):
        return self.blocking

    def remove_blocking_rules(self):
        self.unblocked += 1
        return True, "Блокирующие правила удалены."

    def open_port(self, port):
        self.opened += 1
        self.rule = True
        return True, f"Порт {port} открыт"

    def close_port(self, port):
        self.closed += 1
        self.rule = False
        return True, f"Порт {port} закрыт"


WIFI = Adapter("Беспроводная сеть", "192.168.1.10", network="HomeNet",
               category="Private", primary=True)
VETH = Adapter("vEthernet (WSL)", "172.20.0.1")

# раскладка пунктов при двух адаптерах:
# 1 local, 2 wifi, 3 veth, 4 all, 5 status, 6 open, 7 close, 8 port, 9 refresh, 0 exit


class MenuTest(unittest.TestCase):
    def make(self, answers, fw=None, adapters=(WIFI, VETH)):
        self.lines = []
        self.answers = list(answers)
        self.fw = fw or FakeFirewall()
        return ServerMenu(8765, "tasks.db", input_fn=self._input,
                          output=lambda *a: self.lines.append(" ".join(map(str, a))),
                          net=FakeNet(adapters), fw=self.fw)

    def _input(self, prompt=""):
        if not self.answers:
            raise EOFError
        return self.answers.pop(0)

    @property
    def text(self):
        return "\n".join(self.lines)

    def test_menu_lists_local_adapters_and_port_actions(self):
        self.assertIsNone(self.make(["0"]).run())
        for expected in ("1. Локальный (Local)", "127.0.0.1",
                         "2. Беспроводная сеть", "192.168.1.10",
                         "сеть «HomeNet», частная, основной", "3. vEthernet (WSL)",
                         "4. Все адаптеры", "0.0.0.0", "5. Статус порта 8765",
                         "6. Открыть порт 8765", "7. Закрыть порт 8765",
                         "Компьютер: TEST-PC", "Порт 8765: свободен; брандмауэр: закрыт"):
            self.assertIn(expected, self.text)

    def test_choose_local_starts_without_firewall_question(self):
        menu = self.make(["1"])
        self.assertEqual(menu.run(), ("127.0.0.1", 8765))
        self.assertEqual(self.fw.opened, 0)

    def test_choose_adapter_offers_to_open_port(self):
        menu = self.make(["2", ""])  # Enter = «да»
        self.assertEqual(menu.run(), ("192.168.1.10", 8765))
        self.assertEqual(self.fw.opened, 1)
        self.assertIn("сервер 192.168.1.10, порт 8765", self.text)

    def test_decline_opening_still_starts(self):
        menu = self.make(["3", "н"])
        self.assertEqual(menu.run(), ("172.20.0.1", 8765))
        self.assertEqual(self.fw.opened, 0)

    def test_all_interfaces_lists_every_address(self):
        menu = self.make(["4"], fw=FakeFirewall(rule=True))
        self.assertEqual(menu.run(), ("0.0.0.0", 8765))
        hints = self.text.split("Клиенты подключаются")[-1]
        self.assertIn("192.168.1.10", hints)
        self.assertIn("172.20.0.1", hints)

    def test_busy_port_blocks_start(self):
        menu = self.make(["1", "0"], fw=FakeFirewall(free=False))
        self.assertIsNone(menu.run())
        self.assertIn("занят", self.text)

    def test_open_and_close_port(self):
        menu = self.make(["6", "", "7", "", "0"])
        self.assertIsNone(menu.run())
        self.assertEqual((self.fw.opened, self.fw.closed), (1, 1))
        self.assertIn("Порт 8765 открыт", self.text)
        self.assertIn("Порт 8765 закрыт", self.text)

    def test_change_port(self):
        menu = self.make(["8", "9000", "", "8", "80", "", "8", "abc", "", "1"])
        self.assertEqual(menu.run(), ("127.0.0.1", 9000))
        self.assertIn("6. Открыть порт 9000", self.text)
        self.assertEqual(self.text.count("Некорректный номер порта"), 2)

    def test_status_offers_to_remove_blocking_rules(self):
        fw = FakeFirewall(rule=True, blocking=["python.exe"])
        menu = self.make(["5", "д", "", "0"], fw=fw)
        menu.run()
        self.assertIn("НАЙДЕНО 1: python.exe", self.text)
        self.assertEqual(fw.unblocked, 1)

    def test_status_not_windows(self):
        menu = self.make(["5", "", "0"], fw=FakeFirewall(rule=None))
        menu.run()
        self.assertIn("не проверяется", self.text)

    def test_no_adapters(self):
        menu = self.make(["0"], adapters=())
        menu.run()
        self.assertIn("не найдены", self.text)
        self.assertIn("2. Все адаптеры", self.text)

    def test_unknown_choice_and_eof(self):
        self.assertIsNone(self.make(["42"]).run())  # далее EOF -> выход
        self.assertIn("Нет такого пункта", self.text)


if __name__ == "__main__":
    unittest.main()
