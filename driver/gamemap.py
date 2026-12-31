# ATLAS - Приложение водителя: карта игры
"""Карта игры скачивается с сайта игры при первом запуске и хранится на компьютере."""
from __future__ import annotations

import os
import urllib.request
from pathlib import Path

from locator.gamemap import GameMap, load_map

URL = "https://cdn-site.gtaprovince.tech/assets/img/maps.jpg"
FOLDER = Path(os.environ["LOCALAPPDATA"]) / "ATLAS Водитель"

_FILE = FOLDER / "game_map.jpg"
_TIMEOUT = 20
_LIMIT = 20_000_000


def _download() -> None:
    request = urllib.request.Request(URL, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(request, timeout=_TIMEOUT) as answer:
        data = answer.read(_LIMIT)
    FOLDER.mkdir(parents=True, exist_ok=True)
    draft = _FILE.with_suffix(".part")
    draft.write_bytes(data)
    draft.replace(_FILE)


def load_game_map() -> GameMap:
    """Готовая к поиску карта. Нет сети и карты - `OSError`."""
    if _FILE.exists():
        try:
            return load_map(_FILE)
        except ValueError:
            _FILE.unlink()
    _download()
    try:
        return load_map(_FILE)
    except ValueError as error:
        _FILE.unlink()
        raise OSError("С сайта игры пришла не карта") from error
