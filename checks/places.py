# ATLAS - Проверки: места по всей карте
"""
Мини-карты, нарисованные в случайных точках дорог: из зимней карты, а поиск - по
летней. Со значками, шумом и ошибкой севера. Показывает, где место спутать легко,
и не принимает ли программа чужое место за своё. Запуск из папки проекта:
`python -m checks.places [точек]`.
"""
from __future__ import annotations

import sys

import cv2
import numpy as np

from checks.common import GAME_MAP, MAPS, load_roads, random_point, run_parts, verdict
from locator.gamemap import SIZE, load_map, read_image
from locator.minimap import (
    ARROW_CENTER, CENTER, HEIGHT, NORTH_RADIUS, NORTH_RING, RADIUS, WIDTH, draw_arrow, find_arrow,
)
from locator.search import VIEW_RADIUS, Match
from locator.tracker import NEAR_SURE, Tracker

PARTS = 12
# Доля чужих мест, которую принимаем; на малом числе точек - с поправкой на случайность, 95%
WRONG_SHARE = 0.005
# Дальше этого от настоящего места - ошибка, единиц карты
WRONG = 4
# Улица Победы вдоль нового квартала, на старых картах игры его нет
QUARTER = ((921, 105), (932, 93), (952, 81))


# --- Рисунок мини-карты ---

def draw(
    source: np.ndarray, x: float, y: float, north: float, scale: float, arrow: float, rng,
) -> np.ndarray:
    pixels = source.shape[0] / SIZE
    zoom = RADIUS / (VIEW_RADIUS * scale) / pixels
    turn = cv2.getRotationMatrix2D((x * pixels, y * pixels), -north, zoom)
    turn[:, 2] += np.array(CENTER) - (x * pixels, y * pixels)
    image = cv2.warpAffine(source, turn, (WIDTH, HEIGHT), flags=cv2.INTER_AREA)

    # Тусклые цвета и тень к краю, как в игре
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(np.float32) * 0.5 + 50
    rows, columns = np.mgrid[:HEIGHT, :WIDTH]
    away = np.hypot(columns - CENTER[0], rows - CENTER[1])
    gray *= np.where(away > 110, 1 - (away - 110) / 140, 1)
    gray[away > RADIUS] = 110
    gray += rng.normal(0, 3, gray.shape)
    image = cv2.merge([np.clip(gray, 0, 255).astype(np.uint8)] * 3)

    for _ in range(rng.integers(1, 7)):
        at = tuple(int(value) for value in rng.uniform(-125, 125, 2) + CENTER)
        cv2.circle(image, at, 26, (130, 170, 40), -1, cv2.LINE_AA)
        cv2.circle(image, at, 10, (255, 255, 255), -1, cv2.LINE_AA)

    white = draw_arrow(ARROW_CENTER, arrow, (WIDTH, HEIGHT))
    cv2.circle(white, (round(ARROW_CENTER[0]), round(ARROW_CENTER[1])), 5, 255, -1, cv2.LINE_AA)
    image = np.maximum(image, white[:, :, None])

    angle = np.radians(north + rng.normal(0, 0.7))
    left = round(CENTER[0] + NORTH_RING * np.sin(angle)) - 28
    top = round(CENTER[1] - NORTH_RING * np.cos(angle)) - 28
    icon = np.zeros((57, 57), np.uint8)
    letter = np.array([(12, 45), (12, 11), (20, 11), (36, 33), (36, 11), (44, 11),
                       (44, 45), (36, 45), (20, 21), (20, 45)], np.int32)
    cv2.fillPoly(icon, [letter], 255, cv2.LINE_AA)
    disc = cv2.circle(np.zeros((57, 57), np.uint8), (28, 28), NORTH_RADIUS, 1, -1) > 0
    image[top:top + 57, left:left + 57][disc] = icon[disc][:, None]
    return image


# --- Прогон ---

