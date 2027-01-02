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
import webbrowser
from pathlib import Path

import clr
import cv2
import webview

from driver import account, journal, site, update
from driver.account import Account
from driver.files import ICON, find
from driver.frame import is_seen, remove_title_bar
from driver.journal import log
from driver.link import REFUSALS, Follower, Login, Sender, Spot, Status
from driver.maps import load_atlas, load_game_map, refresh_atlas
from driver.page import build_page
from driver.player import Player, Shot, State
from driver.screen import Screen
from driver.trip import Guide
from driver.video import Video, VideoError
from locator.gamemap import GameMap
from locator.pointer import Pointer

clr.AddReference("System.Windows.Forms")
clr.AddReference("System.Drawing")

from System import Action  # noqa: E402
from System.Drawing import Color, Rectangle  # noqa: E402
from System.Drawing.Drawing2D import ColorBlend, LinearGradientBrush  # noqa: E402
from System.Windows.Forms import FormWindowState, Padding  # noqa: E402

TITLE = "ATLAS Водитель"

_SIZE, _SMALLEST = (1080, 680), (900, 560)
_BACKGROUND = "#f4f4f9"

# Цветная полоса над шапкой: высота и цвета - холдинга до входа и автобусов после. Верхнюю точку закрывает рамка
# Windows. Высота всегда чётная: под нечётной Windows рисует страницу на точку выше, поверх полосы
_STRIP = 4
_LINES = {
    "": (
        (0.0, "#ffbf3c"), (0.18, "#ff7d2e"), (0.35, "#ec4a6e"), (0.52, "#8a3fd1"),
        (0.68, "#1673b0"), (0.82, "#16b8a0"), (1.0, "#16b8a0"),
    ),
    "bus": ((0.0, "#3dd4a9"), (0.5, "#019ac3"), (1.0, "#385493")),
}

# Без собственных обращений WebView2 в сеть: обновлений и отчётов
_QUIET = "--disable-background-networking --disable-component-update --disable-domain-reliability --no-pings"

# Сколько секунд окно ждёт первой отрисовки страницы
_WAIT = 5.0

# Сколько секунд закрытая программа ждёт, пока сайт узнает, что показ выключен
_PARTING = 3.0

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

