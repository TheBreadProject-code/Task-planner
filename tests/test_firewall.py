import socket
import subprocess
import unittest
from unittest import mock

from server import firewall, shell


def done(code, out=b""):
    return subprocess.CompletedProcess([], code, out, b"")


class NetshArgsTest(unittest.TestCase):
    def test_rule_name_contains_port(self):
        self.assertEqual(firewall.rule_name(8765), "TaskPlanner-TCP-8765")

    def test_add_rule_only_local_subnet(self):
        args = firewall.netsh_add_args(9000)
        for part in ("add", "name=TaskPlanner-TCP-9000", "dir=in", "action=allow",
                     "protocol=TCP", "localport=9000", "remoteip=localsubnet"):
            self.assertIn(part, args)
        # аргументы без пробелов и кавычек - их можно безопасно склеить в строку
        self.assertFalse(any(c in a for a in args for c in " '\""))

    def test_delete_and_show(self):
        self.assertIn("delete", firewall.netsh_delete_args(1))
        self.assertIn("show", firewall.netsh_show_args(1))


class PortFreeTest(unittest.TestCase):
    def test_free_and_busy(self):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen()
            port = listener.getsockname()[1]
            self.assertFalse(firewall.is_port_free(port, "127.0.0.1"))
        self.assertTrue(firewall.is_port_free(port, "127.0.0.1"))


class NotWindowsTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(shell, "IS_WINDOWS", False)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_rule_status_unknown(self):
        self.assertIsNone(firewall.rule_exists(8765))
        self.assertIsNone(firewall.blocking_rules())

    def test_open_close_explain_linux(self):
        for func in (firewall.open_port, firewall.close_port):
            ok, message = func(8765)
            self.assertFalse(ok)
            self.assertIn("ufw", message)


class WindowsTest(unittest.TestCase):
    """Логика для Windows с подставными netsh/PowerShell (работает на любой ОС)."""

    def setUp(self):
        patches = [mock.patch.object(shell, "IS_WINDOWS", True)]
        self.rule = False
        self.netsh_calls = []

        def fake_run(args, timeout=30.0):
            self.assertEqual(args[0], "netsh")
            return done(0 if self.rule else 1)

        def fake_admin_ps(script):
            self.netsh_calls.append(script)
            if " add " in script:
                self.rule = True
            elif " delete " in script:
                self.rule = False
            return 0

        patches += [mock.patch.object(shell, "run_command", side_effect=fake_run),
                    mock.patch.object(firewall, "_admin_powershell",
                                      side_effect=fake_admin_ps)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def test_open_creates_rule_once(self):
        ok, message = firewall.open_port(8765)
        self.assertTrue(ok)
        self.assertIn("открыт", message)
        self.assertTrue(self.netsh_calls[0].startswith("netsh advfirewall firewall add rule"))
        ok, message = firewall.open_port(8765)  # повторно - без дубликата правила
        self.assertTrue(ok)
        self.assertIn("уже открыт", message)
        self.assertEqual(len(self.netsh_calls), 1)

    def test_close_removes_rule(self):
        firewall.open_port(8765)
        ok, message = firewall.close_port(8765)
        self.assertTrue(ok)
        self.assertFalse(firewall.rule_exists(8765))
        ok, message = firewall.close_port(8765)
        self.assertIn("уже закрыт", message)

    def test_uac_cancelled(self):
        with mock.patch.object(firewall, "_admin_powershell",
                               return_value=shell.ERROR_CANCELLED):
            ok, message = firewall.open_port(8765)
        self.assertFalse(ok)
        self.assertIn("UAC", message)

    def test_blocking_rules_parsed(self):
        out = b'["python.exe","\\u041f\\u0438\\u0442\\u043e\\u043d"]'
        with mock.patch.object(shell, "powershell", return_value=done(0, out)) as ps:
            self.assertEqual(firewall.blocking_rules(["C:\\it's\\python.exe"]),
                             ["python.exe", "Питон"])
        self.assertIn("'C:\\it''s\\python.exe'", ps.call_args[0][0])  # экранирование
        with mock.patch.object(shell, "powershell", return_value=done(0, b"[]")):
            self.assertEqual(firewall.blocking_rules(), [])
        with mock.patch.object(shell, "powershell", return_value=None):
            self.assertIsNone(firewall.blocking_rules())


class ShellTest(unittest.TestCase):
    def test_encode_powershell_is_utf16_base64(self):
        import base64
        encoded = shell.encode_powershell("Write-Output 'привет'")
        self.assertEqual(base64.b64decode(encoded).decode("utf-16-le"),
                         "Write-Output 'привет'")

    def test_elevated_reports_cancel(self):
        with mock.patch.object(shell, "powershell", return_value=done(1223)) as ps:
            self.assertEqual(shell.run_elevated_powershell("netsh"), shell.ERROR_CANCELLED)
        self.assertIn("-Verb RunAs", ps.call_args[0][0])

    def test_run_command_missing_program(self):
        self.assertIsNone(shell.run_command(["no-such-program-xyz"]))

    def test_decode(self):
        self.assertEqual(shell.decode("текст".encode()), "текст")
        self.assertEqual(shell.decode(None), "")
        self.assertIsInstance(shell.decode(b"\xff\xfe"), str)


if __name__ == "__main__":
    unittest.main()
