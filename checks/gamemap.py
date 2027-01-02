# ATLAS - Проверки: карта игры с сайта
"""
Запуск из папки проекта: `python -m checks.gamemap`. Подставной сайт на этом компьютере отдаёт карту, не
отвечает или отвечает не тем, а у программы после этого должна быть годная карта. Папка - временная.
"""
from __future__ import annotations

import hashlib
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import cv2
import numpy as np

from checks.common import verdict
from driver import gamemap, site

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


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    first, second = _picture(1), _picture(2)
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Site)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    site.ADDRESS = f"http://127.0.0.1:{server.server_port}"

    with tempfile.TemporaryDirectory() as folder:
        gamemap.FOLDER = Path(folder)
        gamemap._FILE = Path(folder) / "game_map.jpg"

        def after(status: int, body: bytes, key: str = KEY, short: bool = False) -> bytes | None:
            """Какая карта у программы после такого ответа сайта; `None` - никакой."""
            _Site.status, _Site.body, _Site.short = status, body, short
            _Site.answers.clear()
            try:
                gamemap.load_game_map(key)
            except OSError:
                return None
            return gamemap._FILE.read_bytes()

        rows = [("карты нет, сайт не отвечает - ошибка", after(503, b"") is None)]
        rows.append(("первая карта скачана", after(200, first) == first))
        rows.append(("та же карта второй раз не качается", after(200, first) == first and _Site.answers == [304]))
        rows.append(("новая карта заменяет прежнюю", after(200, second) == second))
        rows.append(("сайт не отвечает - прежняя", after(503, b"") == second))
        rows.append(("адреса нет - прежняя", after(404, b"{}") == second))
        rows.append(("ответ оборвался - прежняя", after(200, first, short=True) == second))
        rows.append(("пришла не карта - прежняя", after(200, b"<html></html>") == second))
        rows.append(("чужой ключ - прежняя", after(200, first, key="other") == second))
        rows.append(("без ключа сайт не спрашивается", after(200, first, key="") == second and not _Site.answers))
        gamemap._FILE.write_bytes(second[:100])
        rows.append(("испорченная на диске скачана заново", after(200, first) == first))
        rows.append(("лишних файлов не осталось", [path.name for path in Path(folder).iterdir()] == ["game_map.jpg"]))
    server.shutdown()
    return verdict(rows)


if __name__ == "__main__":
    sys.exit(main())
