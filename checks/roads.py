# ATLAS - Проверки: дорога под машиной
"""
Запуск из папки проекта: `python -m checks.roads`. Нарисованные поездки по дорогам карты: машина
едет своей полосой, место гуляет как в записи, потом она съезжает под разными углами или
поворачивает на другую улицу. Указатель должен держаться дороги, пока машина едет по ней, и
отпускать её вовремя.
"""
from __future__ import annotations

import sys

import numpy as np

from checks.common import load_roads, verdict
from locator.motion import Motion
from locator.roads import RoadKeeper, Roads

# Секунд между снимками, как в программе
STEP = 0.25
RIDES = 150
ANGLES = (20, 35, 60, 90)
SPEEDS = (3.0, 8.0)
# Полоса и разброс места, как в записи; разброс стрелки, градусы
LANE, NOISE, ARROW = 1.4, 0.45, 3.0
# Прямая до съезда и расстояние от дороги, на котором поездка кончается, единиц карты
BEFORE, AFTER = 30.0, 14.0
# Поворот на перекрёстке: сколько едет по каждой улице и насколько срезает угол, единиц
STREET, CUT = 14.0, 4.0
TURNS = 400
# Проезд прямо мимо ответвления: поворот самой улицы не больше стольких градусов
STRAIGHT = 25.0
FORKS = 600


def _heading(way: np.ndarray) -> float:
    return float(np.degrees(np.arctan2(way[0], -way[1])))


def _straights(roads: Roads, rng: np.random.Generator):
    """Прямые дороги, рядом с которыми с этой стороны других нет: съезд виден сам по себе."""
    while True:
        index = rng.integers(len(roads.starts))
        if roads.lengths[index] < BEFORE:
            continue
        way = roads.steps[index] / roads.lengths[index]
        end = roads.starts[index] + way * BEFORE
        yield roads.starts[index], way, end


def ride(roads: Roads, start, way, side: int, angle: float, speed: float, rng):
    """Снимки поездки: место, стрелка, съехала ли и насколько далеко от середины дороги."""
    across = np.array((-way[1], way[0])) * side
    turn = np.radians(angle)
    away = way * np.cos(turn) + across * np.sin(turn)
    drift = np.zeros(2)
    ride_time = (BEFORE + AFTER / np.sin(turn)) / speed
    for second in np.arange(0, ride_time, STEP):
        gone = second * speed
        left = gone > BEFORE
        true = start + way * min(gone, BEFORE) + across * LANE + away * max(gone - BEFORE, 0)
        drift = drift * 0.6 + rng.normal(0, NOISE * 0.8, 2)
        seen = true + drift
        course = _heading(away if left else way) + rng.normal(0, ARROW)
        far = LANE + max(gone - BEFORE, 0) * np.sin(turn)
        yield float(second), seen, course, left, far


def _crossings(roads: Roads):
    """Пары прямых улиц с общим перекрёстком, поворот между ними - от 50 до 130 градусов."""
    ways: dict[int, list[np.ndarray]] = {}
    for index, start in enumerate(roads.starts):
        edge = roads.edge_of[index]
        way = roads.steps[index] / roads.lengths[index]
        if roads.lengths[index] >= STREET and not roads.one_way[index]:
            for end, point, out in zip(roads.ends[edge], (start, start + roads.steps[index]), (way, -way)):
                if np.hypot(*(roads.nodes[end] - point)) < 0.1:
                    ways.setdefault(end, []).append(out)
    for node, outs in ways.items():
        for a in outs:
            for b in outs:
                if a is not b and abs(float(a @ b)) < 0.64:
                    yield roads.nodes[node], a, b


def turn_ride(node, a, b, speed: float, rng):
    """Подъезжает по улице `a`, срезает угол по кривой и уходит по `b`."""
    points = [node + a * far for far in np.linspace(STREET, CUT, 20)]
    points += [node + a * CUT * (1 - t) ** 2 + b * CUT * t ** 2 for t in np.linspace(0, 1, 20)[1:]]
    points += [node + b * far for far in np.linspace(CUT, STREET, 20)[1:]]
    line = np.array(points)
    passed = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(line, axis=0).T))])
    drift = np.zeros(2)
    for gone in np.arange(0, passed[-1], speed * STEP):
        x, y = (np.interp(gone, passed, line[:, axis]) for axis in (0, 1))
        ahead = np.array([np.interp(gone + 0.3, passed, line[:, axis]) for axis in (0, 1)])
        behind = np.array([np.interp(gone - 0.3, passed, line[:, axis]) for axis in (0, 1)])
        drift = drift * 0.6 + rng.normal(0, NOISE * 0.8, 2)
        yield gone / speed, np.array((x, y)) + drift, _heading(ahead - behind) + rng.normal(0, ARROW)


def _line(roads: Roads, edge: int, start: int) -> np.ndarray:
    """Дорога ломаной от узла `start`."""
    own = np.flatnonzero(roads.edge_of == edge)
    line = np.vstack([roads.starts[own], roads.starts[own[-1]] + roads.steps[own[-1]]])
    return line if roads.ends[edge][0] == start else line[::-1]


