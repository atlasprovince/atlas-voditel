# ATLAS - Приложение водителя: карта игры
"""Карту игры отдаёт сайт автобусов, она хранится на компьютере. Сменилась на сайте - скачивается заново."""
from __future__ import annotations

from driver import site
from driver.files import FOLDER
from driver.journal import log
from locator.gamemap import GameMap, load_map

_FILE = FOLDER / "game_map.jpg"


def _refresh(key: str) -> None:
    """Новая карта с сайта. Сайт не ответил или прислал не карту - остаётся прежняя."""
    try:
        data = site.game_map(key, _FILE.read_bytes() if _FILE.exists() else b"")
    except (site.Offline, site.KeyRejected, site.NotListed) as error:
        log.warning("Карта игры не проверена: %s %s", type(error).__name__, error)
        return
    if data is None:
        return
    FOLDER.mkdir(parents=True, exist_ok=True)
    draft = _FILE.with_suffix(".part")
    draft.write_bytes(data)
    try:
        load_map(draft)
    except ValueError:
        log.warning("С сайта пришла не карта, байт: %s", len(data))
        draft.unlink()
        return
    draft.replace(_FILE)
    log.info("Карта игры обновлена")


def load_game_map(key: str) -> GameMap:
    """Готовая к поиску карта; без ключа - та, что уже скачана. Нет никакой - `OSError`."""
    if key:
        _refresh(key)
    try:
        return load_map(_FILE)
    except ValueError as error:
        _FILE.unlink()
        raise OSError("Карта игры испорчена") from error
