# ATLAS - Проверки: ведение по рейсу
"""
Запуск из папки проекта: `python -m checks.trip`. Выдуманные рейсы по дорогам карты: машина едет по маршруту с
разбросом места, как в записи, на части рейсов съезжает с него и возвращается по показанному пути. Место на
маршруте не должно прыгать, а сход и возвращение - замечаться вовремя.
"""
from __future__ import annotations

import sys

import numpy as np

from checks.common import load_roads, verdict
from driver.trip import Guide
from locator.ways import Ways

RIDES = 40
STEP, SPEED = 0.25, 5.0
# Полоса и разброс места, единиц карты
LANE, NOISE = 1.4, 0.45
SHORTEST = 250.0
# Сход: на сколько единиц в сторону и на сколько секунд
AWAY, LONG = 20.0, 16.0
START = 1000.0


def _route(ways: Ways, nodes: np.ndarray, rng: np.random.Generator) -> dict | None:
    """Туда и обратно между двумя случайными перекрёстками, остановка посередине каждого конца."""
    a, b = nodes[rng.integers(len(nodes), size=2)]
    there = ways.to_line(*a, np.array([b, b + 0.01]))
    if there is None or np.hypot(*np.diff(there, axis=0).T).sum() < SHORTEST:
        return None
    middle = len(there) // 2
    if not 0 < middle < len(there) - 1:
        return None
    halves = [there[:middle + 1], there[middle:]]
    legs = [*halves, *(half[::-1] for half in reversed(halves))]
    roles, points = ("start", "required", "end", "required", "final"), (0, None, 1, None, 2)
    places = [leg[0] for leg in legs] + [legs[-1][-1]]
    length = float(np.hypot(*np.diff(there, axis=0).T).sum())
    return {
        "number": "0", "from": "А", "to": "Б",
        "points": [{"name": "А", "wait": 5}, {"name": "Б", "wait": 5}, {"name": "А", "wait": None}],
        "usual": [length / SPEED] * 2,
        "stops": [
            {"name": role, "role": role, "x": float(x), "y": float(y), "point": point}
            for role, point, (x, y) in zip(roles, points, places)
        ],
        "legs": [leg.ravel().tolist() for leg in legs],
    }


def _answer(route: dict, at: int, second: float) -> dict:
    marks = [{"index": at - 1, "arrived": second + 1, "departed": second}]
    return {"day": None, "trip": {
        "id": "1", "status": "traveling", "at": at, "started": second + 1, "marks": marks, "route": route,
    }}


def _forgotten(guide: Guide, data: dict) -> bool:
    """Подъехал к начальной, постоял, уехал без отметки - окно говорит об этом; ещё не подъехал - молчит."""
    answer = _answer(data, 1, 0.0)
    answer["trip"] |= {"status": "waiting", "at": 0, "marks": [{"index": 0, "arrived": 1.0, "departed": None}]}
    guide.clear()
    guide.take(answer, START)
    x, y = data["stops"][0]["x"], data["stops"][0]["y"]
    kinds = []
    for away in (60, 0, 10, 60):
        guide.move(x + away, y, START)
        kinds.append(guide.view(START)["trip"]["kind"])
    return kinds == ["wait", "wait", "wait", "left"]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    rng, roads = np.random.default_rng(1), load_roads()
    ways, guide = Ways(roads), Guide()
    guide.learn(roads)
    forgotten = True
    backs: list[float] = []
    errors, etas, false_off, noticed, returned, rides = [], [], 0, [], 0, 0
    while rides < RIDES:
        data = _route(ways, roads.nodes, rng)
        if data is None:
            continue
        rides += 1
        forgotten &= _forgotten(guide, data)
        guide.clear()
        now = START
        for at in (1, 2):
            guide.take(_answer(data, at, 0.0), now)
            shape = guide.route()
            line, passed = np.array(shape["line"]), np.array(shape["passed"])
            begin, end = (shape["stops"][index]["along"] for index in ((0, 2) if at == 1 else (2, 4)))
            for along in np.arange(begin, end, SPEED * STEP):
                now += STEP
                here = np.array([np.interp(along, passed, line[:, axis]) for axis in (0, 1)])
                ahead = np.array([np.interp(along + 1, passed, line[:, axis]) for axis in (0, 1)])
                side = np.array((here[1] - ahead[1], ahead[0] - here[0])) * LANE
                guide.move(*(here + side + rng.normal(0, NOISE, 2)), now)
                view = guide.view(now)["trip"]
                errors.append(abs(view["along"] - along))
                etas.append(abs(view["eta"][view["last"] - view["focus"]] - (end - along) / SPEED))
                if at == 1:
                    whole = view["eta"][-1] - view["eta"][view["last"] - view["focus"]]
                    backs.append(abs(whole - 300 - (shape["stops"][-1]["along"] - end) / SPEED))
                false_off += view["kind"] == "off"
            if at == 1:
                # Машина стоит в стороне, потом едет по показанному пути
                far = roads.nodes[np.argmin(np.abs(np.hypot(*(roads.nodes - here).T) - AWAY))]
                if roads.distance(*far) > 1 or np.hypot(*(line - far).T).min() < AWAY / 2:
                    continue
                for step in range(round(LONG / STEP)):
                    guide.move(*far, now + step * STEP)
                    if guide.view(now + step * STEP)["trip"]["kind"] == "off":
                        noticed.append(step * STEP)
                        way = guide.view(now + step * STEP)["trip"]["way"]
                        if way:
                            guide.move(*way[-1], now + LONG)
                            returned += guide.view(now + LONG)["trip"]["kind"] != "off"
                        break
                now += LONG
    far = float(np.mean(np.array(errors) > 6))
    print(f"Рейсов {rides}, мест {len(errors)}: ошибка места на маршруте 95% {np.percentile(errors, 95):.1f}, "
          f"наибольшая {max(errors):.1f}, дальше 6 единиц {far:.2%}; время до конечной 95% {np.percentile(etas, 95):.1f} с, ложных сходов {false_off}")
    print(f"Сходов {len(noticed)}, замечены за {min(noticed):.1f}-{max(noticed):.1f} с, вернулись {returned}")
    return verdict([
        ("Место на маршруте у 95% не дальше 3 единиц", np.percentile(errors, 95) <= 3),
        ("Дальше 6 единиц - не больше одного места из тысячи, дальше 30 - ни одного", far <= 0.001 and max(errors) <= 30),
        ("Ложных сходов нет", false_off == 0),
        ("Каждый сход замечен за 9-12 секунд", all(9 <= second <= 12 for second in noticed)),
        ("Время обратного конца - с учётом стоянки на конечной", max(backs) <= 2),
        ("Уехал без отметки отправления - замечено", forgotten),
        ("Путь назад приводит на маршрут", noticed and returned == len(noticed)),
    ])


if __name__ == "__main__":
    sys.exit(main())
