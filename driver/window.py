# ATLAS - Приложение водителя: окно
"""
Окно - страница `ui/` в WebView2. Здесь её связь с распознаванием: что показывать водителю и что
делают кнопки.
"""
from __future__ import annotations

import base64
import json
import os
import threading
from pathlib import Path

import clr
import cv2
import webview

from driver.files import GAME_MAP, ICON, ROADS, find
from driver.frame import is_seen, remove_title_bar
from driver.page import build_page
from driver.player import Player, Shot, State
from driver.video import Video, VideoError
from locator.gamemap import load_map
from locator.pointer import Pointer
from locator.roads import Roads
from locator.tracker import Tracker

clr.AddReference("System.Windows.Forms")
clr.AddReference("System.Drawing")

from System import Action  # noqa: E402
from System.Drawing import Color, Rectangle  # noqa: E402
from System.Drawing.Drawing2D import ColorBlend, LinearGradientBrush  # noqa: E402
from System.Windows.Forms import FormWindowState, Padding  # noqa: E402

TITLE = "ATLAS Водитель"

_SIZE, _SMALLEST = (980, 640), (760, 540)
_BACKGROUND = "#f4f4f9"

# Цветная полоса над шапкой: высота и цвета
_STRIP = 3
_LINE = (
    (0.0, "#ffbf3c"), (0.18, "#ff7d2e"), (0.35, "#ec4a6e"), (0.52, "#8a3fd1"),
    (0.68, "#1673b0"), (0.82, "#16b8a0"), (1.0, "#16b8a0"),
)

# Без собственных обращений WebView2 в сеть: обновлений и отчётов
_QUIET = "--disable-background-networking --disable-component-update --disable-domain-reliability --no-pings"

# Сколько секунд без места надпись остаётся прежней
_PATIENCE = 1.0
_SCREENS = {
    State.FOUND: "on", State.SEARCHING: "search", State.HIDDEN: "lost",
    State.ENDED: "game", State.FAILED: "fail",
}


class _Buttons:
    """Всё, что странице разрешено вызывать у программы."""

    def __init__(self, window: Window) -> None:
        self._window = window

    def start(self) -> None:
        self._window.start()

    def stop(self) -> None:
        self._window.stop()

    def look(self, on: bool) -> None:
        self._window.looking = bool(on)

    def minimize(self) -> None:
        self._window.set_state(FormWindowState.Minimized)

    def maximize(self) -> None:
        self._window.set_state(FormWindowState.Maximized)

    def close(self) -> None:
        self._window.close()


class Window:
    def __init__(self, record: Path | None) -> None:
        self.looking = False
        self._handle = 0
        self._record = record
        self._game = load_map(find(GAME_MAP))
        self._roads = Roads(find(ROADS))
        self._player: Player | None = None
        # Номер показа: снимки прошлых показов не принимаются
        self._run = 0
        self._found = 0.0
        self._lock = threading.Lock()

        self._window = webview.create_window(
            TITLE, html="", js_api=_Buttons(self), width=_SIZE[0], height=_SIZE[1],
            min_size=_SMALLEST, background_color=_BACKGROUND,
        )
        self._window.events.before_show += self._prepare
        self._window.events.maximized += lambda: self._call("full", True)
        self._window.events.restored += lambda: self._call("full", False)
        self._window.events.closing += self.stop

    def show(self) -> None:
        """Открывает окно и ждёт, пока его закроют."""
        os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = " ".join(
            filter(None, (os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"), _QUIET))
        )
        webview.start(gui="edgechromium", icon=str(find(ICON)))

    # --- Окно ---

    def _prepare(self) -> None:
        form = self._window.native
        strip = round(_STRIP * form.DeviceDpi / 96)
        form.Padding = Padding(0, strip, 0, 0)
        form.Paint += lambda sender, event: self._paint_line(form, event, strip)
        form.Resize += lambda sender, event: form.Invalidate(Rectangle(0, 0, form.ClientSize.Width, strip))
        self._handle = form.Handle.ToInt64()
        remove_title_bar(self._handle, strip)
        form.webview.CoreWebView2InitializationCompleted += self._load

    def _load(self, sender, event) -> None:
        settings = sender.CoreWebView2.Settings
        settings.IsNonClientRegionSupportEnabled = True
        settings.IsZoomControlEnabled = False
        settings.IsPinchZoomEnabled = False
        settings.IsReputationCheckingRequired = False
        # Настройки действуют только на страницу, загруженную после них
        sender.CoreWebView2.NavigateToString(build_page())

    @staticmethod
    def _paint_line(form, event, strip: int) -> None:
        width = form.ClientSize.Width
        if width <= 0:
            return
        blend = ColorBlend(len(_LINE))
        blend.Positions = [at for at, _ in _LINE]
        blend.Colors = [Color.FromArgb(255, *bytes.fromhex(color[1:])) for _, color in _LINE]
        area = Rectangle(0, 0, width, strip)
        brush = LinearGradientBrush(area, Color.White, Color.White, 0.0)
        brush.InterpolationColors = blend
        event.Graphics.FillRectangle(brush, area)
        brush.Dispose()

    def set_state(self, state: FormWindowState) -> None:
        """Включает вид окна; второй раз тот же вид - обычный размер."""
        form = self._window.native

        def change() -> None:
            form.WindowState = FormWindowState.Normal if form.WindowState == state else state

        form.BeginInvoke(Action(change))

    def close(self) -> None:
        form = self._window.native
        form.BeginInvoke(Action(form.Close))

    def _call(self, name: str, value) -> None:
        self._window.run_js(f"window.atlas && atlas.{name}({json.dumps(value, ensure_ascii=False)})")

    # --- Показ на карте ---

    def start(self) -> None:
        self.stop()
        with self._lock:
            run = self._run
            try:
                video = Video(self._record) if self._record else None
            except VideoError:
                video = None
            if video:
                self._found = -_PATIENCE
                pointer = Pointer(self._roads)
                self._player = Player(video, Tracker(self._game), lambda shot: self._show(run, pointer, shot))
                self._player.start()
        if not video and run == self._run:
            self._call("update", {"screen": "game"})

    def stop(self) -> None:
        with self._lock:
            self._run += 1
            if self._player:
                self._player.stop()
            self._player = None

    def _show(self, run: int, pointer: Pointer, shot: Shot) -> None:
        if run != self._run:
            return
        message: dict = {"screen": _SCREENS[shot.state], "seen": is_seen(self._handle)}
        if shot.place:
            self._found = shot.second
            x, y = pointer.update(shot.place, shot.second)
            message["place"] = {
                "x": round(x, 2), "y": round(y, 2), "heading": shot.place.heading, "second": shot.second,
            }
        elif shot.corner is not None and shot.second - self._found < _PATIENCE:
            message["screen"] = "on"
        if self.looking and shot.corner is not None:
            data = cv2.imencode(".jpg", shot.corner)[1].tobytes()
            message["corner"] = "data:image/jpeg;base64," + base64.b64encode(data).decode()
        self._call("update", message)
