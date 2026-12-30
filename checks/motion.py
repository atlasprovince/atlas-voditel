# ATLAS - Проверки: ровный ход
"""
Запуск из папки проекта: `python -m checks.motion`. Нарисованные поездки с разбросом места, как в
записи: ровная скорость на прямой, точность при торможении и на повороте.
"""
from __future__ import annotations

import sys

import numpy as np

from checks.common import verdict
from locator.motion import Motion

STEP = 0.25
RIDES = 300
# Разброс места в записи вдоль дороги, единиц карты
NOISE = 0.3
SPEED, BRAKE, RADIUS = 8.0, 6.0, 5.0


def _straight(times: np.ndarray) -> np.ndarray:
    return np.column_stack((times * SPEED, np.zeros_like(times)))


def _brake(times: np.ndarray) -> np.ndarray:
    """Пять секунд ровно, потом резкая остановка."""
    slow = np.clip(times - 5, 0, SPEED / BRAKE)
    return np.column_stack((np.minimum(times, 5) * SPEED + slow * SPEED - BRAKE * slow ** 2 / 2, np.zeros_like(times)))


def _corner(times: np.ndarray) -> np.ndarray:
    """Поворот на 90 градусов на городской скорости."""
    gone, arc = times * SPEED / 2 - 15, RADIUS * np.pi / 2
    turn = np.clip(gone, 0, arc) / RADIUS
    x = np.minimum(gone, 0) + RADIUS * np.sin(turn)
    y = RADIUS * (1 - np.cos(turn)) + np.maximum(gone - arc, 0)
    return np.column_stack((x, y))


def _ride(way, rng: np.random.Generator) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    times = np.arange(0, 10, STEP)
    true = way(times)
    seen = true + rng.normal(0, NOISE, true.shape)
    motion = Motion()
    shown = np.array([motion.update(*point, float(second)) for point, second in zip(seen, times)])
    return true, seen, shown


def _shake(points: np.ndarray) -> float:
    """Насколько скорость меняется от снимка к снимку, доля самой скорости."""
    return float(np.diff(points[8:], axis=0)[:, 0].std() / STEP / SPEED)


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    rng = np.random.default_rng(3)
    rides = [_ride(_straight, rng) for _ in range(RIDES)]
    before = np.mean([_shake(seen) for _, seen, _ in rides])
    after = np.mean([_shake(shown) for _, _, shown in rides])
    print(f"Прямая: скорость дрожит на {after:.1%}, без сглаживания - {before:.1%}")
    missed = {}
    for name, way in (("торможение", _brake), ("поворот", _corner)):
        apart = [np.hypot(*(shown - true).T).max() for true, _, shown in (_ride(way, rng) for _ in range(RIDES))]
        missed[name] = np.percentile(apart, 95)
        print(f"{name.capitalize()}: мимо настоящего места не дальше {missed[name]:.2f} единицы в 95% поездок")
    return verdict([
        ("на прямой скорость дрожит не больше чем на 10%", after <= 0.10),
        ("на торможении и повороте проносит не дальше 1,5 единицы", max(missed.values()) <= 1.5),
    ])


if __name__ == "__main__":
    sys.exit(main())
