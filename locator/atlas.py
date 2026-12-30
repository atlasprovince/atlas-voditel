# ATLAS - Место по мини-карте: карта ATLAS
"""
Перевод между картой игры и картой ATLAS. Карта ATLAS чуть выше игровой; поправка
снята по 326 участкам дорог, остаток - 0,3 единицы.
"""
from __future__ import annotations

_STRETCH = 1.00026
_SHIFT = 3.48


def to_atlas(x: float, y: float) -> tuple[float, float]:
    return x, (y - _SHIFT) / _STRETCH


def to_game(x: float, y: float) -> tuple[float, float]:
    return x, y * _STRETCH + _SHIFT
