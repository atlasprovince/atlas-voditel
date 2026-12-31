# ATLAS - Приложение водителя: сборка
"""
Запуск: `python build.py`. Итог - папка в `dist/`, Python для неё не нужен.
"""
from __future__ import annotations

import sys
from pathlib import Path

import PyInstaller.__main__
from PyInstaller.utils.win32 import versioninfo as info

from driver.files import ALL, ICON, find
from driver.version import VERSION
from driver.window import TITLE

ROOT = Path(__file__).resolve().parent


def write_details(path: Path) -> None:
    """Сведения о программе в свойствах файла."""
    numbers = tuple(int(part) for part in VERSION.split(".")) + (0,)
    texts = {
        "CompanyName": "ATLAS Group", "FileDescription": TITLE, "FileVersion": VERSION, "ProductName": TITLE,
        "ProductVersion": VERSION, "OriginalFilename": f"{TITLE}.exe",
    }
    details = info.VSVersionInfo(
        ffi=info.FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[
            info.StringFileInfo([info.StringTable("041904B0", [info.StringStruct(*pair) for pair in texts.items()])]),
            info.VarFileInfo([info.VarStruct("Translation", [0x0419, 1200])]),
        ],
    )
    path.write_text(str(details), encoding="utf-8")


def main() -> None:
    missing = [name for name in ALL if not find(name).exists()]
    if missing:
        sys.exit("Нет файлов: " + ", ".join(missing))

    work = ROOT / "build"
    work.mkdir(exist_ok=True)
    write_details(work / "details.txt")
    inside = [(find(name), Path(name).parent) for name in ALL] + [(ROOT / "driver" / "ui", Path("driver/ui"))]
    PyInstaller.__main__.run([
        str(ROOT / "driver" / "__main__.py"),
        "--name", TITLE, "--windowed", "--noconfirm", "--clean", "--log-level", "WARN",
        "--icon", str(find(ICON)), "--version-file", str(work / "details.txt"),
        "--paths", str(ROOT), "--specpath", str(work), "--workpath", str(work), "--distpath", str(ROOT / "dist"),
        *(part for path, folder in inside for part in ("--add-data", f"{path};{folder.as_posix()}")),
    ])
    print("Готово:", ROOT / "dist" / TITLE / f"{TITLE}.exe")


if __name__ == "__main__":
    main()
