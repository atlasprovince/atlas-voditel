# ATLAS - Приложение водителя: журнал
"""
Журнал работы на компьютере водителя и файл о проблеме. В журнале нет ника, ключа и места машины, в
файле - журнал и последние снимки угла с мини-картой.
"""
from __future__ import annotations

import ctypes
import logging
import logging.handlers
import platform
import subprocess
import sys
import threading
import time
import zipfile
from collections import deque
from pathlib import Path

import cv2
import numpy as np

from driver.gamemap import FOLDER
from driver.version import VERSION

_FILE = FOLDER / "journal.txt"
_SIZE = 300_000

# Снимков в файле о проблеме и секунд между ними
_KEEP, _EVERY = 12, 5.0

_DESKTOP = 0x10

log = logging.getLogger("atlas")
_corners: deque[tuple[float, str, np.ndarray]] = deque(maxlen=_KEEP)


class _Plain(logging.Formatter):
    """Строка журнала без имени пользователя компьютера в путях."""

    def format(self, record: logging.LogRecord) -> str:
        return super().format(record).replace(str(Path.home()), "~")


def _desktop() -> Path:
    path = ctypes.create_unicode_buffer(260)
    ctypes.windll.shell32.SHGetFolderPathW(None, _DESKTOP, None, 0, path)
    return Path(path.value) if path.value else FOLDER


def begin() -> None:
    FOLDER.mkdir(parents=True, exist_ok=True)
    writer = logging.handlers.RotatingFileHandler(_FILE, maxBytes=_SIZE, backupCount=1, encoding="utf-8")
    writer.setFormatter(_Plain("%(asctime)s %(message)s", "%d.%m %H:%M:%S"))
    log.addHandler(writer)
    log.setLevel(logging.INFO)
    log.info("--- Запуск %s, Windows %s", VERSION, platform.version())
    sys.excepthook = lambda *error: log.error("Сбой", exc_info=error)
    threading.excepthook = lambda args: log.error(
        "Сбой в потоке", exc_info=(args.exc_type, args.exc_value, args.exc_traceback),
    )


def keep(corner: np.ndarray, state: str) -> None:
    """Запоминает снимок угла для файла о проблеме."""
    now = time.time()
    if not _corners or now - _corners[-1][0] >= _EVERY:
        _corners.append((now, state, corner))


def save_report() -> Path:
    """Собирает файл о проблеме на рабочий стол."""
    path = _desktop() / time.strftime("ATLAS Водитель - проблема %d.%m %H-%M.zip")
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as pack:
        for file in (_FILE, _FILE.with_name(_FILE.name + ".1")):
            if file.exists():
                pack.write(file, file.name)
        for at, state, corner in list(_corners):
            name = time.strftime("%H-%M-%S", time.localtime(at))
            pack.writestr(f"{name} {state}.jpg", cv2.imencode(".jpg", corner)[1].tobytes())
    return path


def reveal(path: Path) -> None:
    """Показывает файл в проводнике."""
    subprocess.Popen(f'explorer /select,"{path}"')
