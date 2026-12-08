"""Графический интерфейс клиента (Tkinter)."""
import queue
import tkinter as tk
from tkinter import messagebox, ttk
from typing import Any, Dict, Optional, Tuple
from client import settings

from client.connection import ServerConnection
from common.models import PRIORITY_TITLES, STATUS_TITLES, Task
from common.protocol import ErrorCode, MsgType

POLL_MS = 100
LOGIN_TIMEOUT_MS = 5000
ALL = "Все"
DISCONNECTED = "_disconnected"  # служебное сообщение от сетевого потока
OVERDUE_BG = "#ffd9d9"         # фон просроченных задач


def _key_by_title(mapping: Dict[str, str], title: str) -> str:
    return next(k for k, v in mapping.items() if v == title)


class LoginFrame(ttk.Frame):
    """Экран подключения к серверу."""

    def __init__(self, master: tk.Misc, on_connect, host: str, port: int,
                 username: str) -> None:
        super().__init__(master, padding=20)
        self._on_connect = on_connect
        self.host = tk.StringVar(value=host)
        self.port = tk.StringVar(value=str(port))
        self.username = tk.StringVar(value=username)
        rows = (("Сервер:", self.host), ("Порт:", self.port),
                ("Имя участника:", self.username))
        for i, (label, var) in enumerate(rows):
            ttk.Label(self, text=label).grid(row=i, column=0, sticky="w", pady=4)
            ttk.Entry(self, textvariable=var, width=30).grid(row=i, column=1, pady=4)
        ttk.Button(self, text="Подключиться", command=self._submit).grid(
            row=3, column=0, columnspan=2, pady=10)
        master.bind("<Return>", lambda _e: self._submit())

    def _submit(self) -> None:
        try:
            port = int(self.port.get())
        except ValueError:
            messagebox.showerror("Ошибка", "Порт должен быть числом")
            return
        name = self.username.get().strip()
        if not name or len(name) > 50:
            messagebox.showerror("Ошибка", "Укажите имя участника (до 50 символов)")
            return
        self._on_connect(self.host.get().strip(), port, name)


class TaskForm(ttk.LabelFrame):
    """Форма просмотра и редактирования задачи."""

    def __init__(self, master: tk.Misc) -> None:
        super().__init__(master, text="Задача", padding=10)
        self.task_id: Optional[int] = None
        self.version: Optional[int] = None
        self.title_var = tk.StringVar()
        self.status_var = tk.StringVar(value=STATUS_TITLES["todo"])
        self.priority_var = tk.StringVar(value=PRIORITY_TITLES["medium"])
        self.assignee_var = tk.StringVar()
        self.due_var = tk.StringVar()

        ttk.Label(self, text="Название:").grid(row=0, column=0, sticky="w")
        ttk.Entry(self, textvariable=self.title_var, width=40).grid(
            row=0, column=1, sticky="ew", pady=2)
        ttk.Label(self, text="Описание:").grid(row=1, column=0, sticky="nw")
        self.description = tk.Text(self, width=40, height=8, wrap="word")
        self.description.grid(row=1, column=1, sticky="nsew", pady=2)
        ttk.Label(self, text="Статус:").grid(row=2, column=0, sticky="w")
        ttk.Combobox(self, textvariable=self.status_var, state="readonly",
                     values=list(STATUS_TITLES.values())).grid(
            row=2, column=1, sticky="ew", pady=2)
        ttk.Label(self, text="Приоритет:").grid(row=3, column=0, sticky="w")
        ttk.Combobox(self, textvariable=self.priority_var, state="readonly",
                     values=list(PRIORITY_TITLES.values())).grid(
            row=3, column=1, sticky="ew", pady=2)
        ttk.Label(self, text="Ответственный:").grid(row=4, column=0, sticky="w")
        self.assignee_box = ttk.Combobox(self, textvariable=self.assignee_var)
        self.assignee_box.grid(row=4, column=1, sticky="ew", pady=2)
        ttk.Label(self, text="Срок (ГГГГ-ММ-ДД):").grid(row=5, column=0, sticky="w")
        ttk.Entry(self, textvariable=self.due_var).grid(
            row=5, column=1, sticky="ew", pady=2)
        self.info = ttk.Label(self, text="", foreground="gray", wraplength=380)
        self.info.grid(row=6, column=0, columnspan=2, sticky="w", pady=4)
        self.columnconfigure(1, weight=1)
        self.rowconfigure(1, weight=1)

    def clear(self) -> None:
        self.task_id = self.version = None
        self.title_var.set("")
        self.description.delete("1.0", "end")
        self.status_var.set(STATUS_TITLES["todo"])
        self.priority_var.set(PRIORITY_TITLES["medium"])
        self.assignee_var.set("")
        self.due_var.set("")
        self.info.config(text="Новая задача")

    def load(self, task: Task) -> None:
        self.task_id, self.version = task.id, task.version
        self.title_var.set(task.title)
        self.description.delete("1.0", "end")
        self.description.insert("1.0", task.description)
        self.status_var.set(STATUS_TITLES[task.status])
        self.priority_var.set(PRIORITY_TITLES[task.priority])
        self.assignee_var.set(task.assignee)
        self.due_var.set(task.due_date)
        voters = ", ".join(task.voters) or "нет"
        overdue = "  ⚠ ПРОСРОЧЕНА" if task.is_overdue() else ""
        self.info.config(text=f"#{task.id}, версия {task.version}, "
                              f"автор: {task.created_by}, голоса: {voters}{overdue}")

    def values(self) -> Dict[str, Any]:
        return {
            "title": self.title_var.get().strip(),
            "description": self.description.get("1.0", "end-1c"),
            "status": _key_by_title(STATUS_TITLES, self.status_var.get()),
            "priority": _key_by_title(PRIORITY_TITLES, self.priority_var.get()),
            "assignee": self.assignee_var.get().strip(),
            "due_date": self.due_var.get().strip(),
        }


