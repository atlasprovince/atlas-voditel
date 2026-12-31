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
import time
from pathlib import Path

import clr
import cv2
import webview

from driver import account, journal, site, update
from driver.account import Account
from driver.files import ICON, ROADS, find
from driver.frame import is_seen, remove_title_bar
from driver.gamemap import load_game_map
from driver.journal import log
from driver.link import Login, Sender, Spot, Status
from driver.page import build_page
from driver.player import Player, Shot, State
from driver.screen import Screen
from driver.video import Video, VideoError
from locator.pointer import Pointer
from locator.roads import Roads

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

# Сколько секунд окно ждёт первой отрисовки страницы
_WAIT = 5.0

# Сколько секунд без места надпись остаётся прежней
_PATIENCE = 1.0
_SCREENS = {
    State.FOUND: "on", State.SEARCHING: "search", State.HIDDEN: "lost",
    State.COVERED: "covered", State.CLOSED: "game", State.NO_MAP: "nomap", State.FAILED: "fail",
}


# Экран, когда место есть, - по ответу сайта
_ANSWERS = {
    Status.NEW: "search", Status.IDLE: "idle", Status.ON_TRIP: "on", Status.OFFLINE: "net",
}


class _Buttons:
    """Всё, что странице разрешено вызывать у программы."""

    def __init__(self, window: Window) -> None:
        self._window = window

    def ready(self) -> None:
        self._window.ready()

    def login(self) -> None:
        self._window.login()

    def open_site(self) -> None:
        self._window.open_site()

    def leave(self) -> None:
        self._window.leave()

    def start(self) -> None:
        self._window.start()

    def stop(self) -> None:
        self._window.stop()

    def report(self) -> None:
        self._window.report()

    def update(self) -> None:
        self._window.update()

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
        self._roads = Roads(find(ROADS))
        self._account = None if record else account.load()
        self._login: Login | None = None
        self._sender: Sender | None = None
        self._player: Player | None = None
        # Номер показа: снимки прошлых показов не принимаются
        self._run = 0
        self._found = 0.0
        self._state: State | None = None
        self._release: update.Release | None = None
        self._lock = threading.Lock()
        self._curtain = threading.Timer(_WAIT, self.reveal)
        self._curtain.daemon = True

        self._window = webview.create_window(
            TITLE, html="", js_api=_Buttons(self), width=_SIZE[0], height=_SIZE[1],
            min_size=_SMALLEST, background_color=_BACKGROUND,
        )
        self._window.events.before_show += self._prepare
        self._window.events.maximized += lambda: self._call("full", True)
        self._window.events.restored += lambda: self._call("full", False)
        self._window.events.closing += self._leave

    def show(self) -> None:
        """Открывает окно и ждёт, пока его закроют."""
        os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = " ".join(
            filter(None, (os.environ.get("WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"), _QUIET))
        )
        webview.start(gui="edgechromium", icon=str(find(ICON)))

    # --- Окно ---

    def _prepare(self) -> None:
        form = self._window.native
        # Окно прозрачно, пока страница не нарисована, но не дольше `_WAIT`
        form.Opacity = 0
        self._curtain.start()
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

    def ready(self) -> None:
        if self._account:
            self._call("enter", self._account.nick)
            threading.Thread(target=self._check, daemon=True).start()
        threading.Thread(target=self._look_for_update, daemon=True).start()
        self.reveal()

    def reveal(self) -> None:
        self._curtain.cancel()
        form = self._window.native
        form.BeginInvoke(Action(lambda: setattr(form, "Opacity", 1)))

    def set_state(self, state: FormWindowState) -> None:
        """Включает вид окна; второй раз тот же вид - обычный размер."""
        form = self._window.native

        def change() -> None:
            form.WindowState = FormWindowState.Normal if form.WindowState == state else state

        form.BeginInvoke(Action(change))

    def _leave(self) -> None:
        self._curtain.cancel()
        self._cancel_login()
        self.stop()

    def close(self) -> None:
        form = self._window.native
        form.BeginInvoke(Action(form.Close))

    def _call(self, name: str, value) -> None:
        self._window.run_js(f"window.atlas && atlas.{name}({json.dumps(value, ensure_ascii=False)})")

    # --- Обновление и помощь ---

    def _look_for_update(self) -> None:
        self._release = update.find()
        if self._release:
            log.info("Есть версия %s", self._release.version)
            self._call("news", self._release.version)

    def update(self) -> None:
        if not self._release:
            return
        self.stop()
        try:
            update.install(self._release, lambda share: self._call("progress", round(share, 2)))
        except OSError as error:
            log.warning("Обновление не вышло: %s", error)
            self._call("show", {"screen": "noupdate", "code": ""})
            return
        self.close()

    def report(self) -> None:
        path = journal.save_report()
        self._call("reported", path.name)
        journal.reveal(path)

    # --- Вход ---

    def login(self) -> None:
        # С записью сайт не нужен: места из неё никуда не отправляются
        if self._record:
            self._call("enter", "Запись")
            return
        self._cancel_login()
        self._login = Login(lambda name, code: self._call("show", {"screen": name, "code": code}), self._enter)
        self._login.start()

    def open_site(self) -> None:
        if self._login:
            self._login.open_page()

    def _enter(self, owner: Account) -> None:
        account.save(owner)
        self._account = owner
        log.info("Вход выполнен")
        self._call("enter", owner.nick)

    def _cancel_login(self) -> None:
        if self._login:
            self._login.stop()
        self._login = None

    def leave(self) -> None:
        """Выйти или передумать входить."""
        self._cancel_login()
        self.stop()
        self._account = None
        if not self._record:
            account.forget()

    def _check(self) -> None:
        """Годится ли сохранённый ключ."""
        owner = self._account
        try:
            me = site.me(owner.key)
        except site.Offline:
            return
        except (site.KeyRejected, site.NotListed) as error:
            self._dismiss("login" if isinstance(error, site.KeyRejected) else "closed")
            return
        if me.outdated or not me.allowed:
            self._dismiss("old" if me.outdated else "closed")
        elif me.nick != owner.nick:
            self._account = Account(owner.key, me.nick)
            account.save(self._account)
            self._call("nick", me.nick)

    def _dismiss(self, name: str) -> None:
        """Сайт больше не пускает: показ выключается. Ключ забывается, только если он отключён."""
        log.info("Сайт не пускает: %s", name)
        self.stop()
        if name == "login":
            self.leave()
        self._call("show", {"screen": name, "code": ""})

    # --- Показ на карте ---

    def start(self) -> None:
        self.stop()
        with self._lock:
            run = self._run
            self._found, self._state = -_PATIENCE, None
            log.info("Показ включён")
            pointer = Pointer(self._roads)
            if self._account:
                self._sender = Sender(self._account.key)
                self._sender.start()
            self._player = Player(self._source(), load_game_map, lambda shot: self._show(run, pointer, shot))
            self._player.start()

    def _source(self) -> Screen | Video:
        """Игра, а для проверок - запись, переданная при запуске."""
        try:
            return Video(self._record) if self._record else Screen()
        except VideoError:
            return Screen()

    def stop(self) -> None:
        with self._lock:
            self._run += 1
            if self._player:
                self._player.stop()
            self._player = None
            if self._sender:
                self._sender.stop()
            self._sender = None

    def _show(self, run: int, pointer: Pointer, shot: Shot) -> None:
        if run != self._run:
            return
        sender = self._sender
        if sender and sender.status in (Status.REJECTED, Status.NOT_LISTED):
            self._dismiss("login" if sender.status is Status.REJECTED else "closed")
            return
        if shot.state is not self._state:
            self._state = shot.state
            log.info("%s, опоздание %.2f с", shot.state.name, shot.delay)
        if shot.corner is not None:
            journal.keep(shot.corner, shot.state.name)
        message: dict = {"screen": _SCREENS[shot.state], "seen": is_seen(self._handle)}
        if shot.place:
            self._found = shot.second
            x, y = pointer.update(shot.place, shot.second)
            message["place"] = {
                "x": round(x, 2), "y": round(y, 2), "heading": shot.place.heading, "second": shot.second,
            }
            if sender:
                sender.put(Spot(x, y, shot.place.heading, pointer.on_road, time.monotonic()))
        elif shot.corner is not None and shot.second - self._found < _PATIENCE:
            message["screen"] = "on"
        if sender and message["screen"] == "on":
            message["screen"] = _ANSWERS[sender.status]
        if self.looking and shot.corner is not None:
            data = cv2.imencode(".jpg", shot.corner)[1].tobytes()
            message["corner"] = "data:image/jpeg;base64," + base64.b64encode(data).decode()
        self._call("update", message)
