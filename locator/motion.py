# ATLAS - Место по мини-карте: ровный ход
"""
Фильтр Калмана с постоянной скоростью: новое место сверяется с тем, куда машина должна была
доехать, и берётся среднее с учётом доверия к обоим.
"""
from __future__ import annotations

import numpy as np

# Разброс места, единиц карты; разгон и торможение, единиц карты в секунду за секунду
SPREAD, PUSH = 0.7, 3.0
# Дальше этого от ожидаемого - другое место, расчёт заново; единиц карты
APART = 4.0
# Секунд без места, после которых расчёт заново
MEMORY = 1.5


class Motion:
    """Помнит место и скорость (`_state`) и насколько им можно верить (`_doubt`)."""

    def __init__(self) -> None:
        self._second: float | None = None
        self._state = np.zeros((2, 2))
        self._doubt = np.zeros((2, 2))

    def update(self, x: float, y: float, second: float) -> tuple[float, float]:
        """Место машины с учётом её хода."""
        seen = np.array((x, y))
        if self._second is None or not 0 < second - self._second <= MEMORY:
            return self._begin(seen, second)
        gap = second - self._second
        step = np.array(((1, gap), (0, 1)))
        state = step @ self._state
        if np.hypot(*(seen - state[0])) > APART:
            return self._begin(seen, second)
        push = np.array((gap ** 2 / 2, gap)) * PUSH
        doubt = step @ self._doubt @ step.T + np.outer(push, push)
        trust = doubt[:, 0] / (doubt[0, 0] + SPREAD ** 2)
        self._state = state + np.outer(trust, seen - state[0])
        self._doubt = doubt - np.outer(trust, doubt[0])
        self._second = second
        return float(self._state[0, 0]), float(self._state[0, 1])

    def _begin(self, seen: np.ndarray, second: float) -> tuple[float, float]:
        self._second = second
        self._state = np.array((seen, (0.0, 0.0)))
        # Скорость неизвестна: доверия к ней почти нет
        self._doubt = np.diag((SPREAD ** 2, 10.0 ** 2))
        return float(seen[0]), float(seen[1])