class MainFrame(ttk.Frame):
    """Основное окно: список задач + форма + кнопки действий."""

    COLUMNS = (("id", "#", 40), ("title", "Название", 220),
               ("status", "Статус", 110), ("priority", "Приоритет", 90),
               ("assignee", "Ответственный", 110), ("due", "Срок", 100),
               ("votes", "Голоса", 60))

    def __init__(self, master: tk.Misc, conn: ServerConnection) -> None:
        super().__init__(master, padding=8)
        self.conn = conn
        self.filter_var = tk.StringVar(value=ALL)
        self._reload_id: Optional[int] = None    # перезагрузить форму после OK
        self._deleting_id: Optional[int] = None  # задача, которую удаляем мы сами
        self.status_line = tk.StringVar()

        top = ttk.Frame(self)
        top.pack(fill="x")
        ttk.Label(top, textvariable=self.status_line).pack(side="left")
        box = ttk.Combobox(top, textvariable=self.filter_var, state="readonly",
                           width=15, values=[ALL] + list(STATUS_TITLES.values()))
        box.pack(side="right")
        box.bind("<<ComboboxSelected>>", lambda _e: self.render())
        ttk.Label(top, text="Фильтр:").pack(side="right", padx=4)

        body = ttk.Panedwindow(self, orient="horizontal")
        body.pack(fill="both", expand=True, pady=6)
        self.tree = ttk.Treeview(body, columns=[c[0] for c in self.COLUMNS],
                                 show="headings", selectmode="browse")
        for key, title, width in self.COLUMNS:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, anchor="w")
        self.tree.tag_configure("done", foreground="gray")
        self.tree.tag_configure("high", foreground="#b00020")
        self.tree.tag_configure("overdue", background=OVERDUE_BG)
        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        body.add(self.tree, weight=3)
        self.form = TaskForm(body)
        body.add(self.form, weight=2)

        buttons = ttk.Frame(self)
        buttons.pack(fill="x")
        for text, cmd in (("Новая", self.new_task), ("Добавить", self.add_task),
                          ("Сохранить", self.save_task),
                          ("Обновить", self.reload_task),
                          ("Удалить", self.delete_task),
                          ("Голос за приоритет", self.vote),
                          ("Взять себе", self.assign_me)):
            ttk.Button(buttons, text=text, command=cmd).pack(side="left", padx=2)
        for status, title in STATUS_TITLES.items():
            ttk.Button(buttons, text=f"→ {title}",
                       command=lambda s=status: self.quick_status(s)).pack(
                side="right", padx=2)
        self.form.clear()

    # ---- отображение --------------------------------------------------
    @staticmethod
    def _row_tags(task: Task, overdue: bool) -> Tuple[str, ...]:
        tags = []
        if task.status == "done":
            tags.append("done")
        elif task.priority == "high":
            tags.append("high")
        if overdue:
            tags.append("overdue")
        return tuple(tags)

    def render(self) -> None:
        selected = self.form.task_id
        self.tree.delete(*self.tree.get_children())
        flt = self.filter_var.get()
        overdue_total = 0
        for t in self.conn.tasks:
            overdue = t.is_overdue()
            overdue_total += overdue
            if flt != ALL and STATUS_TITLES[t.status] != flt:
                continue
            due = f"⚠ {t.due_date}" if overdue else t.due_date
            self.tree.insert("", "end", iid=str(t.id), tags=self._row_tags(t, overdue),
                             values=(t.id, t.title, STATUS_TITLES[t.status],
                                     PRIORITY_TITLES[t.priority], t.assignee, due,
                                     t.votes))
        line = (f"Вы: {self.conn.username}   |   Онлайн: {', '.join(self.conn.online)}"
                f"   |   Задач: {len(self.conn.tasks)}")
        if overdue_total:
            line += f"   |   ⚠ Просрочено: {overdue_total}"
        self.status_line.set(line)
        self.form.assignee_box.config(values=self.conn.online)
        if selected is None:
            return
        task = self.conn.find_task(selected)
        if task is None:
            self._on_open_task_deleted(selected)
            return
        if self.tree.exists(str(selected)):
            self.tree.selection_set(str(selected))
        if self._reload_id == selected:
            self._reload_id = None
            self.form.load(task)
        elif task.version != self.form.version:
            # не затираем несохранённые правки пользователя - предупреждаем
            self.form.info.config(
                text=f"⚠ Задача изменена другим участником "
                     f"(версия {task.version}). Нажмите «Обновить».")

    def _on_open_task_deleted(self, task_id: int) -> None:
        """Задача, открытая в форме, исчезла из списка."""
        self._reload_id = None
        if task_id == self._deleting_id:  # удалили мы сами - просто очищаем
            self._deleting_id = None
            self.form.clear()
            return
        # Удалил другой участник: данные формы не трогаем, а отвязываем
        # их от удалённой задачи - их можно добавить как новую задачу.
        self.form.task_id = self.form.version = None
        self.form.info.config(
            text=f"⚠ Задача #{task_id} удалена другим участником. "
                 f"Данные формы сохранены.")
        messagebox.showwarning(
            "Задача удалена",
            f"Задачу #{task_id}, открытую у вас в форме, удалил другой участник.\n\n"
            f"Введённые данные остались в форме. Нажмите «Добавить», "
            f"чтобы создать задачу заново, или «Новая», чтобы очистить форму.")

    def _on_select(self, _event=None) -> None:
        sel = self.tree.selection()
        if not sel:
            return
        task_id = int(sel[0])
        # повторное выделение той же задачи (в т.ч. программное при render)
        # не должно затирать несохранённые правки в форме
        if task_id == self.form.task_id:
            return
        task = self.conn.find_task(task_id)
        if task is not None:
            self.form.load(task)

    def reload_task(self) -> None:
        task_id = self._require_selected()
        task = self.conn.find_task(task_id) if task_id else None
        if task is not None:
            self.form.load(task)

    # ---- действия ------------------------------------------------------
    def _require_selected(self) -> Optional[int]:
        if self.form.task_id is None:
            messagebox.showinfo("Подсказка", "Выберите задачу в списке")
        return self.form.task_id

    def new_task(self) -> None:
        self.tree.selection_remove(self.tree.selection())
        self.form.clear()

    def add_task(self) -> None:
        data = self.form.values()
        if not data["title"]:
            messagebox.showwarning("Внимание", "Введите название задачи")
            return
        self.form.task_id = self.form.version = None  # ждём id в ответе OK
        self.conn.send(MsgType.ADD_TASK, data)

    def save_task(self) -> None:
        if self._require_selected() is None:
            return
        self.conn.update_task(self.form.task_id, self.form.version,
                              **self.form.values())

    def delete_task(self) -> None:
        task_id = self._require_selected()
        if task_id is not None and messagebox.askyesno(
                "Удаление", f"Удалить задачу #{task_id}?"):
            self._deleting_id = task_id
            self.conn.delete_task(task_id)

    def vote(self) -> None:
        task_id = self._require_selected()
        if task_id is not None:
            self.conn.vote(task_id)

    def assign_me(self) -> None:
        task_id = self._require_selected()
        if task_id is not None:
            self.conn.update_task(task_id, assignee=self.conn.username)

    def quick_status(self, status: str) -> None:
        task_id = self._require_selected()
        if task_id is not None:
            self.conn.set_status(task_id, status)

    # ---- входящие сообщения -------------------------------------------
    def handle(self, message: Dict[str, Any]) -> None:
        mtype, payload = message["type"], message["payload"]
        if mtype == MsgType.OK and "id" in payload:
            # наше изменение принято: после рассылки показать актуальную версию
            if self.form.task_id in (None, payload["id"]):
                self.form.task_id = payload["id"]
                self._reload_id = payload["id"]
        elif mtype == MsgType.TASKS:
            self.render()
        elif mtype == MsgType.ERROR:
            self._deleting_id = None
            if payload.get("code") == ErrorCode.CONFLICT:
                if messagebox.askyesno(
                        "Конфликт редактирования",
                        payload["message"] + "\n\nЗагрузить актуальную версию?"):
                    task = self.conn.find_task(self.form.task_id or 0)
                    if task:
                        self.form.load(task)
            else:
                messagebox.showerror("Ошибка сервера", payload.get("message", ""))