# Экран, когда сайт больше не пускает
_REFUSED = {Status.REJECTED: "login", Status.NOT_LISTED: "closed", Status.OUTDATED: "old"}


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

    def open_shift(self) -> None:
        webbrowser.open(site.ADDRESS + "/shift")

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

    def paint(self, firm: str) -> None:
        self._window.paint(firm)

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
        self._firm = ""
        self._record = record
        self._atlas = load_atlas()
        self._account = None if record else account.load()
        self._login: Login | None = None
        self._guide = Guide()
        if self._atlas:
            self._guide.learn(self._atlas.roads)
        self._follower: Follower | None = None
        self._sender: Sender | None = None
        # Прошлая отправка: ещё говорит сайту, что показ выключен
        self._parting: Sender | None = None
        self._player: Player | None = None
        self._pointer: Pointer | None = None
        # Номер показа: снимки прошлых показов не принимаются
        self._run = 0
        self._found = 0.0
        self._state: State | None = None
        self._release: update.Release | None = None
        # Рейс, маршрут которого у страницы уже есть
        self._route = ""
        self._lock = threading.Lock()
        self._atlas_lock = threading.Lock()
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
        if self._parting:
            self._parting.join(_PARTING)

    # --- Окно ---

    def _prepare(self) -> None:
        form = self._window.native
        # Окно прозрачно, пока страница не нарисована, но не дольше `_WAIT`
        form.Opacity = 0
        self._curtain.start()
        strip = 2 * round(_STRIP * form.DeviceDpi / 192)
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
        sender.CoreWebView2.NavigateToString(build_page(self._atlas.picture if self._atlas else ""))

    def paint(self, firm: str) -> None:
        """Цвета полосы над шапкой."""
        self._firm = firm if firm in _LINES else ""
        form = self._window.native
        form.BeginInvoke(Action(form.Invalidate))

    def _paint_line(self, form, event, strip: int) -> None:
        width = form.ClientSize.Width
        if width <= 0:
            return
        line = _LINES[self._firm]
        blend = ColorBlend(len(line))
        blend.Positions = [at for at, _ in line]
        blend.Colors = [Color.FromArgb(255, *bytes.fromhex(color[1:])) for _, color in line]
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
        self._unfollow()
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
        self._take_atlas(owner.key)
        self._follow()

    def _cancel_login(self) -> None:
        if self._login:
            self._login.stop()
        self._login = None

    def leave(self) -> None:
        """Выйти или передумать входить."""
        self._cancel_login()
        self._unfollow()
        self.stop()
        self._account = None
        if not self._record:
            account.forget()

    def _check(self) -> None:
        """Годится ли сохранённый ключ; годится или нет связи - начинает следить за рейсом."""
        owner = self._account
        try:
            me = site.me(owner.key)
        except site.Offline:
            self._follow()
            return
        except (site.KeyRejected, site.NotListed) as error:
            self._dismiss(Status.REJECTED if isinstance(error, site.KeyRejected) else Status.NOT_LISTED)
            return
        if me.outdated or not me.allowed:
            self._dismiss(Status.OUTDATED if me.outdated else Status.NOT_LISTED)
            return
        if me.nick != owner.nick:
            self._account = Account(owner.key, me.nick)
            account.save(self._account)
            self._call("nick", me.nick)
        self._take_atlas(owner.key)
        self._follow()

    def _dismiss(self, status: Status) -> None:
        """Сайт больше не пускает: показ выключается. Ключ забывается, только если он отключён."""
        log.info("Сайт не пускает: %s", status.name)
        self._unfollow()
        self.stop()
        if status is Status.REJECTED:
            self.leave()
        self._call("show", {"screen": _REFUSED[status], "code": ""})

    def _take_atlas(self, key: str) -> None:
        """Новая карта ATLAS с сайта - окну и рейсу. Просят её и вход, и показ: второй ждёт первого."""
        with self._atlas_lock:
            if not refresh_atlas(key):
                return
            self._atlas = load_atlas()
            self._guide.learn(self._atlas.roads)
            self._call("ground", self._atlas.picture)

    # --- Рейс ---

    def _follow(self) -> None:
        self._unfollow()
        owner = self._account
        if owner:
            self._follower = Follower(owner.key, self._guide, self._tell_trip, self._dismiss)
            self._follower.start()

    def _unfollow(self) -> None:
        if self._follower:
            self._follower.stop()
        self._follower = None
        self._guide.clear()
        self._route = ""

    def _tell_trip(self) -> None:
        """Рейс - странице; маршрут - один раз."""
        if self._guide.have != self._route:
            self._route = self._guide.have
            self._call("route", self._guide.route())
        self._call("trip", self._guide.view())

    # --- Показ на карте ---

    def start(self) -> None:
        self.stop()
        with self._lock:
            run = self._run
            self._found, self._state = -_PATIENCE, None
            log.info("Показ включён")
            key = self._account.key if self._account else ""
            if key:
                self._sender = Sender(key)
                self._sender.start()
            self._player = Player(
                self._source(), lambda: self._load_maps(run, key), lambda shot: self._show(run, shot),
            )
            self._player.start()

    def _load_maps(self, run: int, key: str) -> GameMap:
        """Карты для показа; нет какой-то - `OSError`."""
        if key and not self._atlas:
            self._take_atlas(key)
        if not self._atlas:
            raise OSError("Карты ATLAS нет")
        pointer = Pointer(self._atlas.roads)
        with self._lock:
            if run == self._run:
                self._pointer = pointer
        return load_game_map(key)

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
                self._parting = self._sender
            self._sender = None

    def _show(self, run: int, shot: Shot) -> None:
        if run != self._run:
            return
        sender = self._sender
        if sender and sender.status in REFUSALS:
            self._dismiss(sender.status)
            return
        if shot.state is not self._state:
            self._state = shot.state
            log.info("%s, опоздание %.2f с", shot.state.name, shot.delay)
        if shot.corner is not None:
            journal.keep(shot.corner, shot.state.name)
        message: dict = {"screen": _SCREENS[shot.state], "seen": is_seen(self._handle)}
        if shot.place:
            self._found = shot.second
            x, y = self._pointer.update(shot.place, shot.second)
            message["place"] = {
                "x": round(x, 2), "y": round(y, 2), "heading": shot.place.heading, "second": shot.second,
            }
            self._guide.move(x, y)
            if sender:
                sender.put(Spot(x, y, shot.place.heading, self._pointer.on_road, time.monotonic()))
        elif shot.corner is not None and shot.second - self._found < _PATIENCE:
            message["screen"] = "on"
        if sender and message["screen"] == "on":
            message["screen"] = _ANSWERS[sender.status]
        if self.looking and shot.corner is not None:
            data = cv2.imencode(".jpg", shot.corner)[1].tobytes()
            message["corner"] = "data:image/jpeg;base64," + base64.b64encode(data).decode()
        message["trip"] = self._guide.view()
        self._call("update", message)
