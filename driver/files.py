# ATLAS - Приложение водителя: карты и знак
"""
Карта ATLAS с дорогами - в `maps`, знак - в `brand`. Карта игры в код не входит: при разработке
она лежит в `work`.
"""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_INSIDE = getattr(sys, "_MEIPASS", None)

ATLAS_MAP = "maps/atlas.svg"
ROADS = "maps/roads.json"
GAME_MAP = "maps/game_winter.jpg"
LOGO = "brand/logo.png"
ICON = "brand/icon.ico"

ALL = (ATLAS_MAP, ROADS, GAME_MAP, LOGO, ICON)


def find(name: str) -> Path:
    if _INSIDE:
        return Path(_INSIDE) / name
    return (_ROOT / "work" if name == GAME_MAP else _ROOT) / name
