# ATLAS - Приложение водителя: экран
"""
Окно игры как источник снимков. Окно ищется по заголовку, снимается угол с мини-картой - средствами
Windows и только когда он на экране не закрыт другими окнами.
"""
from __future__ import annotations

import ctypes
from ctypes import wintypes

import numpy as np

from driver.journal import log
from locator.minimap import corner_box, fit_corner

TITLE = "MTA: San Andreas"

_COPY = 0x00CC0020
_TOP_WINDOW = 2
# Точки угла, по которым видно, что он не закрыт: доли ширины и высоты
_POINTS = ((0.5, 0.5), (0.15, 0.5), (0.85, 0.5), (0.5, 0.15), (0.5, 0.85))
_EACH_MONITOR = ctypes.c_void_p(-4)

_user = ctypes.WinDLL("user32")
_gdi = ctypes.WinDLL("gdi32")
_FIND = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

_user.EnumWindows.argtypes = [_FIND, wintypes.LPARAM]
_user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user.IsWindow.argtypes = _user.IsWindowVisible.argtypes = _user.IsIconic.argtypes = [wintypes.HWND]
_user.GetClientRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_user.ClientToScreen.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.POINT)]
_user.WindowFromPoint.argtypes, _user.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
_user.GetAncestor.argtypes, _user.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
_user.GetDC.argtypes, _user.GetDC.restype = [wintypes.HWND], wintypes.HDC
_user.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
_user.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
_user.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
_gdi.CreateCompatibleDC.argtypes, _gdi.CreateCompatibleDC.restype = [wintypes.HDC], wintypes.HDC
_gdi.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
_gdi.CreateCompatibleBitmap.restype = wintypes.HBITMAP
_gdi.SelectObject.argtypes, _gdi.SelectObject.restype = [wintypes.HDC, wintypes.HGDIOBJ], wintypes.HGDIOBJ
_gdi.BitBlt.argtypes = [wintypes.HDC] + [ctypes.c_int] * 4 + [wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD]
_gdi.GetDIBits.argtypes = [
    wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT,
]
_gdi.DeleteObject.argtypes, _gdi.DeleteDC.argtypes = [wintypes.HGDIOBJ], [wintypes.HDC]


class _Header(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.DWORD), ("width", wintypes.LONG), ("height", wintypes.LONG), ("planes", wintypes.WORD),
        ("bits", wintypes.WORD), ("rest", wintypes.DWORD * 6),
    ]


class GameClosed(Exception):
    """Окна игры нет."""


class GameHidden(Exception):
    """Игра свёрнута, или её угол закрыт другим окном."""


def _find_window() -> int | None:
    found: list[int] = []

    def look(handle, _) -> bool:
        title = ctypes.create_unicode_buffer(128)
        _user.GetWindowTextW(handle, title, 128)
        if title.value == TITLE and _user.IsWindowVisible(handle):
            found.append(handle)
        return not found

    _user.EnumWindows(_FIND(look), 0)
    return found[0] if found else None


def _copy(left: int, top: int, width: int, height: int) -> np.ndarray:
    """Прямоугольник экрана: B, G, R."""
    screen = _user.GetDC(None)
    memory = _gdi.CreateCompatibleDC(screen)
    bitmap = _gdi.CreateCompatibleBitmap(screen, width, height)
    before = _gdi.SelectObject(memory, bitmap)
    try:
        _gdi.BitBlt(memory, 0, 0, width, height, screen, left, top, _COPY)
        header = _Header(ctypes.sizeof(_Header), width, -height, 1, 32)
        pixels = np.empty((height, width, 4), np.uint8)
        _gdi.GetDIBits(memory, bitmap, 0, height, pixels.ctypes.data, ctypes.byref(header), 0)
        return pixels[:, :, :3].copy()
    finally:
        _gdi.SelectObject(memory, before)
        _gdi.DeleteObject(bitmap)
        _gdi.DeleteDC(memory)
        _user.ReleaseDC(None, screen)


class Screen:
    """Живая игра. Снимок всегда свежий, секунда не важна."""

    def __init__(self) -> None:
        self._window: int | None = None
        self._size = (0, 0)

    def corner_at(self, second: float) -> np.ndarray:
        """Угол с мини-картой сейчас."""
        _user.SetThreadDpiAwarenessContext(_EACH_MONITOR)
        if not self._window or not _user.IsWindow(self._window):
            self._window = _find_window()
        if not self._window:
            raise GameClosed
        if _user.IsIconic(self._window):
            raise GameHidden
        area, origin = wintypes.RECT(), wintypes.POINT()
        _user.GetClientRect(self._window, ctypes.byref(area))
        _user.ClientToScreen(self._window, ctypes.byref(origin))
        if (area.right, area.bottom) != self._size:
            self._size = area.right, area.bottom
            log.info("Окно игры %dx%d", *self._size)
        left, top, width, height = corner_box(area.right, area.bottom)
        if width < 1 or height < 1 or not self._open(origin.x + left, origin.y + top, width, height):
            raise GameHidden
        return fit_corner(_copy(origin.x + left, origin.y + top, width, height))

    def _open(self, left: int, top: int, width: int, height: int) -> bool:
        points = (wintypes.POINT(round(left + width * x), round(top + height * y)) for x, y in _POINTS)
        return all(_user.GetAncestor(_user.WindowFromPoint(at), _TOP_WINDOW) == self._window for at in points)

    def close(self) -> None:
        self._window = None