def part(index: int, count: int) -> list[tuple]:
    game, roads = load_map(GAME_MAP), load_roads()
    source = read_image(MAPS / "game_winter.webp")
    rng = np.random.default_rng(index)
    rows = []

    def result(tracker: Tracker, image: np.ndarray, x: float, y: float) -> tuple:
        place = tracker.update(image, 0.5)
        return (float(np.hypot(place.x - x, place.y - y)), place.score) if place else (None, 0.0)

    def known(x: float, y: float, scale: float) -> Tracker:
        """Слежение, которое полсекунды назад видело машину в этом месте."""
        tracker = Tracker(game)
        tracker._last, tracker._seen_at = Match(1, x, y, scale), 0.0
        return tracker

    for _ in range(int(POINTS / count)):
        x, y = random_point(roads, rng)
        north, scale = rng.uniform(0, 360), rng.uniform(1, 1.7)
        arrow = rng.uniform(0, 360)
        image = draw(source, x, y, north, scale, arrow, rng)
        seen = find_arrow(image)
        before = (x + rng.uniform(-8, 8), y + rng.uniform(-8, 8), scale + rng.uniform(-0.08, 0.08))
        other = random_point(roads, rng)
        while np.hypot(*(other - (x, y))) < 60:
            other = random_point(roads, rng)
        rows.append((
            x, y, scale,
            result(known(*before), image, x, y),
            result(known(*other, scale), image, x, y),
            None if seen is None else abs((seen - arrow + 180) % 360 - 180),
        ))
    return rows


def quarter() -> int:
    """Сколько точек вдоль нового квартала программа узнаёт уверенно, из двадцати одной."""
    game, source = load_map(GAME_MAP), read_image(MAPS / "game_winter.webp")
    rng = np.random.default_rng(0)
    found = 0
    for at in np.linspace(0, 2, 21):
        x, y = (float(np.interp(at, range(3), line)) for line in zip(*QUARTER))
        image = draw(source, x, y, rng.uniform(0, 360), 1.4, rng.uniform(0, 360), rng)
        tracker = Tracker(game)
        tracker._last, tracker._seen_at = Match(1, x, y, 1.4), 0.0
        place = tracker.update(image, 0.5)
        found += bool(place and np.hypot(place.x - x, place.y - y) <= 2 and place.score >= NEAR_SURE)
    return found


# --- Итоги ---


POINTS = int(sys.argv[1]) if len(sys.argv) > 1 and sys.argv[1].isdigit() else 480


def allowed(total: int) -> float:
    even = total * WRONG_SHARE
    return even + 1.64 * even ** 0.5


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    rows = run_parts(part, PARTS)
    total = len(rows)

    wrong = {}
    for column, name in ((3, "Рядом с прошлым"), (4, "Прошлое чужое, поиск по всей карте")):
        found = [row for row in rows if row[column][0] is not None]
        wrong[column] = [row for row in found if row[column][0] > WRONG]
        print(f"{name}: верно {len(found) - len(wrong[column])}, места нет {total - len(found)}, "
              f"ошибка {len(wrong[column])} из {total}")
        for row in wrong[column][:8]:
            print(f"  x {row[0]:.0f}, y {row[1]:.0f}, масштаб {row[2]:.2f}: "
                  f"мимо на {row[column][0]:.0f}, мера {row[column][1]:.2f}")

    arrows = [row[5] for row in rows if row[5] is not None]
    print(f"Стрелка: прочитана {len(arrows)} из {total}, ошибка 95% {np.percentile(arrows, 95):.1f}, "
          f"наибольшая {max(arrows):.1f} градуса")

    return verdict([
        ("стрелка прочитана в 95% снимков, ошибка до 3 градусов",
         len(arrows) >= total * 0.95 and np.percentile(arrows, 95) <= 3),
        ("в новом квартале место уверенное", quarter() == 21),
        ("рядом с прошлым чужих мест не больше 0,5%", len(wrong[3]) <= allowed(total)),
        ("по всей карте чужих мест не больше 0,5%", len(wrong[4]) <= allowed(total)),
    ])


if __name__ == "__main__":
    sys.exit(main())
