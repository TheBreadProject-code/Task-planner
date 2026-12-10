"""Порт сервера: проверка занятости и правило брандмауэра Windows.

Правило создаётся через netsh и разрешает входящие TCP-подключения
на порт сервера для любого типа сети, но только из локальной подсети
(remoteip=localsubnet) - из Интернета порт остаётся закрытым.
Изменение правил требует прав администратора: при их отсутствии Windows
покажет запрос UAC.
"""
import json
import os
import socket
import sys
from typing import List, Optional, Tuple

from server import shell

RULE_PREFIX = "TaskPlanner-TCP-"


def rule_name(port: int) -> str:
    return f"{RULE_PREFIX}{port}"


def netsh_show_args(port: int) -> List[str]:
    return ["advfirewall", "firewall", "show", "rule", f"name={rule_name(port)}"]


def netsh_add_args(port: int) -> List[str]:
    return ["advfirewall", "firewall", "add", "rule", f"name={rule_name(port)}",
            "dir=in", "action=allow", "protocol=TCP", f"localport={port}",
            "profile=any", "remoteip=localsubnet"]


def netsh_delete_args(port: int) -> List[str]:
    return ["advfirewall", "firewall", "delete", "rule", f"name={rule_name(port)}"]


# ---- проверки --------------------------------------------------------------
def is_port_free(port: int, host: str = "0.0.0.0") -> bool:
    """Можно ли занять порт (не слушает ли его другая программа)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        if not shell.IS_WINDOWS:
            # как asyncio: не считать порт занятым из-за состояния TIME_WAIT
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
            return True
        except OSError:
            return False


def is_admin() -> bool:
    try:
        if shell.IS_WINDOWS:
            import ctypes
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        return os.geteuid() == 0
    except (AttributeError, OSError):
        return False


def rule_exists(port: int) -> Optional[bool]:
    """True/False - есть ли наше правило; None - проверить нельзя (не Windows)."""
    if not shell.IS_WINDOWS:
        return None
    result = shell.run_command(["netsh", *netsh_show_args(port)])
    if result is None:
        return None
    return result.returncode == 0


def program_paths() -> List[str]:
    """Пути к исполняемому файлу сервера (python.exe или собранный .exe)."""
    paths = {sys.executable, getattr(sys, "_base_executable", sys.executable)}
    return sorted(p for p in paths if p)


def _ps_blocking_rules(paths: List[str]) -> str:
    quoted = ", ".join("'" + p.replace("'", "''") + "'" for p in paths)
    return (
        f"$progs = @({quoted})\n"
        "$rules = @(Get-NetFirewallApplicationFilter -ErrorAction SilentlyContinue |\n"
        "  Where-Object { $progs -contains $_.Program } |\n"
        "  Get-NetFirewallRule -ErrorAction SilentlyContinue |\n"
        "  Where-Object { $_.Enabled -eq 'True' -and $_.Direction -eq 'Inbound' "
        "-and $_.Action -eq 'Block' })\n"
    )


def blocking_rules(paths: Optional[List[str]] = None) -> Optional[List[str]]:
    """Имена включённых правил, ЗАПРЕЩАЮЩИХ входящие подключения нашей программе.

    Такие правила Windows создаёт, если в окне брандмауэра нажать «Отмена».
    Запрет важнее разрешения, поэтому открытый порт при них не поможет.
    None - проверить не удалось.
    """
    if not shell.IS_WINDOWS:
        return None
    script = _ps_blocking_rules(paths or program_paths()) + shell.ps_ascii_json(
        "$rules | ForEach-Object { [string]$_.DisplayName }")
    result = shell.powershell(script, timeout=60)
    if result is None or result.returncode != 0:
        return None
    try:
        names = json.loads(shell.decode(result.stdout).strip() or "[]")
    except ValueError:
        return None
    return [str(n) for n in names] if isinstance(names, list) else [str(names)]


# ---- изменение правил (нужны права администратора) ------------------------
def _admin_powershell(script: str) -> int:
    if is_admin():
        result = shell.powershell(script)
        return -1 if result is None else result.returncode
    return shell.run_elevated_powershell(script)


def _netsh_as_admin(args: List[str]) -> int:
    return _admin_powershell("netsh " + " ".join(args) + "\nexit $LASTEXITCODE")


def _failure(code: int) -> str:
    if code == shell.ERROR_CANCELLED:
        return "Запрос прав администратора (UAC) отклонён."
    return f"Команда завершилась с ошибкой (код {code})."


NOT_WINDOWS = ("Автоматическая настройка брандмауэра работает только в Windows. "
               "В Linux: sudo ufw allow {port}/tcp (открыть), "
               "sudo ufw delete allow {port}/tcp (закрыть).")


def open_port(port: int) -> Tuple[bool, str]:
    if not shell.IS_WINDOWS:
        return False, NOT_WINDOWS.format(port=port)
    if rule_exists(port):
        return True, f"Порт {port} уже открыт (правило «{rule_name(port)}»)."
    code = _netsh_as_admin(netsh_add_args(port))
    if rule_exists(port):
        return True, (f"Порт {port} открыт: создано правило «{rule_name(port)}» "
                      "(подключения только из локальной сети).")
    return False, f"Не удалось открыть порт {port}. {_failure(code)}"


def close_port(port: int) -> Tuple[bool, str]:
    if not shell.IS_WINDOWS:
        return False, NOT_WINDOWS.format(port=port)
    if rule_exists(port) is False:
        return True, f"Правила «{rule_name(port)}» нет - порт {port} уже закрыт."
    code = _netsh_as_admin(netsh_delete_args(port))
    if rule_exists(port) is False:
        return True, f"Порт {port} закрыт: правило «{rule_name(port)}» удалено."
    return False, f"Не удалось закрыть порт {port}. {_failure(code)}"


def remove_blocking_rules(paths: Optional[List[str]] = None) -> Tuple[bool, str]:
    if not shell.IS_WINDOWS:
        return False, "Доступно только в Windows."
    code = _admin_powershell(_ps_blocking_rules(paths or program_paths())
                             + "$rules | Remove-NetFirewallRule\nexit 0")
    if code == 0:
        return True, "Блокирующие правила удалены."
    return False, f"Не удалось удалить правила. {_failure(code)}"
