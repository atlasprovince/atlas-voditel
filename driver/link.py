# ATLAS - Приложение водителя: связь с сайтом
"""Фоновая работа с сайтом: подключение программы, рейс и отправка места."""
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
from driver.trip import Guide

# Секунд между вопросами о заявке, между вопросами о рейсе и между отправками места
_ASK_EVERY = 2.0
_TRIP_EVERY = 5.0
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


class Follower(threading.Thread):
    """
    Следит за рейсом, пока водитель вошёл: ответы сайта - в `guide`, после каждого вызывает `tell`. Нет связи - рейс
    остаётся прежним. `refuse` - сайт больше не пускает.
    """

    def __init__(self, key: str, guide: Guide, tell: Callable[[], None], refuse: Callable[[Status], None]) -> None:
        super().__init__(daemon=True)
        self._key, self._guide, self._tell, self._refuse = key, guide, tell, refuse
        self._stopped = threading.Event()

    def stop(self) -> None:
        self._stopped.set()

    def run(self) -> None:
        problem = ""
        while not self._stopped.is_set():
            before, problem = problem, ""
            try:
                answer = site.trip(self._key, self._guide.have)
                if self._stopped.is_set():
                    return
                self._guide.take(answer)
                self._tell()
            except (site.Offline, ValueError) as error:
                problem = str(error)
            except (site.KeyRejected, site.NotListed) as error:
                if not self._stopped.is_set():
                    self._refuse(Status.REJECTED if isinstance(error, site.KeyRejected) else Status.NOT_LISTED)
                return
            if problem != before:
                log.info("Рейс: %s", problem or "есть ответ")
            self._stopped.wait(_TRIP_EVERY)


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
    OUTDATED = auto()


# Дальше места не отправляются
REFUSALS = (Status.REJECTED, Status.NOT_LISTED, Status.OUTDATED)


class Sender(threading.Thread):
    """Раз в `SEND_EVERY` секунд отправляет последнее место; нового нет - молчит. Остановлен - говорит об этом сайту."""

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
            if self.status in REFUSALS:
                return
        try:
            site.leave_map(self._key)
        except (site.Offline, site.KeyRejected, site.NotListed) as error:
            log.info("Сайт не узнал, что показ выключен: %s %s", type(error).__name__, error)

    def _send(self, spot: Spot, age: float) -> Status:
        try:
            try:
                on_trip = site.send_place(self._key, spot.x, spot.y, spot.heading, spot.on_road, age)
            except site.Refused:
                if site.me(self._key).outdated:
                    return Status.OUTDATED
                return Status.IDLE if self.status is Status.NEW else self.status
        except site.Offline:
            return Status.OFFLINE
        except site.KeyRejected:
            return Status.REJECTED
        except site.NotListed:
            return Status.NOT_LISTED
        return Status.ON_TRIP if on_trip else Status.IDLE
