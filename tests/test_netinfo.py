import subprocess
import unittest
from unittest import mock

from server import netinfo
from server.netinfo import Adapter

PS_OUTPUT = (
    '[{"name":"\\u0411\\u0435\\u0441\\u043f\\u0440\\u043e'
    '\\u0432\\u043e\\u0434\\u043d\\u0430\\u044f '
    '\\u0441\\u0435\\u0442\\u044c","ip":"192.168.1.10","prefix":24,'
    '"network":"HomeNet","category":"Private"},'
    '{"name":"Loopback Pseudo-Interface 1","ip":"127.0.0.1","prefix":8,'
    '"network":"","category":""},'
    '{"name":"Ethernet","ip":"169.254.3.4","prefix":16,"network":"","category":""}]'
)

IP_ADDR_OUTPUT = """\
1: lo    inet 127.0.0.1/8 scope host lo\\       valid_lft forever preferred_lft forever
2: eth0    inet 192.168.0.5/24 brd 192.168.0.255 scope global eth0\\       valid_lft forever
3: wlan0    inet 10.1.2.3/16 brd 10.1.255.255 scope global dynamic wlan0
"""


class ParseTest(unittest.TestCase):
    def test_parse_powershell(self):
        adapters = netinfo.parse_powershell("\ufeff" + PS_OUTPUT)
        self.assertEqual(len(adapters), 3)
        wifi = adapters[0]
        self.assertEqual((wifi.name, wifi.ip, wifi.network, wifi.category_title),
                         ("Беспроводная сеть", "192.168.1.10", "HomeNet", "частная"))

    def test_parse_powershell_single_object_and_garbage(self):
        one = netinfo.parse_powershell('{"name":"Ethernet","ip":"10.0.0.2"}')
        self.assertEqual([a.ip for a in one], ["10.0.0.2"])
        for bad in ("", "   ", "not json", "[1, 2]", '[{"name": "x"}]'):
            with self.subTest(text=bad):
                self.assertEqual(netinfo.parse_powershell(bad), [])

    def test_parse_ip_addr(self):
        adapters = netinfo.parse_ip_addr(IP_ADDR_OUTPUT)
        self.assertEqual([(a.name, a.ip, a.prefix) for a in adapters],
                         [("lo", "127.0.0.1", 8), ("eth0", "192.168.0.5", 24),
                          ("wlan0", "10.1.2.3", 16)])

    def test_is_usable(self):
        self.assertTrue(netinfo.is_usable("192.168.1.10"))
        for ip in ("", "127.0.0.1", "127.1.2.3", "169.254.1.1", "0.0.0.0"):
            self.assertFalse(netinfo.is_usable(ip))

    def test_describe(self):
        a = Adapter("Wi-Fi", "192.168.1.10", network="HomeNet",
                    category="Public", primary=True)
        self.assertEqual(a.describe(), "сеть «HomeNet», общедоступная, основной")
        self.assertEqual(Adapter("eth0", "10.0.0.1").describe(), "")


class ListAdaptersTest(unittest.TestCase):
    def run_list(self, system, primary):
        with mock.patch.object(netinfo, "_system_adapters", return_value=system), \
                mock.patch.object(netinfo, "primary_ip", return_value=primary):
            return netinfo.list_adapters()

    def test_filters_sorts_and_marks_primary(self):
        system = [Adapter("vEthernet", "172.20.0.1"), Adapter("lo", "127.0.0.1"),
                  Adapter("Wi-Fi", "192.168.1.10"), Adapter("dup", "192.168.1.10"),
                  Adapter("apipa", "169.254.1.1")]
        result = self.run_list(system, "192.168.1.10")
        self.assertEqual([(a.name, a.primary) for a in result],
                         [("Wi-Fi", True), ("vEthernet", False)])

    def test_primary_added_if_missing(self):
        result = self.run_list([Adapter("eth0", "10.0.0.5")], "10.8.0.2")
        self.assertEqual([a.ip for a in result], ["10.8.0.2", "10.0.0.5"])

    def test_fallback_when_system_query_fails(self):
        with mock.patch.object(netinfo, "_fallback_adapters",
                               return_value=[Adapter("x", "192.168.5.5")]):
            result = self.run_list([], None)
        self.assertEqual([a.ip for a in result], ["192.168.5.5"])

    def test_system_adapters_linux(self):
        done = subprocess.CompletedProcess([], 0, IP_ADDR_OUTPUT.encode(), b"")
        with mock.patch.object(netinfo.shell, "IS_WINDOWS", False), \
                mock.patch.object(netinfo.shell, "run_command", return_value=done):
            self.assertEqual(len(netinfo._system_adapters()), 3)

    def test_system_adapters_windows(self):
        done = subprocess.CompletedProcess([], 0, PS_OUTPUT.encode(), b"")
        with mock.patch.object(netinfo.shell, "IS_WINDOWS", True), \
                mock.patch.object(netinfo.shell, "powershell", return_value=done) as ps:
            self.assertEqual(len(netinfo._system_adapters()), 3)
        self.assertIn("Get-NetIPAddress", ps.call_args[0][0])

    def test_system_adapters_command_missing(self):
        with mock.patch.object(netinfo.shell, "IS_WINDOWS", False), \
                mock.patch.object(netinfo.shell, "run_command", return_value=None):
            self.assertEqual(netinfo._system_adapters(), [])

    def test_real_system_does_not_crash(self):
        for adapter in netinfo.list_adapters():
            self.assertTrue(netinfo.is_usable(adapter.ip))


if __name__ == "__main__":
    unittest.main()
