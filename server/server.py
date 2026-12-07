"""Асинхронный TCP-сервер совместного планировщика задач."""
import asyncio
import logging
from typing import Any, Dict, Optional, Set

from common.protocol import (MAX_REQUEST_SIZE, MAX_RESPONSE_SIZE,
                             PROTOCOL_VERSION, ErrorCode, MsgType,
                             ProtocolError, decode, encode)
from server.service import (ServiceError, TaskService, ValidationError,
                            validate_username)

log = logging.getLogger("server")


class ClientSession:
    """Состояние одного подключённого клиента."""

    def __init__(self, writer: asyncio.StreamWriter) -> None:
        self.writer = writer
        self.username: Optional[str] = None
        peer = writer.get_extra_info("peername")
        self.peer = f"{peer[0]}:{peer[1]}" if peer else "?"

    async def send(self, data: bytes) -> None:
        self.writer.write(data)
        await self.writer.drain()


class TaskServer:
    """Принимает подключения, обрабатывает команды и рассылает
    актуальный список задач всем авторизованным клиентам."""

    def __init__(self, service: TaskService, host: str = "127.0.0.1",
                 port: int = 8765) -> None:
        self.service = service
        self.host = host
        self.port = port
        self._server: Optional[asyncio.base_events.Server] = None
        self._sessions: Set[ClientSession] = set()
        self._handlers: Set[asyncio.Task] = set()

    # ---- жизненный цикл -------------------------------------------------
    async def start(self) -> None:
        # limit ограничивает только ВХОДЯЩИЕ сообщения от клиентов
        self._server = await asyncio.start_server(
            self._handle_client, self.host, self.port, limit=MAX_REQUEST_SIZE)
        # при port=0 ОС выдаёт свободный порт - удобно для тестов
        self.port = self._server.sockets[0].getsockname()[1]
        log.info("Сервер запущен на %s:%s", self.host, self.port)

    async def serve_forever(self) -> None:
        if self._server is None:
            await self.start()
        async with self._server:
            await self._server.serve_forever()

    async def stop(self) -> None:
        if self._server is not None:
            self._server.close()
        for session in list(self._sessions):
            session.writer.close()
        for handler in list(self._handlers):
            handler.cancel()
        await asyncio.gather(*self._handlers, return_exceptions=True)
        if self._server is not None:
            await self._server.wait_closed()
        log.info("Сервер остановлен")

    @property
    def online_users(self) -> list:
        return sorted(s.username for s in self._sessions if s.username)

    def _name_taken(self, username: str, session: ClientSession) -> bool:
        """Имя уже занято другим подключённым участником (без учёта регистра)."""
        key = username.casefold()
        return any(other is not session and other.username
                   and other.username.casefold() == key
                   for other in self._sessions)

    # ---- обработка клиента ----------------------------------------------
    async def _handle_client(self, reader: asyncio.StreamReader,
                             writer: asyncio.StreamWriter) -> None:
        session = ClientSession(writer)
        self._sessions.add(session)
        handler = asyncio.current_task()
        if handler is not None:
            self._handlers.add(handler)
        log.info("Подключение %s", session.peer)
        try:
            while True:
                try:
                    line = await reader.readline()
                except ValueError:  # превышен MAX_MESSAGE_SIZE
                    await self._send_error(session, ErrorCode.BAD_REQUEST,
                                           "Слишком длинное сообщение")
                    break
                if not line:
                    break
                if not line.strip():
                    continue
                await self._process_line(session, line)
        except (ConnectionError, asyncio.IncompleteReadError):
            pass
        finally:
            self._sessions.discard(session)
            self._handlers.discard(handler)
            writer.close()
            log.info("Отключение %s (%s)", session.peer, session.username)
            if session.username and self._server is not None \
                    and self._server.is_serving():
                await self._broadcast_tasks()

    async def _process_line(self, session: ClientSession, line: bytes) -> None:
        request_id = None
        try:
            message = decode(line)
            request_id = message.get("request_id")
            await self._dispatch(session, message)
        except ProtocolError as exc:
            await self._send_error(session, ErrorCode.BAD_REQUEST, str(exc),
                                   request_id)
        except ServiceError as exc:
            await self._send_error(session, exc.code, str(exc), request_id)
        except Exception:  # noqa: BLE001 - сервер не должен падать
            log.exception("Внутренняя ошибка")
            await self._send_error(session, ErrorCode.INTERNAL,
                                   "Внутренняя ошибка сервера", request_id)

    async def _dispatch(self, session: ClientSession,
                        message: Dict[str, Any]) -> None:
        msg_type = message["type"]
        payload = message["payload"]
        request_id = message.get("request_id")

        if msg_type == MsgType.HELLO:
            username = validate_username(payload.get("username"))
            if self._name_taken(username, session):
                log.info("%s: имя '%s' уже занято", session.peer, username)
                raise ValidationError(
                    f"Имя «{username}» уже используется другим участником. "
                    f"Выберите другое имя")
            session.username = username
            log.info("%s представился как '%s'", session.peer, session.username)
            await session.send(encode(MsgType.WELCOME, {
                "username": session.username,
                "protocol_version": PROTOCOL_VERSION,
            }, request_id))
            await self._broadcast_tasks()
            return

        if session.username is None:
            await self._send_error(session, ErrorCode.UNAUTHORIZED,
                                   "Сначала отправьте сообщение hello", request_id)
            return

        if msg_type == MsgType.LIST_TASKS:
            await session.send(self._tasks_message())
            return

        if msg_type == MsgType.ADD_TASK:
            task = self.service.add_task(payload, session.username)
            result = {"id": task.id}
        elif msg_type == MsgType.UPDATE_TASK:
            task = self.service.update_task(payload)
            result = {"id": task.id, "version": task.version}
        elif msg_type == MsgType.DELETE_TASK:
            result = {"id": self.service.delete_task(payload)}
        elif msg_type == MsgType.VOTE:
            voted = self.service.vote(payload, session.username)
            result = {"id": payload["id"], "voted": voted}
        else:
            raise ProtocolError(f"Неизвестный тип сообщения: {msg_type}")

        log.info("%s: %s %s", session.username, msg_type, result)
        await session.send(encode(MsgType.OK, result, request_id))
        await self._broadcast_tasks()

    # ---- отправка ------------------------------------------------------
    def _tasks_message(self) -> bytes:
        # полный список задач может быть большим: используется лимит ответов
        return encode(MsgType.TASKS, {
            "revision": self.service.revision,
            "tasks": [t.to_dict() for t in self.service.list_tasks()],
            "online": self.online_users,
        }, max_size=MAX_RESPONSE_SIZE)

    async def _broadcast_tasks(self) -> None:
        """Рассылает актуальный список всем авторизованным клиентам."""
        data = self._tasks_message()
        for session in list(self._sessions):
            if session.username is None:
                continue
            try:
                await session.send(data)
            except (ConnectionError, RuntimeError):
                self._sessions.discard(session)

    async def _send_error(self, session: ClientSession, code: str,
                          message: str, request_id: Optional[int] = None) -> None:
        try:
            await session.send(encode(MsgType.ERROR,
                                      {"code": code, "message": message},
                                      request_id))
        except (ConnectionError, RuntimeError):
            pass
