# ATLAS - Приложение водителя: карта и знаки
"""Карта ATLAS с дорогами - в `maps`, знаки - в `brand`."""
from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
_INSIDE = getattr(sys, "_MEIPASS", None)

ATLAS_MAP = "maps/atlas.svg"
ROADS = "maps/roads.json"
LOGO = "brand/logo.png"
BUS_LOGO = "brand/bus.png"
ICON = "brand/icon.ico"

ALL = (ATLAS_MAP, ROADS, LOGO, BUS_LOGO, ICON)


def find(name: str) -> Path:
    return (Path(_INSIDE) if _INSIDE else _ROOT) / name