def _forks(roads: Roads) -> list[np.ndarray]:
    """Пути через узлы, где от улицы отходит ещё хотя бы одна дорога, а сама она идёт почти прямо."""
    one_way = {int(edge) for edge in roads.edge_of[roads.one_way]}
    at: dict[int, list[int]] = {}
    for edge, ends in enumerate(roads.ends):
        for end in set(ends):
            at.setdefault(end, []).append(edge)
    paths = []
    for node, edges in at.items():
        lines = {edge: _line(roads, edge, node) for edge in edges if len(set(roads.ends[edge])) == 2}
        for came in lines:
            for went in lines:
                against = (came in one_way and roads.ends[came][1] != node) or (went in one_way and roads.ends[went][0] != node)
                if came == went or len(edges) < 3 or against:
                    continue
                before, after = lines[came], lines[went]
                turn = (_heading(after[1] - after[0]) - _heading(before[0] - before[1]) + 180) % 360 - 180
                if abs(turn) <= STRAIGHT and min(roads.road_lengths[came], roads.road_lengths[went]) >= STREET / 2:
                    paths.append(np.vstack([before[::-1], after[1:]]))
    return paths


def _apart(line: np.ndarray, point: np.ndarray) -> float:
    """Расстояние от точки до ломаной."""
    steps = np.diff(line, axis=0)
    share = np.clip(((point - line[:-1]) * steps).sum(1) / np.maximum((steps ** 2).sum(1), 1e-9), 0, 1)
    return float(np.hypot(*(point - line[:-1] - steps * share[:, None]).T).min())


def fork_ride(line: np.ndarray, speed: float, rng):
    """Едет по ломаной правой полосой."""
    passed = np.concatenate([[0], np.cumsum(np.hypot(*np.diff(line, axis=0).T))])
    drift = np.zeros(2)
    for gone in np.arange(0, passed[-1], speed * STEP):
        here, ahead, behind = (
            np.array([np.interp(gone + step, passed, line[:, axis]) for axis in (0, 1)]) for step in (0, 0.5, -0.5)
        )
        way = (ahead - behind) / max(np.hypot(*(ahead - behind)), 1e-9)
        drift = drift * 0.6 + rng.normal(0, NOISE * 0.8, 2)
        seen = here + np.array((-way[1], way[0])) * LANE + drift
        yield gone / speed, seen, _heading(way) + rng.normal(0, ARROW)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    roads, rng = load_roads(), np.random.default_rng(7)
    kept, aside, worst = [], [], {}
    for angle in ANGLES:
        for speed in SPEEDS:
            released, rides = [], 0
            for start, way, end in _straights(roads, rng):
                side = int(rng.choice((-1, 1)))
                across = np.array((-way[1], way[0])) * side
                clear = all(
                    np.hypot(*(end + way * along + across * far - (spot.x, spot.y))) >= far - 0.5
                    for far in (6.0, 10.0, 14.0) for along in (0.0, far / np.tan(np.radians(angle)))
                    for spot in roads.near(*(end + way * along + across * far), None)
                )
                if not clear:
                    continue
                keeper, motion, free = RoadKeeper(roads), Motion(), None
                for second, seen, course, left, far in ride(roads, start, way, side, angle, speed, rng):
                    shown = np.array(keeper.update(*motion.update(*seen, second), course, second))
                    if not left:
                        kept.append(keeper.edge is not None)
                        if second > 1:
                            aside.append(abs(float((shown - start) @ across)))
                    elif free is None and keeper.edge is None:
                        free = far
                released.append(AFTER if free is None else free)
                rides += 1
                if rides == RIDES:
                    break
            worst[angle, speed] = np.percentile(released, 95)
            print(f"Съезд {angle:2} градусов, {speed:g} ед./с: отпустил в {np.median(released):.1f} единицы от "
                  f"середины, 95% - до {worst[angle, speed]:.1f}")
    corners = list(_crossings(roads))
    turned, arrived = [], []
    for index in rng.choice(len(corners), TURNS):
        node, a, b = corners[index]
        keeper, motion = RoadKeeper(roads), Motion()
        for second, seen, course in turn_ride(node, a, b, float(rng.choice(SPEEDS)), rng):
            shown = np.array(keeper.update(*motion.update(*seen, second), course, second))
            turned.append(keeper.edge is not None)
        arrived.append(abs(float((shown - node) @ np.array((-b[1], b[0])))) < 0.5)
    print(f"Повороты: на дороге {np.mean(turned):.2%} снимков, на нужную улицу вышел в {np.mean(arrived):.1%}")
    forks = _forks(roads)
    strayed = []
    for index in rng.choice(len(forks), FORKS):
        keeper, motion = RoadKeeper(roads), Motion()
        for second, seen, course in fork_ride(forks[index], float(rng.choice(SPEEDS)), rng):
            shown = np.array(keeper.update(*motion.update(*seen, second), course, second))
            strayed.append(_apart(forks[index], shown) > 0.7)
    print(f"Развилки ({len(forks)} путей): мимо ответвлений - не на своей дороге {np.mean(strayed):.2%} снимков")
    print(f"По дороге: на ней {np.mean(kept):.2%} снимков, от середины 95% {np.percentile(aside, 95):.2f}")
    return verdict([
        ("машина на дороге - указатель на ней в 99,5% снимков", np.mean(kept) >= 0.995),
        ("на дороге - точно посередине", np.percentile(aside, 95) <= 0.1),
        ("на поворотах - на дороге в 97% снимков", np.mean(turned) >= 0.97),
        ("после поворота - на нужной улице в 98%", np.mean(arrived) >= 0.98),
        ("мимо развилки - на своей дороге в 99% снимков", np.mean(strayed) <= 0.01),
        ("съехала - отпускает не дальше 6 единиц от середины", max(worst.values()) <= 6),
    ])


if __name__ == "__main__":
    sys.exit(main())
