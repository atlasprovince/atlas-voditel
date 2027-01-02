// ATLAS - Приложение водителя: страница окна
"use strict";

const $ = (id) => document.getElementById(id);
const LOGO = document.querySelector(".bar img").src;

// --- Настройки карты ---

// Сторона карты в её единицах; приближения - точек окна на единицу
const SIZE = 1080;
const ZOOMS = [1.5, 2.2, 3.3, 5, 7.5];
// Высота окна под нижней панелью и ширина под списком остановок, точек
const PANEL = 130, SIDE = 308;
// Поле вокруг карты, точек
const AIR = 34;
// Дальше этого от прошлого снимка маркер ставится сразу, без хода; единиц карты
const JUMP = 40;
// Отставание показа от снимков, секунд; должно быть больше промежутка между ними
const DELAY = 0.35;

// --- Экраны ---

const NEXT = `
    <svg class="next" viewBox="0 0 24 24"><path d="M9 5l7 7-7 7"/></svg>`;
const BUS = `
    <svg viewBox="0 0 24 24">
        <rect x="4" y="3" width="16" height="15" rx="3"/>
        <path d="M4 11h16M8 18v2.5M16 18v2.5M8 14.7h.01M16 14.7h.01"/>
    </svg>`;
const TAXI = `
    <svg viewBox="0 0 24 24">
        <path d="M4 16v-3.5L6.2 7.6A2 2 0 0 1 8 6.5h8a2 2 0 0 1 1.8 1.1l2.2 4.9V16"/>
        <path d="M4 12.5h16M4 16h16M6.5 16v2.5M17.5 16v2.5M10 6.5v-3h4v3"/>
    </svg>`;

const card = (inside) => `<div class="login"><div class="box">${inside}</div></div>`;
const company = (mark, icon, name, kind, soon = false) => `
    <button class="pick" data-do="enter" ${soon ? "disabled" : ""}>
        <i class="${mark}">${icon}</i>
        <div><b>${name}</b><span>${kind}</span></div>
        ${soon ? '<em>Скоро</em>' : NEXT}
    </button>`;

const SCREENS = {
    login: card(`
        <img src="${LOGO}" alt="">
        <h1>Вход для водителей</h1>
        <p>Выбери, где работаешь, - откроется сайт</p>
        ${company("bus", BUS, "ЧАТП «Атлас»", "Автобусы")}
        ${company("taxi", TAXI, "ATLAS TAXI", "Такси", true)}`),
    connect: card(`
        <div class="spin"></div>
        <h1>Связываюсь с сайтом</h1>
        <p>Сейчас он откроется в браузере</p>`),
    wait: card(`
        <h1>Подтверди вход на сайте</h1>
        <p>Код на сайте должен быть такой же. Сверь и нажми там «Подключить»</p>
        <div class="code" id="code"></div>
        <div class="row">
            <button class="btn calm" data-do="leave">Назад</button>
            <button class="btn main" data-do="site">Открыть сайт ещё раз</button>
        </div>`),
    nosite: card(`
        <h1>Нет связи с сайтом</h1>
        <p>Проверь интернет и попробуй ещё раз</p>
        <div class="row">
            <button class="btn calm" data-do="leave">Назад</button>
            <button class="btn main" data-do="enter">Ещё раз</button>
        </div>`),
    closed: card(`
        <h1>Пока закрытый тест</h1>
        <p>Программа открыта участникам теста. Скоро откроем всем</p>
        <button class="btn calm" data-do="back">Понятно</button>`),
    old: card(`
        <h1>Нужна новая версия</h1>
        <p>Эта больше не подходит. Обновление займёт минуту</p>
        <button class="btn main" data-do="update">Обновить</button>`),
    updating: card(`
        <div class="spin"></div>
        <h1>Обновляю программу</h1>
        <p>Скачано <span id="progress">0</span>%. Потом она откроется сама</p>`),
    noupdate: card(`
        <h1>Обновить не вышло</h1>
        <p>Проверь интернет и попробуй ещё раз</p>
        <div class="row">
            <button class="btn calm" data-do="back">Позже</button>
            <button class="btn main" data-do="update">Ещё раз</button>
        </div>`),
};

