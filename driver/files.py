# ATLAS - Приложение водителя: файлы
"""Знаки - в `brand`, своё на компьютере водителя - в `FOLDER`."""
from __future__ import annotations

import os
import sys
from pathlib import Path

FOLDER = Path(os.environ["LOCALAPPDATA"]) / "ATLAS Водитель"

_ROOT = Path(__file__).resolve().parent.parent
_INSIDE = getattr(sys, "_MEIPASS", None)

LOGO = "brand/logo.png"
BUS_LOGO = "brand/bus.png"
ICON = "brand/icon.ico"

ALL = (LOGO, BUS_LOGO, ICON)


def find(name: str) -> Path:
    return (Path(_INSIDE) if _INSIDE else _ROOT) / name
