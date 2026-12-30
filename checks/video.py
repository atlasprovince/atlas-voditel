# ATLAS - Проверки: видеозапись
"""
Запуск из папки проекта: `python -m checks.video запись.mp4`. Место по видео должно
совпасть с местом по вырезкам, а ход распознавания - не отставать от записи.
"""
from __future__ import annotations

import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from checks.common import MAPS, verdict
from checks.record import track
from driver.player import Player
from driver.video import Video
from locator.gamemap import load_map
from locator.tracker import Tracker

# Секунд хода в настоящем темпе
LIVE = 40


def by_video(path: Path, seconds: list[float]) -> list:
    """Место на тех же секундах, что у вырезок, без ожидания."""
    video, tracker = Video(path), Tracker(load_map(MAPS / "game_winter.jpg"))
    places = [tracker.update(video.corner_at(second), second) for second in seconds]
    video.close()
    return places


def live(path: Path) -> list:
    shots = []
    player = Player(Video(path), Tracker(load_map(MAPS / "game_winter.jpg")), shots.append)
    player.start()
    player.join(LIVE)
    player.stop()
    player.join()
    return shots


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    path = Path(sys.argv[1])
    with ThreadPoolExecutor(1) as side:
        running = side.submit(live, path)
        frames = track()
        places = by_video(path, [row[0] for row in frames])
        shots = running.result()

    pairs = [(row[1], place) for row, place in zip(frames, places)]
    differ = sum((a is None) != (b is None) for a, b in pairs)
    apart = [float(np.hypot(a.x - b.x, a.y - b.y)) for a, b in pairs if a and b]
    delays = [shot.delay for shot in shots]
    print(f"Снимков {len(pairs)}, место есть только у одного из двух - {differ}, "
          f"расхождение не больше {max(apart):.2f}")
    print(f"В темпе записи {LIVE} с: снимков {len(shots)}, опоздание в середине "
          f"{np.median(delays):.2f} с, наибольшее {max(delays):.2f} с, последнее {delays[-1]:.2f} с")
    return verdict([
        ("место по видео то же, что по вырезкам", differ == 0 and max(apart) <= 0.5),
        ("опоздание не копится и не больше 0,5 с", max(delays) <= 0.5 and delays[-1] <= 0.25),
    ])


if __name__ == "__main__":
    sys.exit(main())
