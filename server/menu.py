"""Интерактивное консольное меню запуска сервера.

Показывает адреса сетевых адаптеров, состояние порта и позволяет
открыть/закрыть порт в брандмауэре Windows. Все пункты выбираются цифрами,
чтобы не зависеть от раскладки клавиатуры.
"""
from typing import Callable, List, NamedTuple, Optional, Tuple

from server import firewall, netinfo
from server.netinfo import ALL_INTERFACES, LOOPBACK

YES = {"", "д", "да", "y", "yes"}
LINE = "=" * 72
THIN = "-" * 72


class Item(NamedTuple):
    key: str
    label: str
    action: str           # "host" или имя метода ServerMenu
    value: Optional[str] = None


def _row(name: str, ip: str, note: str = "") -> str:
    name = name if len(name) <= 24 else name[:23] + "…"
    return f"{name:<24} {ip:<15} {note}".rstrip()


class ServerMenu:
    """Меню выбора адреса. run() возвращает (host, port) или None (выход).

    Ввод/вывод и системные модули передаются снаружи - это позволяет
    тестировать меню с подставными объектами (без сети и брандмауэра).
    """

    def __init__(self, port: int, db_path: str = "tasks.db",
                 input_fn: Callable[[str], str] = input,
                 output: Callable[..., None] = print,
                 net=netinfo, fw=firewall) -> None:
        self.port = port
        self.db_path = db_path
        self.input = input_fn
        self.out = output
        self.net = net
        self.fw = fw
        self.adapters: List[netinfo.Adapter] = []

    # ---- главный цикл ----------------------------------------------------
    def run(self) -> Optional[Tuple[str, int]]:
        self.refresh(quiet=True)
        try:
            while True:
                items = self._items()
                self._show(items)
                choice = self.input("Выберите пункт: ").strip()
                item = next((i for i in items if i.key == choice), None)
                if item is None:
                    self.out("Нет такого пункта.")
                elif item.action == "exit":
                    return None
                elif item.action == "host":
                    if self._ready_to_start(item.value):
                        self._print_hints(item.value)
                        return item.value, self.port
                else:
                    getattr(self, item.action)()
                    self.input("Нажмите Enter, чтобы вернуться в меню...")
        except (EOFError, KeyboardInterrupt):
            self.out("")
            return None

    def _items(self) -> List[Item]:
        hosts = [("Локальный (Local)", LOOPBACK, "только этот компьютер")]
        hosts += [(a.name, a.ip, a.describe()) for a in self.adapters]
        hosts.append(("Все адаптеры", ALL_INTERFACES, "подключения по любому адресу"))
        items = [Item(str(n), _row(*h), "host", h[1]) for n, h in enumerate(hosts, 1)]
        actions = [(f"Статус порта {self.port} (подробно)", "status"),
                   (f"Открыть порт {self.port} в брандмауэре", "open_port"),
                   (f"Закрыть порт {self.port} в брандмауэре", "close_port"),
                   ("Изменить порт", "change_port"),
                   ("Обновить список адаптеров", "refresh")]
        start = len(items) + 1
        items += [Item(str(n), label, action)
                  for n, (label, action) in enumerate(actions, start)]
        items.append(Item("0", "Выход", "exit"))
        return items

    def _show(self, items: List[Item]) -> None:
        self.out("")
        self.out(LINE)
        self.out("  Совместный планировщик задач - сервер")
        self.out(f"  Компьютер: {self.net.hostname()}    База: {self.db_path}")
        self.out(LINE)
        self.out("  Запустить сервер на адресе:")
        for item in items:
            if item.action == "status":
                self.out(THIN)
                self.out("  " + self._port_summary())
            if item.action == "exit":
                self.out(THIN)
            self.out(f"  {item.key:>2}. {item.label}")
        self.out(LINE)

    def _port_summary(self) -> str:
        busy = "свободен" if self.fw.is_port_free(self.port) else "ЗАНЯТ другой программой"
        rule = {True: "открыт", False: "закрыт (правило не создано)",
                None: "не проверяется (не Windows)"}[self.fw.rule_exists(self.port)]
        return f"Порт {self.port}: {busy}; брандмауэр: {rule}"

    # ---- запуск ---------------------------------------------------------
    def _ask_yes(self, question: str) -> bool:
        return self.input(question).strip().lower() in YES

    def _ready_to_start(self, host: str) -> bool:
        if not self.fw.is_port_free(self.port, host):
            self.out(f"Порт {self.port} занят (возможно, сервер уже запущен). "
                     "Закройте другую копию или выберите другой порт.")
            return False
        if host != LOOPBACK and self.fw.rule_exists(self.port) is False:
            self.out(f"ВНИМАНИЕ: порт {self.port} не открыт в брандмауэре - "
                     "клиенты с других ПК могут не подключиться.")
            if self._ask_yes("Открыть порт сейчас? [Д/н]: "):
                self.open_port()
        return True

    def _print_hints(self, host: str) -> None:
        self.out(THIN)
        if host == LOOPBACK:
            self.out(f"Клиенты на ЭТОМ компьютере: сервер {LOOPBACK}, порт {self.port}")
        elif host == ALL_INTERFACES:
            self.out("Клиенты подключаются по адресу адаптера из их сети:")
            for a in self.adapters:
                self.out(f"    {a.ip:<15} порт {self.port}   ({a.name})")
        else:
            self.out(f"Клиенты подключаются: сервер {host}, порт {self.port}")
        self.out("Остановить сервер: Ctrl+C")
        self.out(THIN)

    # ---- действия меню --------------------------------------------------
    def status(self) -> None:
        port = self.port
        self.out(THIN)
        self.out(f"Статус порта {port}")
        if self.fw.is_port_free(port):
            self.out("  Занятость:    свободен - сервер можно запускать")
        else:
            self.out("  Занятость:    ЗАНЯТ - порт уже слушает другая программа или копия сервера")
        rule = self.fw.rule_exists(port)
        if rule is None:
            self.out("  Брандмауэр:   не проверяется (работает только в Windows)")
            return
        name = self.fw.rule_name(port)
        if rule:
            self.out(f"  Брандмауэр:   открыт - правило «{name}», доступ из локальной сети")
        else:
            self.out(f"  Брандмауэр:   правило «{name}» не создано")
        admin = "администратор" if self.fw.is_admin() else \
            "обычный пользователь (для изменения правил Windows запросит UAC)"
        self.out(f"  Права:        {admin}")
        self.out("  Проверка запрещающих правил для программы сервера...")
        blocking = self.fw.blocking_rules()
        if blocking is None:
            self.out("  Запреты:      проверить не удалось")
        elif not blocking:
            self.out("  Запреты:      нет")
        else:
            self.out(f"  Запреты:      НАЙДЕНО {len(blocking)}: {', '.join(blocking)}")
            self.out("  Они появляются, если в окне брандмауэра нажать «Отмена», и "
                     "перекрывают открытый порт.")
            if self._ask_yes("  Удалить запрещающие правила? [Д/н]: "):
                self.out("  " + self.fw.remove_blocking_rules()[1])

    def open_port(self) -> None:
        self.out(self.fw.open_port(self.port)[1])

    def close_port(self) -> None:
        self.out(self.fw.close_port(self.port)[1])

    def change_port(self) -> None:
        text = self.input(f"Новый порт (1024-65535, сейчас {self.port}): ").strip()
        if text.isdigit() and 1024 <= int(text) <= 65535:
            self.port = int(text)
            self.out(f"Порт изменён на {self.port}.")
        else:
            self.out("Некорректный номер порта - оставлен прежний.")

    def refresh(self, quiet: bool = False) -> None:
        if not quiet:
            self.out("Поиск сетевых адаптеров...")
        self.adapters = self.net.list_adapters()
        if not self.adapters:
            self.out("Сетевые адаптеры с IPv4-адресом не найдены "
                     "(компьютер не подключён к сети?).")
