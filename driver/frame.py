# ATLAS - Приложение водителя: рамка окна
"""
Обычное окно Windows без верхней полосы: её рисует страница, остальная рамка - от Windows.
"""
from __future__ import annotations

import ctypes
from collections.abc import Callable
from ctypes import wintypes

# Числа из заголовков Windows: сообщения окну, части рамки, свойства окна
_NCCALCSIZE, _NCHITTEST = 0x0083, 0x0084
_CHANGING, _CHANGED = 0x0046, 0x0047
_KEEP_BOUNDS = 0x0001 | 0x0002
_TOP, _TOP_LEFT, _TOP_RIGHT = 12, 13, 14
_FRAME_HEIGHT, _FRAME_PADDING = 33, 92
_CORNERS, _ROUND = 33, 2
_TOP_WINDOW = 2
_KEEP_PLACE_AND_REDRAW = _KEEP_BOUNDS | 0x0004 | 0x0010 | 0x0020

_LRESULT = ctypes.c_ssize_t
_PROC = ctypes.WINFUNCTYPE(
    _LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
    ctypes.c_size_t, ctypes.c_size_t,
)
_user = ctypes.WinDLL("user32")
_common = ctypes.WinDLL("comctl32")
_common.SetWindowSubclass.argtypes = [wintypes.HWND, _PROC, ctypes.c_size_t, ctypes.c_size_t]
_common.DefSubclassProc.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_common.DefSubclassProc.restype = _LRESULT
_user.IsZoomed.argtypes = _user.IsIconic.argtypes = _user.GetDpiForWindow.argtypes = [wintypes.HWND]
_user.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_user.WindowFromPoint.argtypes, _user.WindowFromPoint.restype = [wintypes.POINT], wintypes.HWND
_user.GetAncestor.argtypes, _user.GetAncestor.restype = [wintypes.HWND, wintypes.UINT], wintypes.HWND
_user.SetWindowPos.argtypes = [wintypes.HWND, wintypes.HWND] + [ctypes.c_int] * 4 + [wintypes.UINT]


class _Position(ctypes.Structure):
    _fields_ = [
        ("window", wintypes.HWND), ("after", wintypes.HWND), ("x", ctypes.c_int), ("y", ctypes.c_int),
        ("width", ctypes.c_int), ("height", ctypes.c_int), ("flags", wintypes.UINT),
    ]


# Ссылки на функции, адреса которых отданы Windows: без них функции удалит сборщик мусора
_kept: list[Callable] = []


def _signed(word: int) -> int:
    return ctypes.c_short(word & 0xFFFF).value


def is_seen(handle: int) -> bool:
    """Видно ли окно хоть частично: проверяет сетку точек."""
    if _user.IsIconic(handle):
        return False
    rect = wintypes.RECT()
    _user.GetWindowRect(handle, ctypes.byref(rect))
    parts = (0.1, 0.3, 0.5, 0.7, 0.9)
    points = (
        wintypes.POINT(
            round(rect.left + (rect.right - rect.left) * across), round(rect.top + (rect.bottom - rect.top) * down),
        )
        for across in parts for down in parts
    )
    return any(_user.GetAncestor(_user.WindowFromPoint(point), _TOP_WINDOW) == handle for point in points)


def remove_title_bar(handle: int, strip: int) -> None:
    """Вызывать из потока окна. `strip` - высота полоски сверху, за которую тянут край."""
    usual, returning = True, False

    def thickness() -> int:
        dpi = _user.GetDpiForWindow(handle)
        return sum(_user.GetSystemMetricsForDpi(part, dpi) for part in (_FRAME_HEIGHT, _FRAME_PADDING))

    def handle_message(window, message, wide, long, _id, _data) -> int:
        nonlocal usual, returning
        # .NET при возврате к обычному размеру прибавляет высоту полосы: размер не даём менять
        if message == _CHANGED:
            before, usual = usual, not (_user.IsZoomed(window) or _user.IsIconic(window))
            returning = usual and not before
            try:
                return _common.DefSubclassProc(window, message, wide, long)
            finally:
                returning = False
        if message == _CHANGING and returning:
            ctypes.cast(long, ctypes.POINTER(_Position))[0].flags |= _KEEP_BOUNDS
        if message == _NCCALCSIZE and wide:
            area = ctypes.cast(long, ctypes.POINTER(wintypes.RECT))
            top = area[0].top
            result = _common.DefSubclassProc(window, message, wide, long)
            # Развёрнутое окно выходит за экран на толщину рамки
            area[0].top = top + (thickness() if _user.IsZoomed(window) else 0)
            return result
        if message == _NCHITTEST and not _user.IsZoomed(window):
            rect = wintypes.RECT()
            _user.GetWindowRect(window, ctypes.byref(rect))
            x, y = _signed(long), _signed(long >> 16)
            if rect.top <= y < rect.top + strip:
                side = 2 * thickness()
                return _TOP_LEFT if x < rect.left + side else _TOP_RIGHT if x >= rect.right - side else _TOP
        return _common.DefSubclassProc(window, message, wide, long)

    proc = _PROC(handle_message)
    _kept.append(proc)
    _common.SetWindowSubclass(handle, proc, 1, 0)
    corners = ctypes.c_int(_ROUND)
    ctypes.WinDLL("dwmapi").DwmSetWindowAttribute(
        wintypes.HWND(handle), _CORNERS, ctypes.byref(corners), ctypes.sizeof(corners),
    )
    _user.SetWindowPos(handle, None, 0, 0, 0, 0, _KEEP_PLACE_AND_REDRAW)
