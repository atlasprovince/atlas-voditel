# ATLAS - Приложение водителя: ключ
"""
Ключ программы на сайте и ник водителя. На диске - под шифром Windows: прочитать его может только тот
же пользователь на том же компьютере.
"""
from __future__ import annotations

import ctypes
import json
from ctypes import wintypes
from dataclasses import asdict, dataclass

from driver.gamemap import FOLDER

_FILE = FOLDER / "account.dat"
_NO_WINDOWS = 0x1


@dataclass(frozen=True)
class Account:
    key: str
    nick: str


class _Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


_crypt = ctypes.WinDLL("crypt32")
_free = ctypes.WinDLL("kernel32").LocalFree
_free.argtypes = [ctypes.c_void_p]


def _convert(function, data: bytes) -> bytes:
    """`CryptProtectData` или `CryptUnprotectData`: у обеих одни параметры."""
    buffer = ctypes.create_string_buffer(data, len(data))
    given, made = _Blob(len(data), ctypes.cast(buffer, ctypes.POINTER(ctypes.c_char))), _Blob()
    if not function(ctypes.byref(given), None, None, None, None, _NO_WINDOWS, ctypes.byref(made)):
        raise OSError("Windows не приняла данные ключа")
    try:
        return ctypes.string_at(made.data, made.size)
    finally:
        _free(made.data)


def load() -> Account | None:
    try:
        return Account(**json.loads(_convert(_crypt.CryptUnprotectData, _FILE.read_bytes())))
    except (OSError, ValueError, TypeError):
        return None


def save(account: Account) -> None:
    FOLDER.mkdir(parents=True, exist_ok=True)
    _FILE.write_bytes(_convert(_crypt.CryptProtectData, json.dumps(asdict(account)).encode()))


def forget() -> None:
    _FILE.unlink(missing_ok=True)
