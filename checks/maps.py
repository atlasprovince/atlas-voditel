# ATLAS - Проверки: карты с сайта
"""
Запуск из папки проекта: `python -m checks.maps`. Подставной сайт на этом компьютере отдаёт карту игры и карту
ATLAS, не отвечает или отвечает не тем, а у программы после этого должна быть годная карта. Папка - временная.
"""
from __future__ import annotations

import hashlib
import json
import sys
import tempfile
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import cv2
import numpy as np

from checks.common import verdict
from driver import maps, site

KEY = "key"


class _Site(BaseHTTPRequestHandler):
    """Отвечает `status` и `body`; `short` - обрывает тело на середине."""

    protocol_version = "HTTP/1.1"
    status, body, short = 200, b"", False
    answers: list[int] = []

    def log_message(self, *args) -> None:
        pass

    def do_GET(self) -> None:
        status, body = self.status, self.body
        if self.headers["Authorization"] != f"Bearer {KEY}":
            status = 401
        elif status == 200 and self.headers["If-None-Match"] == f'"{hashlib.sha256(body).hexdigest()}"':
            status = 304
        self.answers.append(status)
        self.send_response(status)
        if status != 304:
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if status != 304:
            self.wfile.write(body[:len(body) // 2] if self.short else body)
        if self.short:
            self.close_connection = True


def _picture(seed: int) -> bytes:
    spots = np.random.default_rng(seed).integers(0, 255, (60, 60, 3), np.uint8)
    return cv2.imencode(".jpg", cv2.resize(spots, (1080, 1080)))[1].tobytes()


def _atlas(width: int, extra: str = "") -> bytes:
    """Карта ATLAS из одной дороги."""
    picture = f'<svg xmlns="http://www.w3.org/2000/svg" class="map-base"><rect width="{width}"/>{extra}</svg>'
    roads = {"nodes": [[0, 0], [width, 0]], "edges": [[0, 1, 0, width, [0, 0, width, 0]]]}
    return json.dumps({"map": picture, "roads": roads}).encode()


def _game(key: str) -> bool:
    try:
        maps.load_game_map(key)
    except OSError:
        return False
    return True


def _ours(key: str) -> bool:
    if key:
        maps.refresh_atlas(key)
    return maps.load_atlas() is not None


def _check(name: str, load: Callable[[str], bool], first: bytes, second: bytes, folder: Path) -> list[tuple[str, bool]]:
    """Одна карта: `load` просит её у сайта, в папке после этого должна быть годная."""
    path = folder / name

    def after(status: int, body: bytes, key: str = KEY, short: bool = False) -> bytes | None:
        """Какая карта у программы после такого ответа сайта; `None` - никакой."""
        _Site.status, _Site.body, _Site.short = status, body, short
        _Site.answers.clear()
        return path.read_bytes() if load(key) else None

    rows = [("карты нет, сайт не отвечает - карты нет", after(503, b"") is None)]
    rows.append(("первая скачана", after(200, first) == first))
    rows.append(("та же второй раз не качается", after(200, first) == first and _Site.answers == [304]))
    rows.append(("новая заменяет прежнюю", after(200, second) == second))
    rows.append(("сайт не отвечает - прежняя", after(503, b"") == second))
    rows.append(("адреса нет - прежняя", after(404, b"{}") == second))
    rows.append(("ответ оборвался - прежняя", after(200, first, short=True) == second))
    rows.append(("пришла не карта - прежняя", after(200, b"<html></html>") == second))
    rows.append(("чужой ключ - прежняя", after(200, first, key="other") == second))
    rows.append(("без ключа сайт не спрашивается", after(200, first, key="") == second and not _Site.answers))
    path.write_bytes(second[:100])
    rows.append(("испорченная на диске скачана заново", after(200, first) == first))
    if name == maps.ATLAS:
        bad = (_atlas(5, "<script>1</script>"), _atlas(5, '<path onload="1"/>'), b'{"map": "<svg/>"}', b"[1]")
        rows.append(("лишнее в рисунке или нет дорог - прежняя", all(after(200, body) == first for body in bad)))
    return [(f"{name}: {text}", passed) for text, passed in rows]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    site.ADDRESS = f"http://127.0.0.1:{server.server_port}"

    with tempfile.TemporaryDirectory() as name:
        folder = maps.FOLDER = Path(name)
        rows = _check(maps.GAME, _game, _picture(1), _picture(2), folder)
        rows += _check(maps.ATLAS, _ours, _atlas(10), _atlas(20), folder)
        rows.append(("лишних файлов не осталось", {path.name for path in folder.iterdir()} == {maps.GAME, maps.ATLAS}))
    server.shutdown()
    return verdict(rows)


if __name__ == "__main__":
    sys.exit(main())