// Состояния после входа: цвет и надпись в шапке, что сказать водителю, кнопка
const START = '<button class="btn main" data-do="start">Показать меня</button>';
const AGAIN = '<button class="btn main" data-do="start">Ещё раз</button>';
const SHIFT = '<button class="btn main" data-do="shift">Открыть смену</button>';
const STATES = {
    off: ["muted", "Показ выключен", "Тебя нет на карте", "Включи, когда начнёшь работать. Машину на карте сайта увидят все", START],
    game: ["wait", "Тебя нет на карте", "Запусти игру", "Машина появится на карте сама"],
    search: ["wait", "Тебя нет на карте", "Ищу тебя на карте", "В помещении не получится - выйди на улицу"],
    idle: ["wait", "Не в рейсе", "Начни рейс на сайте", "Маршрут и остановки появятся здесь сами", SHIFT],
    net: ["bad", "Нет связи", "Нет связи с сайтом", "Проверь интернет. Программа подключится сама"],
    on: ["good", "Ты на карте", "Ты на карте", "Окно можно свернуть и спокойно ехать"],
    lost: ["wait", "Тебя нет на карте", "Не вижу мини-карту", "Включи её в игре"],
    covered: ["wait", "Тебя нет на карте", "Вернись в игру", "Она свёрнута или закрыта другим окном"],
    nomap: ["bad", "Тебя нет на карте", "Нет карты", "Проверь интернет и попробуй ещё раз", AGAIN],
    fail: ["bad", "Тебя нет на карте", "Что-то пошло не так", "Попробуй ещё раз", AGAIN],
};

// Состояния, где место машины известно
const PLACED = new Set(["on", "idle", "net"]);

// Почему места нет - для шапки: на стоянке нижняя панель занята временем
const REASONS = {
    game: "Игра не запущена",
    search: "Ищу тебя на карте",
    lost: "Не вижу мини-карту",
    covered: "Игра свёрнута или закрыта окном",
    nomap: "Нет карты",
};

// Поверх экрана: меню под именем и пояснение
const OVERS = {
    menu: () => `
        <div class="menu">
            ${screen in STATES && screen !== "off" ? '<button data-do="stop">Выключить показ</button>' : ""}
            <button data-do="about">Что видит программа</button>
            <button data-do="problem">Сообщить о проблеме</button>
            <button data-do="leave">Выйти</button>
        </div>`,
    about: () => `
        <div class="veil">
            <div class="about" role="dialog" aria-modal="true">
                <div class="corner" id="corner">Мини-карта появится,<br>когда поедешь</div>
                <div>
                    <h1>Что видит программа</h1>
                    <p>Только этот угол экрана. Картинка остаётся на твоём компьютере, на сайт уходит только
                        где машина и куда она смотрит.</p>
                    <p>В игру программа не вмешивается и клавиши не нажимает.</p>
                    <button class="btn main" data-do="shut">Понятно</button>
                </div>
            </div>
        </div>`,
    problem: () => `
        <div class="veil">
            <div class="note" role="dialog" aria-modal="true">
                <h1>Сообщить о проблеме</h1>
                <p id="problem">Программа соберёт файл: журнал своей работы и последние снимки мини-карты. Ника,
                    баланса и чата в нём нет. Отправь его в беседу теста и напиши, что случилось.</p>
                <div class="row">
                    <button class="btn calm" data-do="shut">Закрыть</button>
                    <button class="btn main" data-do="report" id="report">Собрать файл</button>
                </div>
            </div>
        </div>`,
};

let screen = "", over = "", fresh = "";
// Место, вокруг которого показана карта, и приближение
let place = { x: 480, y: 77 }, zoom = 5;
// Снимки, между которыми идёт показ; опоздание снимков, секунд; идёт ли ход
let points = [], lag = 0, moving = false;
// Рейс: неизменное, что с ним сейчас, итоги дня
let route = null, trip = null, day = null;
// Что уже стоит в частях страницы
const put = {};

