# ATLAS - Приложение водителя: страница окна
"""Страница одной строкой: стили, шрифты, карта и знаки - внутри."""
from __future__ import annotations

import base64
from pathlib import Path

from driver.files import BUS_LOGO, LOGO, find

_UI = Path(__file__).resolve().parent / "ui"
_FONTS = {"cyrillic": "U+0400-045F, U+2116", "latin": "U+0000-00FF, U+2000-206F"}


def _data(path: Path, kind: str) -> str:
    return f"data:{kind};base64,{base64.b64encode(path.read_bytes()).decode()}"


def _font(name: str, letters: str) -> str:
    data = _data(_UI / "fonts" / f"montserrat-{name}.woff2", "font/woff2")
    return (
        "@font-face { font-family: Montserrat; font-weight: 100 900; "
        f"src: url({data}) format('woff2'); unicode-range: {letters}; }}"
    )


def build_page(picture: str) -> str:
    """`picture` - рисунок карты. Подставляет части в `index.html` на места вида `/*ИМЯ*/`."""
    page = (_UI / "index.html").read_text("utf-8")
    parts = {
        "FONTS": "\n".join(_font(*font) for font in _FONTS.items()),
        "STYLE": (_UI / "style.css").read_text("utf-8"),
        "SCRIPT": (_UI / "app.js").read_text("utf-8"),
        "LOGO": _data(find(LOGO), "image/png"),
        "BUS_LOGO": _data(find(BUS_LOGO), "image/png"),
        "MAP": picture,
    }
    for name, text in parts.items():
        page = page.replace(f"/*{name}*/", text)
    return page
