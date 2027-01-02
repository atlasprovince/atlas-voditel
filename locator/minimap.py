# ATLAS - Место по мини-карте: разбор мини-карты
"""
Что видно на снимке угла экрана: где север, куда смотрит игрок и какие точки
мини-карты годятся для поиска места.

Размеры - в пикселях эталонного снимка 420x400: левый нижний угол экрана
2560x1440. Другие разрешения приводятся к нему до разбора.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from locator.correlation import Pattern, Spectrum, make_pattern

WIDTH, HEIGHT = 420, 400
# Ширина экрана, с которого взяты размеры
SCREEN = 2560
CENTER = (205, 203)
RADIUS = 165

# Значок севера ездит по этой окружности
NORTH_RING = 163
NORTH_RADIUS = 28

# Сходство, с которого угол точный и с которого возможный
NORTH_SURE = 0.75
NORTH_MAYBE = 0.45

# Стрелка игрока: белый уголок ходит вокруг белой точки, поверх всех значков
ARROW_CENTER = (204.5, 203.3)
ARROW_RADIUS = 21
# Доля белого в уголке и её отрыв от других углов
ARROW_WHOLE = 0.75
ARROW_LEAD = 0.04

# Разброс яркости ровного места, на котором значка быть не может
_MIN_CONTRAST = 25.0


@dataclass(frozen=True)
class North:
    """Значок N: угол от верха снимка по часовой стрелке, градусы."""

    angle: float
    score: float

    @property
    def sure(self) -> bool:
        return self.score >= NORTH_SURE


# --- Угол экрана ---

def corner_box(width: int, height: int) -> tuple[int, int, int, int]:
    """Где на экране угол с мини-картой: слева, сверху, ширина, высота. Интерфейс игры растёт с шириной экрана."""
    ratio = width / SCREEN
    box = round(WIDTH * ratio), min(round(HEIGHT * ratio), height)
    return 0, height - box[1], *box


def fit_corner(corner: np.ndarray) -> np.ndarray:
    """Угол в эталонном размере."""
    if corner.shape[:2] == (HEIGHT, WIDTH):
        return corner.copy()
    smooth = cv2.INTER_AREA if corner.shape[0] > HEIGHT else cv2.INTER_CUBIC
    return cv2.resize(corner, (WIDTH, HEIGHT), interpolation=smooth)


# --- Значок севера ---

def _north_pattern() -> Pattern:
    size, mid = 57, 28
    letter = np.array([
        (-16, 17), (-16, -17), (-8, -17), (8, 5), (8, -17),
        (16, -17), (16, 17), (8, 17), (-8, -7), (-8, 17),
    ], np.int32) + mid
    icon = np.zeros((size, size), np.uint8)
    cv2.fillPoly(icon, [letter], 255, cv2.LINE_AA)
    mask = np.zeros((size, size), np.uint8)
    cv2.circle(mask, (mid, mid), 25, 1, -1)
    return make_pattern(icon.astype(np.float32), mask.astype(np.float32))


def _ring() -> np.ndarray:
    half = NORTH_RADIUS
    y, x = np.mgrid[half:HEIGHT - half, half:WIDTH - half]
    return np.abs(np.hypot(x - CENTER[0], y - CENTER[1]) - NORTH_RING) < 9


_ICON = _north_pattern()
_RING = _ring()


def find_north(image: np.ndarray, count: int = 3) -> list[North]:
    """Где может быть N, от лучшего к худшему. Пусто - мини-карты на снимке нет."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY).astype(np.float32)
    match = Spectrum(gray).compare(_ICON, _MIN_CONTRAST) * _RING

    found: list[North] = []
    for _ in range(count):
        _, score, _, (x, y) = cv2.minMaxLoc(match)
        if score < NORTH_MAYBE:
            break
        dx, dy = x + NORTH_RADIUS - CENTER[0], y + NORTH_RADIUS - CENTER[1]
        found.append(North(float(np.degrees(np.arctan2(dx, -dy)) % 360), float(score)))
        if found[0].sure:
            break
        cv2.circle(match, (x, y), NORTH_RADIUS // 2, 0, -1)
    return found


# --- Стрелка игрока ---

def draw_arrow(
    center: tuple[float, float], angle: float, size: tuple[int, int], thickness: int = 4,
) -> np.ndarray:
    """Уголок белым по чёрному; размер - ширина и высота."""
    canvas = np.zeros((size[1], size[0]), np.uint8)
    turn = np.radians(angle)
    along = np.array((np.sin(turn), -np.cos(turn)))
    across = np.array((np.cos(turn), np.sin(turn)))
    points = [center + along * 5.5 - across * 12.5, center + along * 16.5, center + along * 5.5 + across * 12.5]
    # Доли пикселя OpenCV принимает целыми числами, в шестнадцатых
    line = np.round(np.array(points) * 16).astype(np.int32)
    cv2.polylines(canvas, [line], False, 255, thickness, cv2.LINE_AA, 4)
    return canvas


def _arrow_patterns() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Уголок под каждым углом - строкой: для сходства, для полноты; и какие точки берём."""
    side = 2 * ARROW_RADIUS + 1
    middle = (ARROW_RADIUS, ARROW_RADIUS)
    y, x = np.mgrid[:side, :side]
    away = np.hypot(x - ARROW_RADIUS, y - ARROW_RADIUS)
    seen = (away <= ARROW_RADIUS) & (away > 6)

    def rows(thickness: int) -> np.ndarray:
        shapes = (draw_arrow(middle, angle, (side, side), thickness) for angle in range(360))
        return np.array([shape[seen] for shape in shapes], np.float32)

    like, core = rows(4), rows(2)
    like -= like.mean(1, keepdims=True)
    return like / np.linalg.norm(like, axis=1, keepdims=True), core / core.sum(1, keepdims=True), seen


_ARROWS, _ARROW_CORES, _ARROW_SEEN = _arrow_patterns()


def find_arrow(image: np.ndarray) -> float | None:
    """Куда смотрит стрелка: угол от верха снимка по часовой стрелке, градусы."""
    side = 2 * ARROW_RADIUS + 1
    part = cv2.getRectSubPix(image, (side, side), ARROW_CENTER).min(2).astype(np.float32)
    # Яркость белого - по точке в середине стрелки
    middle = slice(ARROW_RADIUS - 1, ARROW_RADIUS + 2)
    level = float(np.median(part[middle, middle]))
    if level < 40:
        return None
    white = np.clip(part[_ARROW_SEEN] / level * 5 - 3.75, 0, 1)
    whole = _ARROW_CORES @ white
    white -= white.mean()
    like = _ARROWS @ white / max(float(np.linalg.norm(white)), 1e-6)

    best = int((whole + 0.3 * like).argmax())
    aside = np.abs((np.arange(360) - best + 180) % 360 - 180) > 25
    sure = whole[best] >= ARROW_WHOLE and whole[best] - whole[aside].max() >= ARROW_LEAD
    return float(best) if sure else None


# --- Что годится для поиска ---

def open_mask(image: np.ndarray) -> np.ndarray:
    """255 - карта, 0 - значки, стрелка игрока и тень у края."""
    mask = np.zeros(image.shape[:2], np.uint8)
    cv2.circle(mask, CENTER, 150, 255, -1)

    # Значки цветные или с белым рисунком, сама карта тусклая
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    icons = (image.min(2) > 234) | ((hsv[:, :, 1] > 95) & (hsv[:, :, 2] > 90))
    icons = cv2.morphologyEx(icons.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
    around = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (25, 25))
    mask[cv2.dilate(icons, around) > 0] = 0
    cv2.circle(mask, CENTER, 20, 0, -1)
    return mask


def visible_mask(image: np.ndarray, north: float) -> np.ndarray:
    """То же без значка N."""
    mask = open_mask(image)
    turn = np.radians(north)
    at = (int(CENTER[0] + NORTH_RING * np.sin(turn)), int(CENTER[1] - NORTH_RING * np.cos(turn)))
    cv2.circle(mask, at, 31, 0, -1)
    return mask
