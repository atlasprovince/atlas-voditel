# ATLAS - Место по мини-карте: карта игры
"""
Карта игры для поиска: вместо цветов - контуры, поэтому одна карта годится на все
сезоны. Координаты - в единицах карты: вся карта 1080x1080.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from locator.correlation import Spectrum

SIZE = 1080
# Поле вокруг карты: у края мини-карта выходит за неё
PAD = 45
# Пикселей на единицу карты: для уточнения места и для поиска по всей карте
FINE, COARSE = 1.4, 1.0

_OUTSIDE = (66, 50, 44)


@dataclass(frozen=True)
class Level:
    """Контуры карты в одной подробности: `zoom` - пикселей на единицу карты."""

    zoom: float
    edges: np.ndarray


@dataclass(frozen=True)
class GameMap:
    """Подробно - для места, грубо - для поиска по всей карте."""

    fine: Level
    coarse: Level
    spectrum: Spectrum


def edges(image: np.ndarray) -> np.ndarray:
    """Сила контуров. Корень и потолок равняют яркие и бледные линии."""
    soft = cv2.GaussianBlur(image, (0, 0), 0.7).astype(np.float32)
    total = np.zeros(image.shape[:2], np.float32)
    for channel in cv2.split(soft):
        total += cv2.magnitude(
            cv2.Sobel(channel, cv2.CV_32F, 1, 0), cv2.Sobel(channel, cv2.CV_32F, 0, 1)
        )
    return np.minimum(np.sqrt(total), 14)


def _level(image: np.ndarray, zoom: float) -> Level:
    side, pad = round(SIZE * zoom), round(PAD * zoom)
    small = cv2.resize(image, (side, side), interpolation=cv2.INTER_AREA)
    padded = cv2.copyMakeBorder(small, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=_OUTSIDE)
    return Level(zoom, edges(padded))


def read_image(path: Path) -> np.ndarray:
    """`cv2.imread` не открывает пути с кириллицей."""
    image = cv2.imdecode(np.fromfile(path, np.uint8), cv2.IMREAD_COLOR)
    if image is None:
        raise ValueError(f"Не картинка: {path}")
    return image


def load_map(path: Path) -> GameMap:
    image = read_image(path)
    coarse = _level(image, COARSE)
    return GameMap(_level(image, FINE), coarse, Spectrum(coarse.edges))