// Меняет часть страницы, только если она стала другой
function fill(id, html) {
    if (put[id] === html) return;
    put[id] = html;
    $(id).innerHTML = html;
}

function show(name) {
    if (name !== screen) {
        const inside = name in STATES, firm = inside ? "bus" : "";
        screen = name;
        if (document.body.dataset.firm !== firm) {
            document.body.dataset.firm = firm;
            window.pywebview?.api?.paint?.(firm);
        }
        fill("view", SCREENS[name] || "");
        $("car").hidden = !PLACED.has(name);
        $("who").hidden = $("live").hidden = !inside;
        $("news").hidden = !fresh || name === "updating";
    }
    render();
}

function open(name) {
    over = name;
    $("over").innerHTML = name ? OVERS[name]() : "";
    pywebview.api.look(name === "about");
}

// --- Рейс ---

const minutes = (seconds) => (seconds < 60 ? "< 1 мин" : `${Math.round(seconds / 60)} мин`);
const two = (number) => String(number).padStart(2, "0");
const timer = (seconds) => {
    const hours = Math.floor(seconds / 3600), rest = Math.floor(seconds / 60) % 60;
    return `${hours ? `${hours}:${two(rest)}` : rest}:${two(seconds % 60)}`;
};
const clock = (seconds) => new Date(Date.now() + seconds * 1000).toLocaleTimeString("ru", { hour: "2-digit", minute: "2-digit" });
const safe = (text) => String(text).replace(/[&<>"]/g, (sign) => `&#${sign.charCodeAt()};`);
const known = (value) => value !== null && value !== undefined;

const CITY = / г\..+$/;
// Названия без города, если он у всех один
function names(list) {
    const cities = new Set(list.map((name) => (name.match(CITY) || [""])[0]).filter(Boolean));
    return list.map((name) => safe(cities.size > 1 ? name : name.replace(CITY, "")));
}

const facts = (list) => list.map(([name, value, kind = ""]) => `
    <div class="glass fact"><small>${name}</small><b class="${kind}">${value}</b></div>`).join("");
// Нижняя панель: число с подписями, слова, кнопка
const now = (kind, number, [above, title, text], button = "") => `
    <section class="glass now ${kind}">
        ${number ? `<div class="big"><small>${number[0]}</small><b>${number[1]}</b><p>${number[2]}</p></div>` : ""}
        <div class="words"><small>${above}</small><h1>${title}</h1><p>${text}</p></div>
        ${button}
    </section>`;
const CALM = SHIFT.replace("main", "calm");

// Рейс стоит на точке отметки
const STANDS = ["wait", "go", "left", "finish"];

// Идёт ли рейс с маршрутом, который можно показать
const riding = () => Boolean(trip && route && trip.id === route.id && screen in STATES && screen !== "off");

function render() {
    const inside = screen in STATES, busy = riding();
    const state = STATES[screen];
    const stands = busy && STANDS.includes(trip.kind);
    $("map").classList.toggle("quiet", !(PLACED.has(screen) || busy));
    if (inside) {
        const [color, text] = busy && trip.kind === "off" && PLACED.has(screen) ? ["wait", "Не на маршруте"]
            : busy && screen === "idle" ? STATES.on
            : stands && REASONS[screen] ? [state[0], REASONS[screen]] : state;
        $("live").style.setProperty("--c", `var(--${color})`);
        fill("live", `<i></i><span>${text}</span>`);
    }
    fill("side", busy ? side() : "");
    fit();
    fill("facts", !inside ? "" : busy ? tripFacts() : dayFacts());
    // Стоянка идёт и без места, остальное считается по нему
    const placed = PLACED.has(screen) || stands;
    fill("now", !inside ? "" : busy && placed ? stage() : home(state, busy));
    fill("way", busy ? line() : "");
    move();
}

// Хватило ли места списку остановок
function fit() {
    const list = document.querySelector(".list");
    list?.classList.toggle("long", list.scrollHeight > list.clientHeight + 1);
}

function home([, , title, text, button], busy) {
    if (busy) return now("warn", null, ["Рейс идёт", title, text], button);
    return now("rest", null, [screen === "idle" ? "Место вижу" : "", title, text], button);
}

function dayFacts() {
    if (!day) return "";
    return facts([
        ["Сегодня рейсов", day.trips], ["Пассажиров", day.passengers],
        ["Заработано", `${Number(day.salary).toLocaleString("ru")} р`],
    ]);
}

function tripFacts() {
    const end = trip.eta[trip.last - trip.focus], list = [["В рейсе", timer(trip.ridden)]];
    if (known(end) && trip.kind !== "finish") {
        list.push([route.stops[trip.last].role === "end" ? "До конечной" : "До финальной", minutes(end)]);
    }
    if (known(trip.late)) {
        const late = Math.round(trip.late / 60);
        list.push(["По времени", late > 0 ? `+${late} мин` : "вовремя", late > 0 ? "late" : "ok"]);
    }
    return facts(list);
}

function side() {
    const { stops } = route, titles = names(stops.map((stop) => stop.name));
    const [from, to] = names([route.from, route.to]);
    const from_ = from === to ? safe(route.from) : from, to_ = from === to ? safe(route.to) : to;
    const waiting = STANDS.includes(trip.kind);
    const rows = [];
    const start = Math.max(trip.focus - 2, 0);
    for (let at = start; at < stops.length; at += 1) {
        const eta = trip.eta[at - trip.focus];
        const kind = at < trip.focus ? "done" : at === trip.focus ? "next" : "";
        let time = "";
        if (kind === "next" && waiting) time = "сейчас";
        else if (kind !== "done" && known(eta)) time = kind === "next" ? minutes(eta) : clock(eta);
        const place = at === 0 ? "first" : at === stops.length - 1 ? "last" : at === start ? "more" : "";
        const turn = stops[at].role === "end" ? "<small>Конечная</small>" : "";
        rows.push(`<li class="${kind} ${stops[at].role} ${place}"><i></i><span>${titles[at]}${turn}</span><time>${time}</time></li>`);
    }
    const way = !route.round ? "В одну сторону" : trip.first ? "Обратно" : "Туда, потом обратно";
    return `
        <aside class="glass trip">
            <header>
                <div class="top">
                    <div class="num">${safe(route.number)}</div>
                    <div><h2>${from_} - ${to_}</h2><small>${way}</small></div>
                </div>
                <div class="track"><i style="width:${(trip.along / route.passed.at(-1) * 100).toFixed(1)}%"></i></div>
            </header>
            <ol class="list">${rows.join("")}</ol>
        </aside>`;
}

const POINTS = { start: "Начальная остановка", end: "Конечная остановка", final: "Финальная остановка" };

function stage() {
    const titles = names(route.stops.map((stop) => stop.name)), { focus } = trip, name = titles[focus];
    const point = POINTS[route.stops[focus].role] || "Остановка со скриншотом";
    // Ближайшая после `at`, где автобус стоит
    const after = (at) => titles[route.stops.findIndex((stop, index) => index > at && stop.role !== "pass")];
    const eta = trip.eta[0];
    switch (trip.kind) {
        case "wait":
            return now("", ["Стоять ещё", timer(trip.wait), `до ${clock(trip.wait)}`],
                [point, name, "Впусти пассажиров. Скажу, когда ехать"]);
        case "go":
            return now("good", ["Стоянка", "Пора", "закончена"],
                ["Можно отправляться", `Дальше ${after(focus)}`, "Если смена открыта, сайт отметит отправление сам"], CALM);
        case "left":
            return now("warn", null, ["Ты уже в пути", "Отметь отправление на сайте", "Пока отметки нет, рейс стоит на остановке"], CALM);
        case "near":
            return now("good", null, [point, name, "Приехал - отметь прибытие на сайте"], CALM);
        case "finish":
            return now("good", null, [point, name, "Заверши рейс на сайте"], SHIFT);
        case "off":
            return now("warn", known(trip.back) ? ["До маршрута", minutes(trip.back), "по дороге"] : null,
                ["Ты сошёл с маршрута", trip.way ? "Вернись по оранжевой линии" : "Вернись на маршрут", `Следующая остановка ${name}`]);
        default:
            return now("", known(eta) ? ["До остановки", timer(eta), `в ${clock(eta)}`] : null,
                ["Следующая остановка", name, focus < trip.last ? `Потом ${after(focus)}` : point]);
    }
}

// Путь на карте: пройденное, впереди, возвращение, остановки
function line() {
    const { stops, passed } = route, { along } = trip;
    const start = stops[trip.first].along, end = stops[trip.last].along;
    const spot = (at) => {
        const next = Math.max(passed.findIndex((length) => length >= at), 1);
        const [a, b] = [route.line[next - 1], route.line[next]];
        const part = (at - passed[next - 1]) / (passed[next] - passed[next - 1] || 1);
        return [a[0] + (b[0] - a[0]) * part, a[1] + (b[1] - a[1]) * part];
    };
    const piece = (from, to) => [spot(from), ...route.line.filter((_, at) => passed[at] > from && passed[at] < to), spot(to)];
    const draw = (points, kind) => `<polyline class="${kind}" points="${points.map((point) => point.map((value) => value.toFixed(1)).join()).join(" ")}"/>`;
    const ahead = piece(along, end);
    const circles = stops.slice(trip.first, trip.last + 1).map((stop) => {
        const [x, y] = spot(stop.along), done = stop.along < along - 1;
        return `<circle class="${done ? "done" : ""}" cx="${x.toFixed(1)}" cy="${y.toFixed(1)}" r="${stop.role === "pass" ? 1.7 : 2.6}"/>`;
    });
    return draw(piece(start, along), "behind") + draw(ahead, "under") + draw(ahead, "ahead")
        + (trip.way ? draw(trip.way, "under") + draw(trip.way, "back") : "") + circles.join("");
}

// --- Карта ---

// Сдвиг карты по одной оси: машина в `middle`, но карта не уходит дальше своего края; `lead` - закрыто слева
function shift(middle, at, room, lead = 0) {
    const size = SIZE * zoom;
    return size < room ? (room - size) / 2 : Math.min(Math.max(middle - at * zoom, room - size - AIR), AIR + lead);
}

function move() {
    const ground = $("ground"), car = $("car"), map = $("map");
    const lead = put.side ? SIDE : 0;
    const x = shift((map.clientWidth + lead) / 2, place.x, map.clientWidth, lead);
    const y = shift(map.clientHeight * 0.42, place.y, map.clientHeight - PANEL);
    ground.style.width = ground.style.height = `${SIZE * zoom}px`;
    ground.style.transform = `translate(${x}px, ${y}px)`;
    car.style.transform = `translate(${x + place.x * zoom}px, ${y + place.y * zoom}px)`;
}

// --- Ход ---

function draw(point) {
    place = point;
    move();
    $("arrow").style.transform = `rotate(${point.turn}deg)`;
}

// Один кадр хода: место между двумя снимками
function ride() {
    const now = performance.now() / 1000 - lag - DELAY;
    while (points.length > 1 && points[1].second <= now) points.shift();
    const [a, b] = points;
    if (!b) {
        moving = false;
        return draw(a);
    }
    const part = Math.max((now - a.second) / (b.second - a.second), 0);
    draw({ x: a.x + (b.x - a.x) * part, y: a.y + (b.y - a.y) * part, turn: a.turn + (b.turn - a.turn) * part });
    requestAnimationFrame(ride);
}

function drive({ x, y, heading, second }, seen) {
    $("arrow").style.display = heading === null ? "none" : "";
    $("round").style.display = heading === null ? "" : "none";
    const last = points.at(-1), now = performance.now() / 1000;
    let turn = last ? last.turn : 0;
    // Кратчайший поворот
    if (heading !== null) turn += ((heading - turn) % 360 + 540) % 360 - 180;
    const point = { x, y, turn, second };
    const smooth = last && PLACED.has(screen) && seen && second > last.second
        && Math.hypot(x - last.x, y - last.y) <= JUMP;
    if (!smooth) {
        points = [point];
        lag = now - second;
        return draw(point);
    }
    lag += (now - second - lag) * 0.05;
    // Ход стоял: начинается с этого мгновения
    if (points.length === 1) {
        last.second = Math.min(Math.max(last.second, now - lag - DELAY), second - 0.05);
    }
    points.push(point);
    if (!moving) {
        moving = true;
        requestAnimationFrame(ride);
    }
}

// --- Вызывает программа ---

window.atlas = {
    enter(nick) {
        atlas.nick(nick);
        show("off");
    },
    ground(picture) {
        $("ground").querySelector(".map-base")?.remove();
        $("ground").insertAdjacentHTML("afterbegin", picture);
    },
    route(value) {
        route = value;
    },
    trip(value) {
        ({ day, trip } = value);
        render();
    },
    nick(nick) {
        $("who").querySelector("i b").textContent = nick[0] || "";
        $("who").querySelector("span").textContent = nick;
    },
    show({ screen: name, code }) {
        if (over) open("");
        show(name);
        if (code) $("code").textContent = code;
    },
    update(shot) {
        ({ day, trip } = shot.trip);
        if (shot.place) drive(shot.place, shot.seen);
        show(shot.screen);
        if (shot.corner && over === "about") {
            $("corner").innerHTML = `<img src="${shot.corner}" alt="Угол экрана с мини-картой">`;
        }
    },
    news(version) {
        fresh = version;
        $("news").hidden = false;
        $("news").title = `Вышла версия ${version}`;
    },
    progress(share) {
        if (screen === "updating") $("progress").textContent = Math.round(share * 100);
    },
    reported(name) {
        if (over !== "problem") return;
        $("problem").textContent = `Готово: файл «${name}» на рабочем столе. Отправь его в беседу теста и напиши, что случилось.`;
        $("report").hidden = true;
    },
    full(yes) {
        document.body.classList.toggle("full", yes);
        $("maximize").setAttribute("aria-label", yes ? "Вернуть размер" : "Развернуть");
    },
};

// --- Нажатия ---

// Что делает кнопка с `data-do`
const ACTIONS = {
    enter() {
        show("connect");
        pywebview.api.login();
    },
    site() {
        pywebview.api.open_site();
    },
    shift() {
        pywebview.api.open_shift();
    },
    leave() {
        pywebview.api.leave();
        route = trip = day = null;
        show("login");
    },
    back() {
        show("login");
    },
    start() {
        show("search");
        pywebview.api.start();
    },
    stop() {
        pywebview.api.stop();
        show("off");
    },
    update() {
        show("updating");
        pywebview.api.update();
    },
    report() {
        pywebview.api.report();
    },
    about() {},
    problem() {},
    shut() {},
};

for (const id of ["minimize", "maximize", "close"]) {
    $(id).addEventListener("click", () => pywebview.api[id]());
}
$("who").addEventListener("click", () => open(over ? "" : "menu"));

document.addEventListener("click", (event) => {
    const button = event.target.closest("[data-do]");
    if (button) {
        ACTIONS[button.dataset.do]();
        const name = button.dataset.do;
        if (name === "about" || name === "problem") open(name);
        else if (over && name !== "report") open("");
    } else if (event.target.classList.contains("veil") || (over === "menu" && !event.target.closest("#who"))) {
        open("");
    }
});
document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && over) open("");
});
// Нажатия по шапке страница не получает, только потерю фокуса
window.addEventListener("blur", () => {
    if (over === "menu") open("");
});
window.addEventListener("resize", () => {
    fit();
    move();
});
$("map").addEventListener("wheel", (event) => {
    const now = ZOOMS.indexOf(zoom) + (event.deltaY < 0 ? 1 : -1);
    zoom = ZOOMS[Math.min(Math.max(now, 0), ZOOMS.length - 1)];
    move();
}, { passive: true });

// --- Начало ---

move();
show("login");

// Окно открывается, когда страница нарисована
const linked = new Promise((done) => {
    if (window.pywebview?.api?.ready) done();
    else window.addEventListener("pywebviewready", done);
});
new PerformanceObserver(() => linked.then(() => pywebview.api.ready())).observe({ type: "paint", buffered: true });
