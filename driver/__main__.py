# ATLAS - Приложение водителя: запуск
"""`python -m driver [запись.mp4]`. С записью программа берёт снимки из неё, а не с экрана."""
from __future__ import annotations

import ctypes
import sys
from pathlib import Path

from webview.platforms.winforms import is_chromium

from driver import journal
from driver.window import TITLE, Window

_NO_WEBVIEW = (
    "Не хватает части Windows - Microsoft Edge WebView2. "
    "Установи её с сайта Microsoft и запусти программу ещё раз."
)


def main() -> None:
    journal.begin()
    if not is_chromium:
        ctypes.windll.user32.MessageBoxW(None, _NO_WEBVIEW, TITLE, 0x40)
        return
    Window(Path(sys.argv[1]) if len(sys.argv) > 1 else None).show()


if __name__ == "__main__":
    main()
