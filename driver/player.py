# ATLAS - Приложение водителя: ход распознавания
"""
Поток идёт по записи в её темпе и сообщает окну о каждом снимке. Если не успевает, снимки
пропускаются.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum, auto

import numpy as np

from driver.video import Video
from locator.tracker import Place, Tracker

# Секунд между снимками
STEP = 0.25


class State(Enum):
    """Чем кончился разбор снимка. `SEARCHING` - мини-карта видна, но место не определено."""

    FOUND = auto()
    SEARCHING = auto()
    HIDDEN = auto()
    ENDED = auto()
    FAILED = auto()


@dataclass(frozen=True)
class Shot:
    """Один разобранный снимок. `delay` - на сколько секунд он опоздал к показу."""

    second: float
    state: State
    corner: np.ndarray | None
    place: Place | None
    delay: float


class Player(threading.Thread):
    def __init__(self, video: Video, tracker: Tracker, show: Callable[[Shot], None]) -> None:
        super().__init__(daemon=True)
        self._video, self._tracker, self._show = video, tracker, show
        self._stopped = threading.Event()

    def stop(self) -> None:
        self._stopped.set()

    def run(self) -> None:
        began, second = time.perf_counter(), 0.0
        try:
            while True:
                corner = self._video.corner_at(second)
                if corner is None:
                    self._show(Shot(second, State.ENDED, None, None, 0.0))
                    return
                if self._stopped.wait(max(began + second - time.perf_counter(), 0)):
                    return
                place = self._tracker.update(corner, second)
                state = State.FOUND if place else State.SEARCHING if self._tracker.sees_map else State.HIDDEN
                now = time.perf_counter() - began
                self._show(Shot(second, state, corner, place, now - second))
                second = max(second + STEP, now)
        except Exception:
            self._show(Shot(second, State.FAILED, None, None, 0.0))
            raise
        finally:
            self._video.close()
