# ATLAS - Место по мини-карте: путь по дорогам
"""Кратчайший путь по дорогам карты от машины до линии маршрута."""
from __future__ import annotations

import heapq

import numpy as np

from locator.roads import Roads

# Узел дороги ближе этого к линии лежит на ней; единиц карты
_ON_LINE = 1.5


def gaps(points: np.ndarray, line: np.ndarray) -> np.ndarray:
    """Расстояние от каждой точки до ломаной."""
    starts, steps = line[:-1], np.diff(line, axis=0)
    way = points[:, None] - starts
    share = np.clip((way * steps).sum(2) / np.maximum((steps ** 2).sum(1), 1e-9), 0, 1)
    return np.hypot(*np.moveaxis(way - steps * share[..., None], 2, 0)).min(1)


class Ways:
    def __init__(self, roads: Roads) -> None:
        self._roads = roads
        self._lines, self._one_way = [], []
        for edge in range(len(roads.ends)):
            own = np.flatnonzero(roads.edge_of == edge)
            self._lines.append(np.vstack([roads.starts[own], roads.starts[own[-1]] + roads.steps[own[-1]]]))
            self._one_way.append(bool(roads.one_way[own[0]]))
        self._at: dict[int, list[tuple[int, int]]] = {}
        for edge, (start, end) in enumerate(roads.ends):
            self._at.setdefault(start, []).append((edge, end))
            if not self._one_way[edge]:
                self._at.setdefault(end, []).append((edge, start))

    def to_line(self, x: float, y: float, line: np.ndarray) -> np.ndarray | None:
        """Ломаная от места машины до ближайшей по дорогам точки `line`; дороги нет - `None`."""
        goals = set(np.flatnonzero(gaps(self._roads.nodes, line) < _ON_LINE).tolist())
        spot = min(self._roads.near(x, y, None), key=lambda item: item.cost, default=None)
        if spot is None or not goals:
            return None
        start, end = self._roads.ends[spot.edge]
        costs = {end: self._roads.road_lengths[spot.edge] - spot.along}
        if not self._one_way[spot.edge]:
            costs[start] = min(spot.along, costs.get(start, np.inf))
        before: dict[int, tuple[int, int]] = {}
        queue = [(cost, node) for node, cost in costs.items()]
        heapq.heapify(queue)
        while queue:
            cost, node = heapq.heappop(queue)
            if node in goals:
                return self._line(spot, node, before)
            if cost > costs[node]:
                continue
            for edge, other in self._at.get(node, ()):
                longer = cost + self._roads.road_lengths[edge]
                if longer < costs.get(other, np.inf):
                    costs[other] = longer
                    before[other] = (node, edge)
                    heapq.heappush(queue, (longer, other))
        return None

    def _line(self, spot, node: int, before: dict[int, tuple[int, int]]) -> np.ndarray:
        """Собирает ломаную от конца к началу."""
        parts = []
        while node in before:
            last, edge = before[node]
            line = self._lines[edge]
            parts.append(line if self._roads.ends[edge][1] == node else line[::-1])
            node = last
        here, line = np.array([(spot.x, spot.y)]), self._lines[spot.edge]
        passed = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(line, axis=0).T))])
        first = line[passed > spot.along] if self._roads.ends[spot.edge][1] == node else line[passed < spot.along][::-1]
        return np.vstack([here, first, *parts[::-1]])
