# ATLAS - Приложение водителя: сайт
"""Запросы к сайту автобусов: подключение программы, кто подключён, карта игры, рейс, место машины."""
from __future__ import annotations

import hashlib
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
# Наибольший ответ и наибольшая карта, байт
_LIMIT, _MAP_LIMIT = 100_000, 20_000_000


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

    def ask(
        self, method: str, path: str, data: bytes | None, headers: dict[str, str], limit: int,
    ) -> tuple[int, bytes]:
        for attempt in range(_TRIES):
            try:
                if not self.connection:
                    self.connection = _connect()
                self.connection.request(method, path, data, headers)
                answer = self.connection.getresponse()
                body = answer.read(limit)
                if answer.length:
                    raise http.client.IncompleteRead(body, answer.length)
                return answer.status, body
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


def _send(
    method: str, path: str, data: bytes | None, headers: dict[str, str], key: str, limit: int = _LIMIT,
) -> tuple[int, bytes]:
    """Код и тело ответа; отказ по ключу - исключением."""
    headers["User-Agent"] = f"AtlasDriver/{VERSION}"
    if key:
        headers["Authorization"] = f"Bearer {key}"
    status, answer = _line.ask(method, path, data, headers, limit)
    if status == 401:
        raise KeyRejected
    if status == 403:
        raise NotListed
    return status, answer


def _ask(method: str, path: str, body: dict | None = None, key: str = "") -> dict:
    headers = {"Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    status, answer = _send(method, path, data, headers, key)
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


def game_map(key: str, have: bytes) -> bytes | None:
    """Карта игры; `None` - у программы уже такая же."""
    headers = {"Accept": "image/jpeg"}
    if have:
        headers["If-None-Match"] = f'"{hashlib.sha256(have).hexdigest()}"'
    status, answer = _send("GET", "/app/map", None, headers, key, _MAP_LIMIT)
    if status == 304:
        return None
    if status != 200:
        raise Offline(f"Ответ {status}")
    return answer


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


def leave_map(key: str) -> None:
    """Показ выключен: сайт убирает машину с карты сразу."""
    _ask("POST", "/app/place/off", {}, key)
