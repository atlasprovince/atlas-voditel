# ATLAS - Место по мини-карте: слежение
"""
Известное место ищется рядом с прежним, потерянное - по всей карте. Без уверенности места нет. Значок N
закрыт - север подбирается по карте вокруг прежнего.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from locator.gamemap import GameMap, Level
from locator.minimap import RADIUS, find_arrow, find_north, open_mask, visible_mask
from locator.search import Match, search_all, search_near

# Единиц карты в секунду: 90 км/ч - около 9
MAX_SPEED = 16.0
SLACK = 4.0
# Секунд, сколько прежнее место годится для поиска рядом
MEMORY = 3.0
# Поиск по всей карте - не чаще раза в столько секунд
SEARCH_PAUSE = 1.0

NEAR_SCORE = 0.45
# Ниже этого место проверяется по всей карте
NEAR_SURE = 0.62
SEARCH_SCORE = 0.5
# Сходство места, найденного без значка N
TURN_SCORE = 0.52
# Отрыв лучшего места карты от второго
SEARCH_LEAD = 0.1
# Дальше этого - уже другое место, единиц карты
APART = 8.0
# Наименьшая открытая часть мини-карты, доля круга
MIN_VISIBLE = 0.3

_NEAR_SCALES = (-0.16, -0.08, 0.0, 0.08, 0.16)

# Поворот мини-карты без значка N: запас, градусов в секунду, потолок; шаг грубый и точный
_TURN_SLACK, _TURN_SPEED, _TURN_MAX = 8.0, 120.0, 60.0
_TURN_STEP, _TURN_FINE = 4.0, 1.0


@dataclass(frozen=True)
class Place:
    """
    Место на карте игры. `heading` - куда смотрит машина: градусы от севера по
    часовой стрелке, `None` - стрелки игрока не видно.
    """

    x: float
    y: float
    heading: float | None
    scale: float
    score: float


def clear_winner(places: list[Match]) -> Match | None:
    """Лучшее место, если оно похоже само и явно лучше остальных."""
    if not places or places[0].score < SEARCH_SCORE:
        return None
    rival = places[1].score if len(places) > 1 else 0.0
    return places[0] if places[0].score - rival >= SEARCH_LEAD else None


def _enough(mask: np.ndarray) -> bool:
    """Открыто ли достаточно мини-карты."""
    return cv2.countNonZero(mask) >= MIN_VISIBLE * np.pi * RADIUS ** 2


class Tracker:
    """`sees_map` - видна ли мини-карта на последнем снимке."""

    def __init__(self, game: GameMap) -> None:
        self._game = game
        self._last: Match | None = None
        self._north = 0.0
        self._seen_at = -np.inf
        self._searched_at = -np.inf
        self.sees_map = False

    def update(self, image: np.ndarray, time: float) -> Place | None:
        """Место на снимке, сделанном в секунду `time`, или `None`."""
        norths = find_north(image)
        views = self._views(image, [north.angle for north in norths])
        fresh = self._last is not None and time - self._seen_at <= MEMORY
        found = self._near(image, views, time) if fresh and views else None
        if fresh and not (norths and norths[0].sure) and (not found or found[1].score < NEAR_SURE):
            turned = self._turned(image, time)
            if turned and (not found or turned[1].score > found[1].score):
                found = turned
        self.sees_map = bool(views or found)
        if not self.sees_map:
            return None

        doubtful = not found or found[1].score < NEAR_SURE
        if doubtful and views and time - self._searched_at >= SEARCH_PAUSE:
            self._searched_at = time
            found = self._everywhere(image, views, found)
            if not found:
                self._last = None
        if not found:
            return None

        north, match = found
        self._last, self._seen_at, self._north = match, time, north
        arrow = find_arrow(image)
        heading = None if arrow is None else (arrow - north) % 360
        return Place(match.x, match.y, heading, match.scale, match.score)

    @staticmethod
    def _views(image: np.ndarray, norths: list[float]) -> list[tuple[float, np.ndarray]]:
        """Повороты, при которых открыто достаточно карты, и её открытая часть."""
        views = [(north, visible_mask(image, north)) for north in norths]
        return [view for view in views if _enough(view[1])]

    def _turned(self, image: np.ndarray, time: float) -> tuple[float, Match] | None:
        """Место, когда севера не видно: лучший поворот вокруг прежнего. Без стрелки игрока мини-карты нет."""
        if find_arrow(image) is None:
            return None
        passed = time - self._seen_at
        reach = min(_TURN_SLACK + _TURN_SPEED * passed, _TURN_MAX)
        radius = SLACK + MAX_SPEED * passed
        mask = open_mask(image)
        if not _enough(mask):
            return None

        def look(level: Level, norths: np.ndarray, near: Match, around: float) -> tuple[float, Match] | None:
            best = None
            for north in norths:
                match = search_near(level, image, mask, north, near, around, [near.scale])
                if match and (not best or match.score > best[1].score):
                    best = (float(north) % 360, match)
            return best

        steps = round(reach / _TURN_STEP)
        rough = look(self._game.coarse, self._north + np.arange(-steps, steps + 1) * _TURN_STEP, self._last, radius)
        if not rough:
            return None
        steps = round(_TURN_STEP / _TURN_FINE)
        exact = look(self._game.fine, rough[0] + np.arange(-steps, steps + 1) * _TURN_FINE, rough[1], 3)
        return exact if exact and exact[1].score >= TURN_SCORE else None

    def _near(self, image: np.ndarray, views: list, time: float) -> tuple[float, Match] | None:
        last = self._last
        radius = SLACK + MAX_SPEED * (time - self._seen_at)
        scales = [last.scale + step for step in _NEAR_SCALES]
        best = None
        for north, mask in views:
            match = search_near(self._game.fine, image, mask, north, last, radius, scales)
            if match and match.score >= NEAR_SCORE and (not best or match.score > best[1].score):
                best = (north, match)
        return best

    def _everywhere(
        self, image: np.ndarray, views: list, near: tuple[float, Match] | None,
    ) -> tuple[float, Match] | None:
        """Место, явно лучшее на всей карте. Явного нет - `near`, если лучше него ничего нет."""
        for north, mask in views:
            places = search_all(self._game, image, mask, north)
            winner = clear_winner(places)
            if winner:
                return north, winner
            first = places[0]
            if near and first.score > near[1].score and first.distance(near[1]) > APART:
                near = None
        return near
