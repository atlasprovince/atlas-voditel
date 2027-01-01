# ATLAS - Приложение водителя: сайт
"""Запросы к сайту автобусов: подключение программы, кто подключён, рейс, место машины."""
from __future__ import annotations

import http.client
import json
import os
import threading
import urllib.parse
import urllib.request
from dataclasses import dataclass

from driver.version import VERSION, older

# Другой адрес - для проверок
ADDRESS = os.environ.get("ATLAS_SITE", "https://bus.atlasprovince.com")

# Секунд на ответ и попыток подряд
_TIMEOUT, _TRIES = 4, 2
_LIMIT = 100_000


class Offline(Exception):
    """Сайт не ответил, или ответил не он: сеть, техработы, перегрузка."""


class KeyRejected(Exception):
    """Ключ больше не годится: нужно подключиться заново."""


class NotListed(Exception):
    """Программа этому человеку пока не открыта."""


class Refused(Exception):
    """Сайт не принял место."""


@dataclass(frozen=True)
class Request:
    """Заявка на подключение; `code` водитель сверяет на странице `page`."""

    number: str
    secret: str
    code: str
    page: str


@dataclass(frozen=True)
class Me:
    nick: str
    allowed: bool
    outdated: bool


class _Line(threading.local):
    """Постоянное соединение с сайтом, у каждого потока своё."""

    connection: http.client.HTTPConnection | None = None

    def ask(self, method: str, path: str, data: bytes | None, headers: dict[str, str]) -> tuple[int, bytes]:
        for attempt in range(_TRIES):
            try:
                if not self.connection:
                    self.connection = _connect()
                self.connection.request(method, path, data, headers)
                answer = self.connection.getresponse()
                return answer.status, answer.read(_LIMIT)
            except (OSError, http.client.HTTPException) as error:
                self.close()
                if attempt == _TRIES - 1:
                    raise Offline(str(error)) from error
        raise Offline

    def close(self) -> None:
        if self.connection:
            self.connection.close()
        self.connection = None


_line = _Line()


def _connect() -> http.client.HTTPConnection:
    """Соединение с сайтом, через прокси Windows, если он задан."""
    site = urllib.parse.urlsplit(ADDRESS)
    kind = http.client.HTTPSConnection if site.scheme == "https" else http.client.HTTPConnection
    proxy = urllib.request.getproxies().get(site.scheme)
    if not proxy or urllib.request.proxy_bypass(site.hostname):
        return kind(site.hostname, site.port, timeout=_TIMEOUT)
    through = urllib.parse.urlsplit(proxy if "://" in proxy else f"http://{proxy}")
    connection = kind(through.hostname, through.port, timeout=_TIMEOUT)
    connection.set_tunnel(site.hostname, site.port or (443 if site.scheme == "https" else 80))
    return connection


def _ask(method: str, path: str, body: dict | None = None, key: str = "") -> dict:
    headers = {"User-Agent": f"AtlasDriver/{VERSION}", "Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if key:
        headers["Authorization"] = f"Bearer {key}"
    status, answer = _line.ask(method, path, data, headers)
    if status == 401:
        raise KeyRejected
    if status == 403:
        raise NotListed
    if status != 200:
        raise Offline(f"Ответ {status}")
    try:
        return json.loads(answer)
    except ValueError as error:
        raise Offline("Ответ не JSON") from error


def new_request() -> Request:
    answer = _ask("POST", "/app/link", {})
    page = str(answer.get("page", ""))
    if not answer.get("ok") or not page.startswith("/app/link/"):
        raise Offline(str(answer.get("error", "Ответ не тот")))
    return Request(answer["number"], answer["secret"], answer["code"], ADDRESS + page)


def poll(request: Request) -> tuple[str, str, str]:
    """Что с заявкой: `waiting`, `connected` или `gone`; ключ и ник - у подтверждённой, один раз."""
    answer = _ask("POST", f"/app/link/{request.number}", {"secret": request.secret})
    return str(answer.get("state", "gone")), str(answer.get("key", "")), str(answer.get("nick", ""))


def me(key: str) -> Me:
    answer = _ask("GET", "/app/me", key=key)
    if not answer.get("ok"):
        raise Offline(str(answer.get("error", "Ответ не тот")))
    return Me(str(answer.get("nick", "")), bool(answer.get("allowed")), older(VERSION, answer.get("min_version") or ""))


def trip(key: str, have: str) -> dict:
    """Рейс водителя и итоги его дня. Маршрут рейса `have` сайт не повторяет."""
    answer = _ask("GET", f"/app/trip?have={urllib.parse.quote(have)}", key=key)
    if not answer.get("ok"):
        raise Offline(str(answer.get("error", "Ответ не тот")))
    return answer


def send_place(key: str, x: float, y: float, heading: float | None, on_road: bool, age: float) -> bool:
    """Отправляет место; ответ - идёт ли у водителя рейс."""
    answer = _ask("POST", "/app/place", {
        "x": round(x, 2), "y": round(y, 2), "heading": None if heading is None else round(heading, 1) % 360,
        "on_road": on_road, "age_ms": round(age * 1000), "version": VERSION,
    }, key)
    if not answer.get("ok"):
        raise Refused(str(answer.get("error", "")))
    return bool(answer.get("trip"))