class PlannerApp:
    """Корневой объект GUI. Передаёт сообщения из сетевого потока в
    главный поток Tk через потокобезопасную очередь.

    Главное окно открывается только после ответа welcome. Если сервер отклонил
    вход (например, имя занято), пользователь остаётся на экране подключения.
    """

    def __init__(self, host: str, port: int, username: str = "") -> None:
        self.root = tk.Tk()
        self.root.title("Совместный планировщик задач")
        self.root.minsize(900, 480)
        self.inbox: "queue.Queue[Dict[str, Any]]" = queue.Queue()
        self.conn: Optional[ServerConnection] = None
        self.main: Optional[MainFrame] = None
        self._login_params: Optional[Tuple[str, int, str]] = None
        self._closed = False
        self.login = LoginFrame(self.root, self.connect, host, port, username)
        self.login.pack(expand=True)
        self.root.protocol("WM_DELETE_WINDOW", self.quit)
        self.root.after(POLL_MS, self._poll)

    # ---- вход ---------------------------------------------------------
    def connect(self, host: str, port: int, username: str) -> None:
        if self.conn is not None:  # уже ждём ответа на предыдущую попытку
            return
        conn = ServerConnection(
            host, port, username, on_message=self.inbox.put,
            on_disconnect=lambda: self.inbox.put({"type": DISCONNECTED,
                                                  "payload": {}}))
        try:
            conn.connect()
        except OSError as exc:
            messagebox.showerror("Нет соединения",
                                 f"Не удалось подключиться к {host}:{port}\n{exc}")
            return
        self.conn = conn
        self._login_params = (host, port, username)
        self.root.after(LOGIN_TIMEOUT_MS, self._check_login_timeout, conn)

    def _check_login_timeout(self, conn: ServerConnection) -> None:
        if not self._closed and self.main is None and self.conn is conn:
            self._abort_login("Сервер не ответил на запрос подключения.")

    def _abort_login(self, text: str) -> None:
        if self.conn is not None:
            self.conn.close()
            self.conn = None
        messagebox.showerror("Не удалось войти", text)

    def _on_login_reply(self, message: Dict[str, Any]) -> None:
        mtype = message["type"]
        if mtype == MsgType.WELCOME:
            settings.save(*self._login_params)
            self.root.unbind("<Return>")
            self.login.destroy()
            self.main = MainFrame(self.root, self.conn)
            self.main.pack(fill="both", expand=True)
        elif mtype == MsgType.ERROR:
            self._abort_login(message["payload"].get("message", "Ошибка сервера"))
        elif mtype == DISCONNECTED:
            self._abort_login("Сервер разорвал соединение.")

    # ---- цикл обработки сообщений -------------------------------------
    def _poll(self) -> None:
        while not self._closed:
            try:
                message = self.inbox.get_nowait()
            except queue.Empty:
                break
            if self.conn is None:  # остатки от прерванной попытки входа
                continue
            if self.main is None:
                self._on_login_reply(message)
            elif message["type"] == DISCONNECTED:
                messagebox.showerror("Соединение потеряно",
                                     "Сервер разорвал соединение")
                self.quit()
            else:
                self.main.handle(message)
        if not self._closed:
            self.root.after(POLL_MS, self._poll)

    def run(self) -> None:
        self.root.mainloop()

    def quit(self) -> None:
        if self._closed:
            return
        self._closed = True
        if self.conn:
            self.conn.close()
        self.root.destroy()
