# ATLAS - Место по мини-карте: дорога под машиной
"""
Если машина едет по дороге, указатель стоит на её середине, если нет - на месте машины.

На каждом снимке сравниваются версии: машина на одной из ближайших дорог или вне дорог. Цена
версии - расстояние до дороги, поворот поперёк неё и смена версии. Цены складываются от снимка к
снимку, показывается самая дешёвая версия.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np

# Все расстояния - в единицах карты; ширина шоссе - около 6

# Дороги дальше этого не рассматриваются
REACH = 7.0
# Обычный разброс места поперёк дороги
SPREAD = 1.8
# Поворот поперёк дороги: разброс, градусы; потолок цены; расстояние от середины, ближе которого он не
# говорит о съезде
TURN, TURN_LIMIT, HALF_WIDTH = 20.0, 3.0, 3.0

# Цена версии «вне дорог»; подобрана по `checks.roads`
OFF_ROAD = 2.2
# Цена съезда или возврата; цена перехода на дорогу, которая с этой не соединяется
LEAVE, JUMP = 1.5, 5.0
# Расхождение пути по дороге с путём по прямой на единицу цены
STRAY = 1.5
# Потолок накопленной цены
LIMIT = 8.0

# Секунд без места, после которых расчёт заново
MEMORY = 2.0
# Секунд, за которые указатель плавно переходит на дорогу и с неё
GLIDE = 0.75

_ONE_WAY = 1
_OFF = -1


@dataclass(frozen=True)
class Spot:
    """
    Ближайшая точка одной дороги; `along` - сколько до неё от начала дороги, `slack` - часть цены за
    поворот, которая не говорит о съезде.
    """

    edge: int
    x: float
    y: float
    along: float
    cost: float
    slack: float


class Roads:
    """Дороги карты ATLAS. Каждая - ломаная, хранится отрезками; `edge_of` - чей отрезок."""

    def __init__(self, path: Path) -> None:
        data = json.loads(path.read_text(encoding="utf-8"))
        edges = data["edges"]
        self.nodes = np.array(data["nodes"], float)
        lines = [np.array(edge[4], float).reshape(-1, 2) for edge in edges]
        self.starts = np.concatenate([line[:-1] for line in lines])
        self.steps = np.concatenate([np.diff(line, axis=0) for line in lines])
        self.lengths = np.maximum(np.hypot(*self.steps.T), 1e-6)
        counts = [len(line) - 1 for line in lines]
        self.edge_of = np.repeat(np.arange(len(lines)), counts)
        before = np.cumsum(self.lengths) - self.lengths
        first = np.concatenate([[0], np.cumsum(counts)[:-1]])
        self._before = before - np.repeat(before[first], counts)
        self._angle = np.degrees(np.arctan2(self.steps[:, 0], -self.steps[:, 1]))
        self.one_way = np.array([edge[2] == _ONE_WAY for edge in edges])[self.edge_of]
        self.ends = [(edge[0], edge[1]) for edge in edges]
        self.road_lengths = [float(self.lengths[self.edge_of == index].sum()) for index in range(len(edges))]

    def distance(self, x: float, y: float) -> float:
        """До середины ближайшей дороги."""
        return float(self._project(x, y)[2].min())

    def _project(self, x: float, y: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Ближайшая точка каждого отрезка: доля его длины, сама точка и расстояние до неё."""
        way = np.array((x, y)) - self.starts
        share = np.clip((way * self.steps).sum(1) / self.lengths ** 2, 0, 1)
        point = self.starts + self.steps * share[:, None]
        return share, point, np.hypot(x - point[:, 0], y - point[:, 1])

    def near(self, x: float, y: float, heading: float | None) -> list[Spot]:
        """Дороги рядом, у каждой - самая дешёвая точка."""
        share, point, gap = self._project(x, y)
        spots: dict[int, Spot] = {}
        for index in np.flatnonzero(gap < REACH):
            cost, slack = (gap[index] / SPREAD) ** 2 / 2, 0.0
            if heading is not None:
                apart = abs((heading - self._angle[index] + 180) % 360 - 180)
                if not self.one_way[index]:
                    apart = min(apart, 180 - apart)
                turned = min((apart / TURN) ** 2 / 2, TURN_LIMIT)
                cost += turned
                slack = turned * (1 - min(gap[index] / HALF_WIDTH, 1))
            edge = int(self.edge_of[index])
            if edge not in spots or cost < spots[edge].cost:
                along = self._before[index] + share[index] * self.lengths[index]
                spots[edge] = Spot(edge, *map(float, point[index]), float(along), float(cost), float(slack))
        return list(spots.values())

    def between(self, a: Spot, b: Spot) -> float | None:
        """Путь по дорогам между точками одной дороги или двух соседних; иначе - `None`."""
        if a.edge == b.edge:
            return abs(a.along - b.along)
        ways = [
            (a.along if end == 0 else self.road_lengths[a.edge] - a.along)
            + (b.along if other == 0 else self.road_lengths[b.edge] - b.along)
            for end in (0, 1) for other in (0, 1)
            if self.ends[a.edge][end] == self.ends[b.edge][other]
        ]
        return min(ways, default=None)


class RoadKeeper:
    """Держит указатель на дороге от снимка к снимку."""

    def __init__(self, roads: Roads) -> None:
        self._roads = roads
        self._costs: dict[int, tuple[Spot | None, float]] = {}
        self._last = (0.0, 0.0, 0.0)
        self._share = 0.0
        self.edge: int | None = None

    def update(self, x: float, y: float, heading: float | None, second: float) -> tuple[float, float]:
        """Где показать машину, которая видна в (x, y)."""
        spots = self._roads.near(x, y, heading)
        fresh = not self._costs or not 0 <= second - self._last[2] <= MEMORY
        moved = float(np.hypot(x - self._last[0], y - self._last[1]))
        costs: dict[int, tuple[Spot | None, float]] = {}
        nearest = min(spots, key=lambda item: item.cost - item.slack, default=None)
        off_road = OFF_ROAD + (nearest.slack if nearest else 0.0)
        for spot in [*spots, None]:
            own = spot.cost if spot else off_road
            past = 0.0
            if not fresh:
                past = min(cost + self._change(old, spot, moved) for old, cost in self._costs.values())
            costs[spot.edge if spot else _OFF] = (spot, past + own)
        least = min(cost for _, cost in costs.values())
        self._costs = {key: (spot, min(cost - least, LIMIT)) for key, (spot, cost) in costs.items()}

        best = min(costs.values(), key=lambda pair: pair[1])[0]
        self.edge = best.edge if best else None
        change = 1.0 if fresh else (second - self._last[2]) / GLIDE
        self._share = min(max(self._share + (change if best else -change), 0.0), 1.0)
        self._last = (x, y, second)
        # После съезда - плавно от ближайшей точки дороги к месту машины
        spot = best or min(spots, key=lambda item: item.cost, default=None)
        if not spot:
            self._share = 0.0
            return x, y
        return x + (spot.x - x) * self._share, y + (spot.y - y) * self._share

    def _change(self, old: Spot | None, new: Spot | None, moved: float) -> float:
        """Цена перехода от прежней версии к новой."""
        if old is None or new is None:
            return 0.0 if old is new else LEAVE
        way = self._roads.between(old, new)
        return JUMP if way is None else min(abs(way - moved) / STRAY, JUMP)
