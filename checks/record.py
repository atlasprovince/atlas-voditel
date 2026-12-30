# ATLAS - Проверки: поездка из записи
"""
Слежение по вырезкам из записи, два снимка в секунду. Запуск из папки проекта:
`python -m checks.record`. Ключ `--save путь` пишет путь машины в JSON.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import numpy as np

from checks.common import MAPS, WORK, load_roads, run_parts, verdict
from locator.atlas import to_atlas
from locator.gamemap import load_map, read_image
from locator.minimap import find_north, visible_mask
from locator.search import search_all
from locator.tracker import Tracker, clear_winner

FRAME_RATE = 60
# Секунды записи: на улице и на шоссе; до и после - помещение и стоянка
OUTDOORS, HIGHWAY = (62, 254), (76, 240)
# Меньше стольких единиц за секунду - стоит
MOVING = 2.0


def _frames() -> list:
    return sorted((WORK / "frames").glob("*.png"))


def _second(path) -> float:
    return int(path.stem) / FRAME_RATE


def _within(row, span: tuple[int, int]) -> bool:
    return span[0] <= row[0] <= span[1]


def _turns(rows: list[tuple]) -> list[float | None]:
    """На шоссе на ходу: на сколько стрелка расходится с направлением пути, градусы."""
    found = []
    for before, now, after in zip(rows, rows[1:], rows[2:]):
        if not (before[1] and now[1] and after[1]) or not _within(now, HIGHWAY):
            continue
        dx, dy = after[1].x - before[1].x, after[1].y - before[1].y
        if np.hypot(dx, dy) < MOVING:
            continue
        way = np.degrees(np.arctan2(dx, -dy))
        heading = now[1].heading
        found.append(None if heading is None else abs(float((heading - way + 180) % 360 - 180)))
    return found


# --- Прогоны ---

def track() -> list[tuple]:
    """Вся запись подряд, как в работе."""
    tracker = Tracker(load_map(MAPS / "game_winter.jpg"))
    rows = []
    for path in _frames():
        second = _second(path)
        rows.append((second, tracker.update(read_image(path), second)))
    return rows


def search_part(part: int, count: int) -> list[tuple]:
    """Каждый снимок отдельно, без памяти о прошлом: независимая сверка слежения."""
    game = load_map(MAPS / "game_winter.jpg")
    rows = []
    for path in _frames()[part::count]:
        image = read_image(path)
        for north in find_north(image)[:1]:
            mask = visible_mask(image, north.angle)
            winner = clear_winner(search_all(game, image, mask, north.angle))
            rows.append((_second(path), winner))
    return rows


def measure() -> tuple[list[float], list[float]]:
    """Время слежения и поиска по всей карте, когда компьютер больше ничем не занят."""
    game = load_map(MAPS / "game_winter.jpg")
    images = [read_image(path) for path in _frames()[160:480:16]]
    near, everywhere = [], []
    for image in images:
        tracker = Tracker(game)
        for second, times in ((0.0, everywhere), (0.1, near)):
            began = time.perf_counter()
            tracker.update(image, second)
            times.append(time.perf_counter() - began)
    return near, everywhere


# --- Итоги ---

def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--save")
    args = parser.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")

    with ThreadPoolExecutor(1) as side:
        searching = side.submit(run_parts, search_part, 12)
        rows = track()
        alone = dict(searching.result())
    near, searches = measure()

    outdoors = [row for row in rows if _within(row, OUTDOORS)]
    seen = [row for row in outdoors if row[1]]
    placed = [row for row in rows if row[1]]
    steps = [
        float(np.hypot(b[1].x - a[1].x, b[1].y - a[1].y))
        for a, b in zip(placed, placed[1:]) if b[0] - a[0] < 0.6
    ]
    roads = load_roads()
    offsets = [
        roads.distance(*to_atlas(row[1].x, row[1].y)) for row in placed if _within(row, HIGHWAY)
    ]
    both = [(row[1], alone[row[0]]) for row in placed if alone.get(row[0])]
    apart = [float(np.hypot(a.x - b.x, a.y - b.y)) for a, b in both]

    print(f"Снимков {len(rows)}, с местом {len(placed)}, на улице {len(seen)} из {len(outdoors)}")
    print("На улице без места:", *(row[0] for row in outdoors if not row[1]))
    print("Без места в остальной записи:", sum(not row[1] for row in rows if row not in outdoors))
    print(f"Мера слежения: наименьшая {min(row[1].score for row in placed):.2f}")
    print(f"Шаг: середина {np.median(steps):.2f}, наибольший {max(steps):.2f}")
    turns = _turns(rows)
    known = [turn for turn in turns if turn is not None]
    straight = sum(turn <= 15 for turn in known) / len(turns)
    print(f"Направление на ходу: прочитано {len(known)} из {len(turns)}, середина {np.median(known):.1f}, "
          f"95% {np.percentile(known, 95):.1f} градуса, до 15 градусов - {straight:.1%}")
    print(f"До дороги: середина {np.median(offsets):.2f}, 95% {np.percentile(offsets, 95):.2f}")
    print(f"Сверка: {len(both)} снимков, расхождение 95% {np.percentile(apart, 95):.2f}, "
          f"наибольшее {max(apart):.2f}")
    print(f"Время: снимок {np.median(near) * 1000:.0f} мс, вся карта {np.median(searches):.2f} с, "
          f"наибольшее {max(searches):.2f} с")

    if args.save:
        path = [(row[0], *to_atlas(row[1].x, row[1].y)) if row[1] else (row[0],) for row in rows]
        with open(args.save, "w", encoding="utf-8") as file:
            json.dump(path, file)

    return verdict([
        ("место не меньше чем в 358 снимках из 385", len(seen) >= 358),
        ("скачков больше 6 единиц нет", max(steps) <= 6),
        ("вся карта быстрее 0,5 с", max(searches) < 0.5),
        ("95% точек шоссе не дальше 3 единиц от дороги", np.percentile(offsets, 95) <= 3),
        ("направление сходится с путём до 15 градусов в 95% снимков", straight >= 0.95),
        ("слежение и поиск с нуля сходятся до 3 единиц", max(apart) <= 3),
    ])


if __name__ == "__main__":
    sys.exit(main())
