# ATLAS - Место по мини-карте: сходство с образцом
"""
Нормированная корреляция с маской: 1 - полное сходство. Отличие от готовой в OpenCV - спектр
картинки считается один раз и у разброса есть нижний предел.
"""
from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np


@dataclass(frozen=True)
class Pattern:
    """Образец: среднее по видимым точкам вычтено, невидимые - ноль."""

    values: np.ndarray
    mask: np.ndarray
    count: float
    energy: float


class Spectrum:
    """Картинка, готовая к сравнению с любым числом образцов."""

    def __init__(self, image: np.ndarray) -> None:
        self.shape = image.shape
        self._size = tuple(cv2.getOptimalDFTSize(side) for side in image.shape)
        # Среднее вычтено ради точности счёта
        level = image - float(image.mean())
        self._plain = self._transform(level)
        self._square = self._transform(level * level)

    def _transform(self, image: np.ndarray) -> np.ndarray:
        padded = np.zeros(self._size, np.float32)
        padded[:image.shape[0], :image.shape[1]] = image
        return cv2.dft(padded, nonzeroRows=image.shape[0])

    def compare(self, pattern: Pattern, min_variance: float) -> np.ndarray:
        """Сходство для каждого положения образца целиком внутри картинки."""
        height = self.shape[0] - pattern.values.shape[0] + 1
        width = self.shape[1] - pattern.values.shape[1] + 1
        values, mask = self._transform(pattern.values), self._transform(pattern.mask)

        def slide(image: np.ndarray, shape: np.ndarray) -> np.ndarray:
            product = cv2.mulSpectrums(image, shape, 0, conjB=True)
            flags = cv2.DFT_INVERSE | cv2.DFT_SCALE | cv2.DFT_REAL_OUTPUT
            return cv2.dft(product, flags=flags, nonzeroRows=height)[:height, :width]

        first = slide(self._plain, mask)
        spread = slide(self._square, mask) - first * first / pattern.count
        np.maximum(spread, pattern.count * min_variance, out=spread)
        return slide(self._plain, values) / np.sqrt(spread * max(pattern.energy, 1e-6))


def make_pattern(image: np.ndarray, mask: np.ndarray) -> Pattern:
    count = max(float(mask.sum()), 1.0)
    values = (image - float((image * mask).sum()) / count) * mask
    return Pattern(values, mask, count, float((values * values).sum()))
