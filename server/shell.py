"""Запуск внешних команд (netsh, PowerShell, ip) без открытия окон консоли."""
import base64
import platform
import subprocess
from typing import List, Optional

IS_WINDOWS = platform.system() == "Windows"
# флаг CREATE_NO_WINDOW: дочерний процесс не открывает окно консоли (важно для .exe)
NO_WINDOW = 0x08000000 if IS_WINDOWS else 0
ERROR_CANCELLED = 1223  # код Windows: пользователь отказался в окне UAC


def run_command(args: List[str],
                timeout: float = 30.0) -> Optional[subprocess.CompletedProcess]:
    """Запускает команду; возвращает результат или None, если запустить не удалось."""
    try:
        return subprocess.run(args, capture_output=True, timeout=timeout,
                              creationflags=NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None


def decode(data: Optional[bytes]) -> str:
    """Декодирует вывод консольной программы (UTF-8 или OEM-кодировка Windows)."""
    if not data:
        return ""
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    if IS_WINDOWS:
        try:
            return data.decode("oem", errors="replace")
        except LookupError:
            pass
    return data.decode("latin-1")


def encode_powershell(script: str) -> str:
    """Кодирует скрипт для -EncodedCommand: не нужно экранировать кавычки."""
    return base64.b64encode(script.encode("utf-16-le")).decode("ascii")


def powershell(script: str,
               timeout: float = 30.0) -> Optional[subprocess.CompletedProcess]:
    return run_command(["powershell", "-NoProfile", "-NonInteractive",
                        "-ExecutionPolicy", "Bypass",
                        "-EncodedCommand", encode_powershell(script)], timeout)


def run_elevated_powershell(script: str, timeout: float = 120.0) -> int:
    """Выполняет скрипт PowerShell с правами администратора (через запрос UAC).

    Возвращает код завершения скрипта; ERROR_CANCELLED - пользователь отказался.
    """
    encoded = encode_powershell(script)
    outer = (
        "try { $p = Start-Process -FilePath powershell -Verb RunAs "
        "-WindowStyle Hidden -Wait -PassThru -ErrorAction Stop "
        "-ArgumentList '-NoProfile -NonInteractive -ExecutionPolicy Bypass "
        f"-EncodedCommand {encoded}'; exit [int]$p.ExitCode }} "
        f"catch {{ exit {ERROR_CANCELLED} }}"
    )
    result = powershell(outer, timeout)
    return -1 if result is None else result.returncode


def ps_ascii_json(expression: str) -> str:
    """Фрагмент PowerShell: выводит массив expression как JSON только из ASCII.

    Не-ASCII символы (кириллица в именах адаптеров) заменяются на \\uXXXX,
    поэтому результат не зависит от кодировки консоли Windows.
    """
    return (
        f"$json = ConvertTo-Json -InputObject @({expression}) -Compress\n"
        "[regex]::Replace($json, '[^\\x00-\\x7F]', "
        "{ param($m) '\\u{0:x4}' -f [int]$m.Value[0] })\n"
    )
