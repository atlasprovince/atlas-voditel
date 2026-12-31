# ATLAS - Приложение водителя: видеозапись
"""
Видеозапись игры как источник снимков. От кадра берётся только угол с мини-картой.
"""
from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from locator.minimap import corner_box, fit_corner


class VideoError(Exception):
    """Запись не открывается."""


class Video:
    def __init__(self, path: Path) -> None:
        self._capture = cv2.VideoCapture(str(path))
        self.rate = self._capture.get(cv2.CAP_PROP_FPS)
        frames = self._capture.get(cv2.CAP_PROP_FRAME_COUNT)
        if not self._capture.isOpened() or self.rate <= 0 or frames <= 0:
            self._capture.release()
            raise VideoError(f"Запись не открывается: {path}")
        self.duration = frames / self.rate
        self._next = 0

    def corner_at(self, second: float) -> np.ndarray | None:
        """Угол кадра на этой секунде. Только вперёд; запись кончилась - `None`."""
        wanted = max(round(second * self.rate), self._next)
        while self._next <= wanted:
            if not self._capture.grab():
                return None
            self._next += 1
        done, frame = self._capture.retrieve()
        if not done:
            return None
        left, top, width, height = corner_box(frame.shape[1], frame.shape[0])
        return fit_corner(frame[top:top + height, left:left + width])

    def close(self) -> None:
        self._capture.release()
