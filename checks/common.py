# ATLAS - Проверки: общее
"""
Данные проверок лежат в `work/` и в открытый код не входят: карта игры, карта ATLAS с
дорогами и вырезки мини-карты из видеозаписи.
"""
from __future__ import annotations

import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import cv2
import numpy as np

from locator.roads import Roads

WORK = Path(__file__).resolve().parent.parent / "work"
MAPS = WORK / "maps"
# Карта игры, летняя: по ней ищется место в любой сезон
GAME_MAP = MAPS / "game_summer.jpg"
# Карта ATLAS с дорогами, как её отдаёт сайт
ATLAS = MAPS / "atlas.json"
WORKERS = 8


def run_parts(job, count: int) -> list:
    """Части проверки разом: `job(номер, всего)` отдаёт список строк."""
    with ProcessPoolExecutor(WORKERS, initializer=cv2.setNumThreads, initargs=(1,)) as pool:
        parts = pool.map(job, range(count), [count] * count)
        return [row for part in parts for row in part]


def load_roads() -> Roads:
    return Roads(json.loads(ATLAS.read_bytes())["roads"])


def random_point(roads: Roads, rng: np.random.Generator) -> np.ndarray:
    """Случайная точка дороги; длинным дорогам достаётся больше."""
    index = rng.choice(len(roads.lengths), p=roads.lengths / roads.lengths.sum())
    return roads.starts[index] + roads.steps[index] * rng.random()


def verdict(lines: list[tuple[str, bool]]) -> int:
    """Печатает итоги по порогам; код выхода - 1, если хоть один не выдержан."""
    for text, passed in lines:
        print("да " if passed else "НЕТ", text)
    return 0 if all(passed for _, passed in lines) else 1
