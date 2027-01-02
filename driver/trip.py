# ATLAS - Приложение водителя: рейс
"""
Где водитель на маршруте: пройденное, следующая остановка, сколько ехать и стоять, сход с маршрута и
путь назад. Отметки ставит водитель на сайте, время в пути - обычное, с сайта: участок между точками
отметки делится по расстоянию.
"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

import numpy as np

from locator.roads import Roads
from locator.ways import Ways

# Все расстояния - в единицах карты

# Дальше от маршрута и дольше этого - сошёл с него; единицы и секунды
_OFF, _OFF_FOR = 8.0, 10.0
# Насколько место на маршруте может отойти назад от самого дальнего
_BACK = 3.0
# Дальнее место маршрута при равном расстоянии хуже ближнего: цена единицы пути
_FAR = 0.1
# Остановка позади, если проехал дальше этого; приехал, если осталось меньше этого
_PASSED, _NEAR = 1.5, 6.0
# Постоял у остановки ближе первого и отъехал дальше второго - уехал с неё
_AT_STOP, _LEFT_STOP = 8.0, 20.0
# Путь назад считается заново не чаще; секунд
_AGAIN = 2.0
# Скорость, когда обычного времени нет; единиц в секунду
_SPEED = 4.0

_TURNS = ("end", "final")


@dataclass(frozen=True)
class Stop:
    """`point` - номер точки отметки, у остальных `None`; `along` - путь до неё от начала маршрута."""

    name: str
    role: str
    x: float
    y: float
    point: int | None
    along: float


class Route:
    """Маршрут рейса: остановки и линия по дорогам. Не меняется до конца рейса."""

    def __init__(self, data: dict) -> None:
        self.number = str(data["number"])
        self.start, self.end = str(data["from"]), str(data["to"])
        self.waits = [point.get("wait") for point in data["points"]]
        usual = list(data.get("usual") or [])
        self.usual = usual + [None] * (len(self.waits) - 1 - len(usual))
        legs = [np.array(leg, float).reshape(-1, 2) for leg in data["legs"]]
        self.line = np.vstack([legs[0], *(leg[1:] for leg in legs[1:])])
        self.passed = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(self.line, axis=0).T))])
        joints = np.cumsum([0, *(len(leg) - 1 for leg in legs)])
        self.stops = [
            Stop(str(stop["name"]), str(stop["role"]), float(stop["x"]), float(stop["y"]), stop.get("point"),
                 float(self.passed[joint]))
            for stop, joint in zip(data["stops"], joints, strict=True)
        ]
        self.points = [index for index, stop in enumerate(self.stops) if stop.point is not None]
        if len(self.points) != len(self.waits) or len(self.points) < 2:
            raise ValueError("Точки отметки не сходятся с остановками")

    def along(self, point: int) -> float:
        return self.stops[self.points[point]].along

    def cut(self, start: float, end: float) -> np.ndarray:
        """Кусок линии между двумя местами пути."""
        inside = self.line[(self.passed > start) & (self.passed < end)]
        return np.vstack([self.spot(start), inside, self.spot(end)])

    def spot(self, along: float) -> np.ndarray:
        return np.array([np.interp(along, self.passed, self.line[:, axis]) for axis in (0, 1)])

    def find(self, x: float, y: float, start: float, end: float, last: float) -> tuple[float, float]:
        """Место на куске линии: путь до него и расстояние от машины."""
        starts, steps = self.line[:-1], np.diff(self.line, axis=0)
        lengths = np.maximum(np.diff(self.passed), 1e-9)
        way = np.array((x, y)) - starts
        share = np.clip((way * steps).sum(1) / lengths ** 2, 0, 1)
        share = np.clip(share, (start - self.passed[:-1]) / lengths, (end - self.passed[:-1]) / lengths)
        along = self.passed[:-1] + share * lengths
        gap = np.hypot(*(way - steps * share[:, None]).T)
        cost = np.where((self.passed[1:] >= start) & (self.passed[:-1] <= end), gap, np.inf)
        best = int(np.argmin(cost + _FAR * np.maximum(along - last, 0)))
        return float(along[best]), float(gap[best])


@dataclass
class _Trip:
    """Рейс по последнему ответу сайта. Время - по часам `time.monotonic`."""

    id: str
    route: Route
    waiting: bool
    at: int
    started: float
    arrived: dict[int, float] = field(default_factory=dict)
    departed: dict[int, float] = field(default_factory=dict)


class Guide:
    """Ведёт по рейсу. `take` - ответы сайта, `move` - места машины, `view` - что показать."""

    def __init__(self) -> None:
        self._ways: Ways | None = None
        self._lock = threading.Lock()
        self._trip: _Trip | None = None
        self._day: dict | None = None
        self.clear()

    @property
    def have(self) -> str:
        """Рейс, маршрут которого уже есть."""
        trip = self._trip
        return trip.id if trip else ""

    def learn(self, roads: Roads) -> None:
        """Дороги для пути назад; без них он не показывается."""
        self._ways = Ways(roads)

    def clear(self) -> None:
        with self._lock:
            self._trip, self._day = None, None
            self._begin(0.0)

    def _begin(self, along: float) -> None:
        self._along = self._begun = self._farthest = along
        self._stood = self._left_stop = False
        self._off_since: float | None = None
        self._off = False
        self._way: np.ndarray | None = None
        self._way_at = 0.0

    # --- Что пришло ---

    def take(self, answer: dict, now: float | None = None) -> None:
        """Ответ `/app/trip`. Кривой ответ - `ValueError`, рейс остаётся прежним."""
        now = time.monotonic() if now is None else now
        data = answer.get("trip")
        with self._lock:
            self._day = answer.get("day")
            before = self._trip
            if not data:
                self._trip = None
                return
            try:
                same = before is not None and before.id == str(data["id"])
                if not same and not (data.get("route") or {}).get("legs"):
                    self._trip = None
                    return
                trip = _Trip(
                    str(data["id"]), before.route if same else Route(data["route"]), data["status"] == "waiting",
                    int(data["at"]), now - float(data["started"]),
                )
                for mark in data.get("marks") or []:
                    for name, marks in (("arrived", trip.arrived), ("departed", trip.departed)):
                        if mark.get(name) is not None:
                            marks[int(mark["index"])] = now - float(mark[name])
                if not 0 <= trip.at < len(trip.route.points):
                    raise ValueError("Точки с таким номером нет")
            except (KeyError, TypeError, IndexError, AttributeError) as error:
                raise ValueError(f"Рейс не разобрать: {error}") from error
            self._trip = trip
            if not same or (before.waiting, before.at) != (trip.waiting, trip.at):
                self._begin(trip.route.along(trip.at if trip.waiting else max(trip.at - 1, 0)))

    def move(self, x: float, y: float, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        with self._lock:
            trip = self._trip
            if not trip:
                return
            if trip.waiting:
                stop = trip.route.stops[trip.route.points[trip.at]]
                gap = float(np.hypot(x - stop.x, y - stop.y))
                self._stood = self._stood or gap <= _AT_STOP
                self._left_stop = self._stood and gap >= _LEFT_STOP
                return
            end = trip.route.along(trip.at)
            begin = max(self._farthest - _BACK, self._begun)
            along, gap = trip.route.find(x, y, begin, end, self._along)
            if gap <= _OFF:
                self._along, self._farthest = along, max(along, self._farthest)
                self._off_since, self._off, self._way = None, False, None
                return
            if self._off_since is None:
                self._off_since = now
            self._off = now - self._off_since >= _OFF_FOR
            if self._off and self._ways and now - self._way_at >= _AGAIN:
                ahead = trip.route.cut(self._along, end)
                self._way, self._way_at = self._ways.to_line(x, y, ahead), now

    # --- Что показать ---

    def route(self) -> dict | None:
        """Неизменное: линия и остановки."""
        trip = self._trip
        if not trip:
            return None
        route = trip.route
        return {
            "id": trip.id, "number": route.number, "from": route.start, "to": route.end,
            "round": any(stop.role == "end" for stop in route.stops),
            "line": route.line.round(1).tolist(), "passed": route.passed.round(1).tolist(),
            "stops": [
                {"name": stop.name, "role": stop.role, "x": stop.x, "y": stop.y, "along": round(stop.along, 1)}
                for stop in route.stops
            ],
        }

    def view(self, now: float | None = None) -> dict:
        """
        `kind`: `wait` - стоит, `go` - пора ехать, `left` - уехал, а отправление не отмечено, `ride` - едет, `near` -
        подъехал к точке отметки, `off` - сошёл с маршрута, `finish` - стоит на последней. Время - секунды, неизвестное - `None`.
        """
        now = time.monotonic() if now is None else now
        with self._lock:
            trip = self._trip
            if not trip:
                return {"day": self._day, "trip": None}
            route, stops = trip.route, trip.route.stops
            here = route.points[trip.at]
            left, back = self._left(trip, now), self._back(trip) if self._off else None
            if trip.waiting:
                kind = "wait" if left else "go"
                if trip.at == len(route.points) - 1:
                    kind = "finish"
                elif self._left_stop:
                    kind = "left"
                focus = here
            else:
                kind = "off" if self._off else "near" if stops[here].along - self._along <= _NEAR else "ride"
                focus = next(
                    index for index, stop in enumerate(stops)
                    if index == here or (stop.role != "pass" and stop.along > self._along - _PASSED
                                         and stop.along > route.along(max(trip.at - 1, 0)))
                )
            turns = [index for index, stop in enumerate(stops) if stop.role in _TURNS]
            last = next((index for index in turns if index > here - (not trip.waiting)), len(stops) - 1)
            first = max((index for index in turns if index < last), default=0)
            return {"day": self._day, "trip": {
                "id": trip.id, "kind": kind, "along": round(self._along, 1), "first": first, "focus": focus,
                "last": last, "eta": [self._eta(trip, stops[index].along, left + (back or 0)) for index in range(focus, len(stops))],
                "ridden": round(now - trip.started), "wait": left, "late": self._late(trip, now),
                "way": self._way.round(1).tolist() if self._off and self._way is not None else None,
                "back": back,
            }}

    @staticmethod
    def _left(trip: _Trip, now: float) -> int:
        """Сколько ещё стоять."""
        wait = trip.route.waits[trip.at]
        if not trip.waiting or not wait:
            return 0
        return max(round(wait * 60 - (now - trip.arrived.get(trip.at, now))), 0)

    def _eta(self, trip: _Trip, along: float, left: int) -> int | None:
        """Через сколько будет в этом месте пути, со стоянками по дороге; `left` - до этого стоять или возвращаться."""
        total, start = float(left), self._along
        for point in range(trip.at if trip.waiting else max(trip.at - 1, 0), len(trip.route.usual)):
            begin, end = trip.route.along(point), trip.route.along(point + 1)
            if along <= start:
                break
            if trip.route.usual[point] is None:
                return None
            total += trip.route.usual[point] * (min(along, end) - start) / max(end - begin, 1e-6)
            start = end
            if along > end:
                total += (trip.route.waits[point + 1] or 0) * 60
        return round(total)

    def _late(self, trip: _Trip, now: float) -> int | None:
        """На сколько секунд дольше обычного едет по этому участку."""
        point = trip.at - 1
        if trip.waiting or point not in trip.departed or trip.route.usual[point] is None:
            return None
        begin, end = trip.route.along(point), trip.route.along(trip.at)
        share = (self._along - begin) / max(end - begin, 1e-6)
        return round(now - trip.departed[point] - trip.route.usual[point] * share)

    def _back(self, trip: _Trip) -> int | None:
        """Сколько ехать до маршрута."""
        if self._way is None:
            return None
        usual, point = trip.route.usual, max(trip.at - 1, 0)
        length = trip.route.along(trip.at) - trip.route.along(point)
        speed = length / usual[point] if usual[point] and length else _SPEED
        return round(float(np.hypot(*np.diff(self._way, axis=0).T).sum()) / speed)
