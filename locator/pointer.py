# ATLAS - Место по мини-карте: указатель
"""Где показать машину на карте ATLAS: место с мини-карты, выровненное по ходу и по дороге."""
from __future__ import annotations

from locator.atlas import to_atlas
from locator.motion import Motion
from locator.roads import RoadKeeper, Roads
from locator.tracker import Place


class Pointer:
    """Один на поездку: помнит прошлые места."""

    def __init__(self, roads: Roads) -> None:
        self._motion, self._keeper = Motion(), RoadKeeper(roads)

    @property
    def on_road(self) -> bool:
        return self._keeper.edge is not None

    def update(self, place: Place, second: float) -> tuple[float, float]:
        x, y = self._motion.update(*to_atlas(place.x, place.y), second)
        return self._keeper.update(x, y, place.heading, second)
