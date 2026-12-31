# ATLAS - Приложение водителя: связь с сайтом
"""Фоновая работа с сайтом: подключение программы и отправка места."""
from __future__ import annotations

import threading
import time
import webbrowser
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum, auto

from driver import site
from driver.account import Account
from driver.journal import log

# Секунд между вопросами о заявке и между отправками места
_ASK_EVERY = 2.0
SEND_EVERY = 3.0


class Login(threading.Thread):
    """
    Подключение: заявка, страница в браузере, ожидание «Подключить». `show` получает имя экрана и код,
    `done` - ключ.
    """

    def __init__(self, show: Callable[[str, str], None], done: Callable[[Account], None]) -> None:
        super().__init__(daemon=True)
        self._show, self._done = show, done
        self._stopped = threading.Event()
        self._request: site.Request | None = None

    def stop(self) -> None:
        self._stopped.set()

    def open_page(self) -> None:
        if self._request:
            webbrowser.open(self._request.page)

    def run(self) -> None:
        try:
            self._request = site.new_request()
        except (site.Offline, site.KeyRejected, site.NotListed):
            self._tell("nosite")
            return
        self._tell("wait", self._request.code)
        self.open_page()
        while not self._stopped.wait(_ASK_EVERY):
            try:
                state, key, nick = site.poll(self._request)
            except (site.Offline, site.KeyRejected, site.NotListed):
                continue
            if state == "gone":
                self._tell("login")
                return
            if state == "connected" and not self._stopped.is_set():
                self._done(Account(key, nick))
                return

    def _tell(self, name: str, code: str = "") -> None:
        if not self._stopped.is_set():
            self._show(name, code)


@dataclass(frozen=True)
class Spot:
    """Место на карте ATLAS и когда оно снято."""

    x: float
    y: float
    heading: float | None
    on_road: bool
    taken: float


class Status(Enum):
    """Что сайт ответил на последнее место: `IDLE` - рейса нет, `NEW` - ответа ещё не было."""

    NEW = auto()
    IDLE = auto()
    ON_TRIP = auto()
    OFFLINE = auto()
    REJECTED = auto()
    NOT_LISTED = auto()


class Sender(threading.Thread):
    """Раз в `SEND_EVERY` секунд отправляет последнее место; нового нет - молчит."""

    def __init__(self, key: str) -> None:
        super().__init__(daemon=True)
        self._key = key
        self._spot: Spot | None = None
        self._stopped = threading.Event()
        self.status = Status.NEW

    def stop(self) -> None:
        self._stopped.set()

    def put(self, spot: Spot) -> None:
        self._spot = spot

    def run(self) -> None:
        while not self._stopped.wait(0.1 if self.status is Status.NEW else SEND_EVERY):
            spot, self._spot = self._spot, None
            if not spot:
                continue
            age, before = time.monotonic() - spot.taken, self.status
            self.status = self._send(spot, age)
            if self.status is not before:
                log.info("Сайт: %s", self.status.name)
            if self.status in (Status.REJECTED, Status.NOT_LISTED):
                return

    def _send(self, spot: Spot, age: float) -> Status:
        try:
            on_trip = site.send_place(self._key, spot.x, spot.y, spot.heading, spot.on_road, age)
        except site.Offline:
            return Status.OFFLINE
        except site.KeyRejected:
            return Status.REJECTED
        except site.NotListed:
            return Status.NOT_LISTED
        return Status.ON_TRIP if on_trip else Status.IDLE
