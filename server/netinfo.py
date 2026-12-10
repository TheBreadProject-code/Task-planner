"""Определение IPv4-адресов сетевых адаптеров компьютера.

* Windows - PowerShell (Get-NetIPAddress + Get-NetConnectionProfile): имя адаптера,
  имя сети и её тип (частная / общедоступная).
* Linux - команда `ip -o -4 addr show`.
* Запасной вариант - адреса имени компьютера.
Сторонние библиотеки не используются.
"""
import json
import socket
from dataclasses import dataclass
from typing import List, Optional

from server import shell

LOOPBACK = "127.0.0.1"
ALL_INTERFACES = "0.0.0.0"

CATEGORY_TITLES = {
    "Public": "общедоступная",
    "Private": "частная",
    "DomainAuthenticated": "доменная",
}

PS_ADAPTERS = r"""
$profiles = @{}
Get-NetConnectionProfile -ErrorAction SilentlyContinue |
    ForEach-Object { $profiles[[int]$_.InterfaceIndex] = $_ }
$list = @(Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    ForEach-Object {
        $p = $profiles[[int]$_.InterfaceIndex]
        $net = ''; $cat = ''
        if ($p) { $net = [string]$p.Name; $cat = [string]$p.NetworkCategory }
        [pscustomobject]@{
            name = [string]$_.InterfaceAlias; ip = [string]$_.IPAddress;
            prefix = [int]$_.PrefixLength; network = $net; category = $cat
        }
    })
""" + shell.ps_ascii_json("$list")


@dataclass
class Adapter:
    name: str             # имя адаптера: «Беспроводная сеть», «Ethernet»
    ip: str
    prefix: int = 24
    network: str = ""     # имя сети (профиль Windows, обычно SSID для Wi-Fi)
    category: str = ""    # Public / Private / DomainAuthenticated
    primary: bool = False  # через этот адаптер идёт маршрут по умолчанию

    @property
    def category_title(self) -> str:
        return CATEGORY_TITLES.get(self.category, self.category)

    def describe(self) -> str:
        parts = []
        if self.network:
            parts.append(f"сеть «{self.network}»")
        if self.category:
            parts.append(self.category_title)
        if self.primary:
            parts.append("основной")
        return ", ".join(parts)


def is_usable(ip: str) -> bool:
    """Адрес пригоден для доступа с других ПК (не loopback и не APIPA 169.254.x.x)."""
    return bool(ip) and not ip.startswith(("127.", "169.254.", "0."))


def parse_powershell(text: str) -> List[Adapter]:
    text = text.strip().lstrip("\ufeff")
    if not text:
        return []
    try:
        data = json.loads(text)
    except ValueError:
        return []
    if isinstance(data, dict):
        data = [data]
    adapters = []
    for item in data:
        if not isinstance(item, dict) or not item.get("ip"):
            continue
        adapters.append(Adapter(
            name=str(item.get("name") or "Адаптер"), ip=str(item["ip"]),
            prefix=int(item.get("prefix") or 24),
            network=str(item.get("network") or ""),
            category=str(item.get("category") or "")))
    return adapters


def parse_ip_addr(text: str) -> List[Adapter]:
    """Разбор вывода `ip -o -4 addr show` (Linux)."""
    adapters = []
    for line in text.splitlines():
        parts = line.split()
        if "inet" not in parts or len(parts) < 4:
            continue
        i = parts.index("inet")
        if i + 1 >= len(parts):
            continue
        ip, _, prefix = parts[i + 1].partition("/")
        adapters.append(Adapter(name=parts[1].rstrip(":"), ip=ip,
                                prefix=int(prefix) if prefix.isdigit() else 24))
    return adapters


def primary_ip() -> Optional[str]:
    """IP адаптера с маршрутом по умолчанию. Пакеты не отправляются:
    connect() для UDP только выбирает маршрут."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("8.8.8.8", 80))
        return sock.getsockname()[0]
    except OSError:
        return None
    finally:
        sock.close()


def _system_adapters() -> List[Adapter]:
    if shell.IS_WINDOWS:
        result = shell.powershell(PS_ADAPTERS)
        return parse_powershell(shell.decode(result.stdout)) if result else []
    result = shell.run_command(["ip", "-o", "-4", "addr", "show"])
    if result is None or result.returncode != 0:
        return []
    return parse_ip_addr(shell.decode(result.stdout))


def _fallback_adapters() -> List[Adapter]:
    try:
        ips = socket.gethostbyname_ex(socket.gethostname())[2]
    except OSError:
        return []
    return [Adapter(name="Сетевой адаптер", ip=ip) for ip in ips]


def list_adapters() -> List[Adapter]:
    """Адаптеры с адресами, доступными с других ПК; основной - первым."""
    adapters = _system_adapters() or _fallback_adapters()
    primary = primary_ip()
    result: List[Adapter] = []
    seen = set()
    for adapter in adapters:
        if not is_usable(adapter.ip) or adapter.ip in seen:
            continue
        seen.add(adapter.ip)
        adapter.primary = adapter.ip == primary
        result.append(adapter)
    if primary and is_usable(primary) and primary not in seen:
        result.append(Adapter(name="Основной адаптер", ip=primary, primary=True))
    result.sort(key=lambda a: not a.primary)  # сортировка устойчивая
    return result


def hostname() -> str:
    return socket.gethostname()
