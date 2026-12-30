# ATLAS - Место по мини-карте: поиск
"""
Мини-карта поворачивается севером вверх и приводится к масштабу карты, её контуры ищутся на карте
игры нормированной корреляцией по видимым точкам.
"""
from __future__ import annotations

from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

import cv2
import numpy as np

from locator.correlation import Pattern, Spectrum, make_pattern
from locator.gamemap import PAD, GameMap, Level, edges
from locator.minimap import CENTER, RADIUS

# Радиус мини-карты в единицах карты, пока машина стоит; на ходу она отдаляется
VIEW_RADIUS = 32.7
SCALES = tuple((1.12 ** np.arange(6)).round(3).tolist())
SCALE_MIN, SCALE_MAX = 0.92, 1.9

# Нижний предел разброса карты под мини-картой
_MIN_VARIANCE = 0.5

_THREADS = ThreadPoolExecutor(4)


@dataclass(frozen=True)
class Match:
    """Место центра мини-карты в единицах карты и мера сходства, до 1."""

    score: float
    x: float
    y: float
    scale: float

    def distance(self, other: Match) -> float:
        return float(np.hypot(self.x - other.x, self.y - other.y))


# --- Образец ---

def _pattern(image: np.ndarray, mask: np.ndarray, north: float, scale: float, zoom: float) -> Pattern:
    ratio = VIEW_RADIUS * zoom * scale / RADIUS
    half = int(np.ceil(VIEW_RADIUS * zoom * scale))
    size = (2 * half + 1, 2 * half + 1)
    turn = cv2.getRotationMatrix2D(CENTER, north, ratio)
    turn[:, 2] += half - np.array(CENTER)

    soft = cv2.GaussianBlur(image, (0, 0), 0.45 / ratio)
    lines = edges(cv2.warpAffine(soft, turn, size, flags=cv2.INTER_LINEAR))
    seen = (cv2.warpAffine(mask, turn, size, flags=cv2.INTER_NEAREST) > 0).astype(np.float32)
    seen = cv2.erode(seen, np.ones((3, 3), np.uint8))
    return make_pattern(lines, seen)


def _peak(match: np.ndarray, x: int, y: int) -> tuple[float, float]:
    """Вершина точнее пикселя - по параболе через соседей."""
    def shift(low: float, mid: float, high: float) -> float:
        bend = low - 2 * mid + high
        return float(np.clip(0.5 * (low - high) / bend, -0.5, 0.5)) if bend < 0 else 0.0

    height, width = match.shape
    dx = shift(*match[y, x - 1:x + 2]) if 0 < x < width - 1 else 0.0
    dy = shift(*match[y - 1:y + 2, x]) if 0 < y < height - 1 else 0.0
    return x + dx, y + dy


# --- Рядом с известным местом ---

def _window(source: np.ndarray, x: int, y: int, reach: int) -> np.ndarray:
    height, width = source.shape
    window = np.zeros((2 * reach + 1, 2 * reach + 1), np.float32)
    left, top = max(x - reach, 0), max(y - reach, 0)
    right, bottom = min(x + reach + 1, width), min(y + reach + 1, height)
    if left < right and top < bottom:
        window[top - y + reach:bottom - y + reach, left - x + reach:right - x + reach] = (
            source[top:bottom, left:right]
        )
    return window


def search_near(
    level: Level, image: np.ndarray, mask: np.ndarray, north: float,
    near: Match, radius: float, scales: Iterable[float],
) -> Match | None:
    """Лучшее место не дальше `radius` единиц по каждой оси от известного."""
    best: Match | None = None
    x, y = round((near.x + PAD) * level.zoom), round((near.y + PAD) * level.zoom)
    for scale in scales:
        if not SCALE_MIN <= scale <= SCALE_MAX:
            continue
        pattern = _pattern(image, mask, north, scale, level.zoom)
        shift = int(np.ceil(radius * level.zoom))
        reach = pattern.mask.shape[0] // 2 + shift
        match = Spectrum(_window(level.edges, x, y, reach)).compare(pattern, _MIN_VARIANCE)
        _, score, _, at = cv2.minMaxLoc(match)
        if best is None or score > best.score:
            px, py = _peak(match, *at)
            best = Match(
                float(score),
                (px + x - shift) / level.zoom - PAD,
                (py + y - shift) / level.zoom - PAD,
                scale,
            )
    return best


# --- По всей карте ---

def _distinct(found: list[Match], apart: float) -> list[Match]:
    kept: list[Match] = []
    for match in sorted(found, key=lambda item: -item.score):
        if all(match.distance(other) > apart for other in kept):
            kept.append(match)
    return kept


def search_all(
    game: GameMap, image: np.ndarray, mask: np.ndarray, north: float, keep: int = 8,
) -> list[Match]:
    """
    Разные места всей карты, от лучшего к худшему. Сначала вся карта грубо,
    потом лучшие места подробно.
    """
    level = game.coarse

    def look(scale: float) -> list[Match]:
        places = []
        pattern = _pattern(image, mask, north, scale, level.zoom)
        half = pattern.mask.shape[0] // 2
        match = game.spectrum.compare(pattern, _MIN_VARIANCE)
        for _ in range(3):
            _, score, _, (x, y) = cv2.minMaxLoc(match)
            places.append(Match(
                float(score),
                (x + half) / level.zoom - PAD,
                (y + half) / level.zoom - PAD,
                scale,
            ))
            cv2.circle(match, (x, y), round(8 * level.zoom), -1, -1)
        return places

    def refine(place: Match) -> Match | None:
        scales = (place.scale - 0.06, place.scale, place.scale + 0.06)
        return search_near(game.fine, image, mask, north, place, 4, scales)

    rough = [place for places in _THREADS.map(look, SCALES) for place in places]
    exact = _THREADS.map(refine, _distinct(rough, 8)[:keep])
    return _distinct([match for match in exact if match], 8)
