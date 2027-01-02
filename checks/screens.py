# ATLAS - Проверки: экраны разных размеров
"""
Вырезки из записи на экранах других размеров: мини-карта растёт с шириной экрана. Место должно быть тем
же, что на экране записи. Запуск из папки проекта: `python -m checks.screens`.
"""
from __future__ import annotations

import sys

import cv2
import numpy as np

from checks.common import GAME_MAP, WORK, run_parts, verdict
from locator.gamemap import load_map, read_image
from locator.minimap import SCREEN, corner_box, fit_corner
from locator.tracker import Tracker

# Экраны 16:9, 16:10, 5:4, 21:9 и 4096x2160
SCREENS = ((1280, 720), (1366, 768), (1920, 1080), (3840, 2160), (1920, 1200), (1280, 1024), (3440, 1440), (4096, 2160))
# Вырезки подряд: две в секунду, на ходу и на поворотах
FIRST, COUNT = 150, 60


def _screen(corner: np.ndarray, width: int, height: int) -> np.ndarray:
    """Экран этого размера с мини-картой в левом нижнем углу."""
    ratio = width / SCREEN
    part = cv2.resize(corner, None, fx=ratio, fy=ratio, interpolation=cv2.INTER_AREA if ratio < 1 else cv2.INTER_CUBIC)
    screen = np.zeros((height, width, 3), np.uint8)
    screen[height - part.shape[0]:, :part.shape[1]] = part
    return screen


def _ride(part: int, count: int) -> list[tuple[int, int, list[float]]]:
    """Один экран: сколько мест на записи, сколько здесь и на сколько они расходятся."""
    width, height = SCREENS[part]
    game = load_map(GAME_MAP)
    usual, other = Tracker(game), Tracker(game)
    places, gaps = 0, []
    for index, path in enumerate(sorted((WORK / "frames").glob("*.png"))[FIRST:FIRST + COUNT]):
        corner = read_image(path)
        left, top, wide, high = corner_box(width, height)
        part_of = _screen(corner, width, height)[top:top + high, left:left + wide]
        a, b = usual.update(corner, index / 2), other.update(fit_corner(part_of), index / 2)
        places += a is not None
        if a and b:
            gaps.append(float(np.hypot(a.x - b.x, a.y - b.y)))
    return [(part, places, gaps)]


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    rows = []
    for part, places, gaps in sorted(run_parts(_ride, len(SCREENS))):
        name = "{}x{}".format(*SCREENS[part])
        far = float(np.percentile(gaps, 95)) if gaps else np.inf
        print(f"{name}: мест {len(gaps)} из {places}, расхождение у 95% до {far:.2f}")
        rows.append((f"{name}: места те же, до 1 единицы", places > 0 and len(gaps) >= 0.97 * places and far <= 1))
    return verdict(rows)


if __name__ == "__main__":
    sys.exit(main())
