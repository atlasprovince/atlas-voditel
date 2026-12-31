# ATLAS - Приложение водителя: ход распознавания
"""
Поток берёт снимки у источника - игры или записи - и сообщает окну о каждом. Если не успевает, снимки
пропускаются.
"""
from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum, auto

import numpy as np

from driver.journal import log
from driver.screen import GameClosed, GameHidden, Screen
from driver.video import Video
from locator.gamemap import GameMap
from locator.tracker import Place, Tracker

# Секунд между снимками
STEP = 0.25


class State(Enum):
    """
    Чем кончился разбор снимка. `SEARCHING` - мини-карта видна, но место не определено, `COVERED` - игра
    свёрнута или закрыта, `CLOSED` - игры нет или запись кончилась, `NO_MAP` - карта игры не скачалась.
    """

    FOUND = auto()
    SEARCHING = auto()
    HIDDEN = auto()
    COVERED = auto()
    CLOSED = auto()
    NO_MAP = auto()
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
    def __init__(self, source: Screen | Video, load: Callable[[], GameMap], show: Callable[[Shot], None]) -> None:
        super().__init__(daemon=True)
        self._source, self._load, self._show = source, load, show
        self._stopped = threading.Event()

    def stop(self) -> None:
        self._stopped.set()

    def run(self) -> None:
        second = 0.0
        try:
            tracker = Tracker(self._load())
            began = time.perf_counter()
            while not self._stopped.wait(max(began + second - time.perf_counter(), 0)):
                corner = place = None
                try:
                    corner = self._source.corner_at(second)
                except GameHidden:
                    state = State.COVERED
                except GameClosed:
                    state = State.CLOSED
                else:
                    if corner is None:
                        self._show(Shot(second, State.CLOSED, None, None, 0.0))
                        return
                    place = tracker.update(corner, second)
                    state = State.FOUND if place else State.SEARCHING if tracker.sees_map else State.HIDDEN
                now = time.perf_counter() - began
                self._show(Shot(second, state, corner, place, now - second))
                second = max(second + STEP, now)
        except OSError as error:
            log.warning("Карта игры не скачалась: %s", error)
            self._show(Shot(second, State.NO_MAP, None, None, 0.0))
        except Exception:
            self._show(Shot(second, State.FAILED, None, None, 0.0))
            raise
        finally:
            self._source.close()
