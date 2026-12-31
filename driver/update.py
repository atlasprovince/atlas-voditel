# ATLAS - Приложение водителя: обновление
"""
Новая версия берётся со страницы выпусков открытого кода. Установщик запускается, только если его
отпечаток совпал с тем, что назвал GitHub.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import urllib.request
from dataclasses import dataclass

from driver.gamemap import FOLDER
from driver.version import VERSION, older

RELEASES = "https://api.github.com/repos/atlasprovince/atlas-voditel/releases/latest"
_FILES = "https://github.com/atlasprovince/atlas-voditel/releases/download/"

_TIMEOUT = 20
_LIMIT = 300_000_000
_PIECE = 1_000_000


@dataclass(frozen=True)
class Release:
    version: str
    address: str
    size: int
    digest: str


def find() -> Release | None:
    """Выпуск новее этой программы; нет его или нет сети - `None`."""
    request = urllib.request.Request(RELEASES, headers={"User-Agent": f"AtlasDriver/{VERSION}"})
    try:
        with urllib.request.urlopen(request, timeout=_TIMEOUT) as answer:
            data = json.loads(answer.read(_PIECE))
        version = str(data["tag_name"]).removeprefix("v")
        if not older(VERSION, version):
            return None
        file = next(item for item in data["assets"] if item["name"].endswith(".exe"))
        kind, _, value = str(file.get("digest") or "").partition(":")
        address = str(file["browser_download_url"])
        if kind != "sha256" or not address.startswith(_FILES):
            return None
        return Release(version, address, int(file["size"]), value)
    except (OSError, ValueError, KeyError, TypeError, StopIteration):
        return None


def install(release: Release, progress) -> None:
    """Скачивает установщик и запускает его; `progress` получает долю скачанного. Не вышло - `OSError`."""
    FOLDER.mkdir(parents=True, exist_ok=True)
    path = FOLDER / "update.exe"
    digest, done = hashlib.sha256(), 0
    request = urllib.request.Request(release.address, headers={"User-Agent": f"AtlasDriver/{VERSION}"})
    with urllib.request.urlopen(request, timeout=_TIMEOUT) as answer, path.open("wb") as file:
        while piece := answer.read(_PIECE):
            done += len(piece)
            if done > _LIMIT:
                break
            file.write(piece)
            digest.update(piece)
            progress(min(done / max(release.size, 1), 1.0))
    if done != release.size or digest.hexdigest() != release.digest:
        path.unlink(missing_ok=True)
        raise OSError("Установщик скачался не целиком")
    subprocess.Popen([str(path), "/SILENT", "/NORESTART"])
