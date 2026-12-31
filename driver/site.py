# ATLAS - Приложение водителя: сайт
"""Запросы к сайту автобусов: подключение программы, кто подключён, место машины."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass

from driver.version import VERSION, older

# Другой адрес - для проверок
ADDRESS = os.environ.get("ATLAS_SITE", "https://bus.atlasprovince.com")

_TIMEOUT = 8
_LIMIT = 100_000


class Offline(Exception):
    """Сайт не ответил, или ответил не он: сеть, техработы, перегрузка."""


class KeyRejected(Exception):
    """Ключ больше не годится: нужно подключиться заново."""


class NotListed(Exception):
    """Программа этому человеку пока не открыта."""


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


def _ask(method: str, path: str, body: dict | None = None, key: str = "") -> dict:
    headers = {"User-Agent": f"AtlasDriver/{VERSION}", "Accept": "application/json"}
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    if key:
        headers["Authorization"] = f"Bearer {key}"
    request = urllib.request.Request(ADDRESS + path, data, headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT) as answer:
            return json.loads(answer.read(_LIMIT))
    except urllib.error.HTTPError as error:
        if error.code == 401:
            raise KeyRejected from error
        if error.code == 403:
            raise NotListed from error
        raise Offline(f"Ответ {error.code}") from error
    except (OSError, ValueError) as error:
        raise Offline(str(error)) from error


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


def send_place(key: str, x: float, y: float, heading: float | None, on_road: bool, age: float) -> bool:
    """Отправляет место; ответ - идёт ли у водителя рейс."""
    answer = _ask("POST", "/app/place", {
        "x": round(x, 2), "y": round(y, 2), "heading": None if heading is None else round(heading, 1) % 360,
        "on_road": on_road, "age_ms": round(age * 1000), "version": VERSION,
    }, key)
    return bool(answer.get("trip"))
