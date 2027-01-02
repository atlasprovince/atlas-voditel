# ATLAS - Приложение водителя: карты
"""
Карту игры для поиска места и карту ATLAS с дорогами отдаёт сайт автобусов, они хранятся на компьютере.
Сменилась на сайте - скачивается заново.
"""
from __future__ import annotations

import json
import xml.etree.ElementTree as ElementTree
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from driver import site
from driver.files import FOLDER
from driver.journal import log
from locator.gamemap import GameMap, load_map
from locator.roads import Roads

GAME, ATLAS = "game_map.jpg", "atlas.json"

# Из чего может состоять рисунок карты: страница окна вставляет его к себе
_SHAPES = {f"{{http://www.w3.org/2000/svg}}{name}" for name in ("svg", "g", "path", "polygon", "rect")}


@dataclass(frozen=True)
class Atlas:
    """Карта ATLAS: рисунок для окна и дороги."""

    picture: str
    roads: Roads


def _read_atlas(path: Path) -> Atlas:
    """Не карта - `ValueError`."""
    try:
        data = json.loads(path.read_bytes())
        picture = str(data["map"])
        shapes = list(ElementTree.fromstring(picture).iter())
        if any(shape.tag not in _SHAPES or any(name.startswith("on") for name in shape.keys()) for shape in shapes):
            raise ValueError("В рисунке лишнее")
        return Atlas(picture, Roads(data["roads"]))
    except (KeyError, TypeError, IndexError, ElementTree.ParseError) as error:
        raise ValueError(f"Не карта: {path}") from error


def _refresh(key: str, name: str, address: str, read: Callable[[Path], object]) -> bool:
    """Новая карта с сайта. Сайт не ответил или прислал не карту - остаётся прежняя, ответ - `False`."""
    path = FOLDER / name
    try:
        data = site.load_map(key, address, path.read_bytes() if path.exists() else b"")
    except (site.Offline, site.KeyRejected, site.NotListed) as error:
        log.warning("Карта %s не проверена: %s %s", name, type(error).__name__, error)
        return False
    if data is None:
        return False
    FOLDER.mkdir(parents=True, exist_ok=True)
    draft = path.with_suffix(".part")
    draft.write_bytes(data)
    try:
        read(draft)
    except ValueError:
        log.warning("Вместо карты %s пришло другое, байт: %s", name, len(data))
        draft.unlink()
        return False
    draft.replace(path)
    log.info("Карта %s обновлена", name)
    return True


def load_game_map(key: str) -> GameMap:
    """Готовая к поиску карта; без ключа - та, что уже скачана. Нет никакой - `OSError`."""
    if key:
        _refresh(key, GAME, "/app/map", load_map)
    path = FOLDER / GAME
    try:
        return load_map(path)
    except ValueError as error:
        path.unlink()
        raise OSError("Карта игры испорчена") from error


def load_atlas() -> Atlas | None:
    """Карта ATLAS, что уже скачана."""
    path = FOLDER / ATLAS
    try:
        return _read_atlas(path)
    except ValueError:
        path.unlink()
    except OSError:
        pass
    return None


def refresh_atlas(key: str) -> bool:
    """Спрашивает карту ATLAS у сайта; ответ - есть ли новая."""
    return _refresh(key, ATLAS, "/app/atlas", _read_atlas)
