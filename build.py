# ATLAS - Приложение водителя: сборка
"""
Запуск: `python build.py`. Итог - папка в `dist/`, Python для неё не нужен. Внутри карта игры:
без разрешения её авторов сборку не раздавать.
"""
from __future__ import annotations

import sys
from pathlib import Path

import PyInstaller.__main__

from driver.files import ALL, ICON, find
from driver.window import TITLE

ROOT = Path(__file__).resolve().parent


def main() -> None:
    missing = [name for name in ALL if not find(name).exists()]
    if missing:
        sys.exit("Нет файлов: " + ", ".join(missing))

    work = ROOT / "build"
    work.mkdir(exist_ok=True)
    inside = [(find(name), Path(name).parent) for name in ALL] + [(ROOT / "driver" / "ui", Path("driver/ui"))]
    PyInstaller.__main__.run([
        str(ROOT / "driver" / "__main__.py"),
        "--name", TITLE, "--windowed", "--noconfirm", "--clean", "--log-level", "WARN",
        "--icon", str(find(ICON)),
        "--paths", str(ROOT), "--specpath", str(work), "--workpath", str(work), "--distpath", str(ROOT / "dist"),
        *(part for path, folder in inside for part in ("--add-data", f"{path};{folder.as_posix()}")),
    ])
    print("Готово:", ROOT / "dist" / TITLE / f"{TITLE}.exe")


if __name__ == "__main__":
    main()
