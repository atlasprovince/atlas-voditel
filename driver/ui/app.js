// ATLAS - Приложение водителя: страница окна
"use strict";

const $ = (id) => document.getElementById(id);
const LOGO = document.querySelector(".bar img").src;

// --- Настройки карты ---

// Сторона карты в её единицах; приближения - точек окна на единицу
const SIZE = 1080;
const ZOOMS = [1.5, 2.2, 3.3, 5, 7.5];
// Высота окна под панелью состояния, точек
const PANEL = 130;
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

const STOP = '<button class="btn calm" data-do="stop">Выключить</button>';
const START = '<button class="btn main" data-do="start">Показать меня</button>';
const panel = (color, title, text, button = STOP) => `
    <div class="panel" role="status">
        <span class="dot" style="color:var(--${color})"></span>
        <div class="words"><h1>${title}</h1><p>${text}</p></div>
        ${button}
    </div>`;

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
    off: panel("muted", "Тебя нет на карте", "Включи, когда начнёшь работать. Машину на карте сайта увидят все", START),
    game: panel("wait", "Запусти игру", "Машина появится на карте сама"),
    search: panel("wait", "Ищу тебя на карте", "В помещении не получится - выйди на улицу"),
    idle: panel("wait", "Начни рейс на сайте", "Место вижу. На карту попадёшь вместе с рейсом"),
    net: panel("bad", "Нет связи с сайтом", "Проверь интернет. Программа подключится сама"),
    on: panel("good", "Ты на карте", "Окно можно свернуть и спокойно ехать"),
    lost: panel("wait", "Не вижу мини-карту", "Включи её в игре"),
    covered: panel("wait", "Вернись в игру", "Она свёрнута или закрыта другим окном"),
    nomap: panel("bad", "Нет карты игры", "Проверь интернет, выключи и включи показ ещё раз"),
    fail: panel("bad", "Что-то пошло не так", "Выключи и включи показ ещё раз"),
};

// Экраны без ника в шапке и экраны, где место машины известно
const OUTSIDE = new Set(["login", "connect", "wait", "nosite", "closed", "old", "updating", "noupdate"]);
const PLACED = new Set(["on", "idle", "net"]);

// Поверх экрана: меню под именем и пояснение
const OVERS = {
    menu: `
        <div class="menu">
            <button data-do="about">Что видит программа</button>
            <button data-do="problem">Сообщить о проблеме</button>
            <button data-do="leave">Выйти</button>
        </div>`,
    about: `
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
    problem: `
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
let points = [], lag = 0, riding = false;

function show(name) {
    if (name === screen) return;
    screen = name;
    $("view").innerHTML = SCREENS[name];
    $("car").hidden = !PLACED.has(name);
    $("map").classList.toggle("quiet", !PLACED.has(name));
    $("who").hidden = OUTSIDE.has(name);
    $("news").hidden = !fresh || name === "updating";
}

function open(name) {
    over = name;
    $("over").innerHTML = OVERS[name] || "";
    pywebview.api.look(name === "about");
}

// --- Карта ---

// Сдвиг карты по одной оси: машина в `middle`, но карта не уходит дальше своего края
function shift(middle, at, room) {
    const size = SIZE * zoom;
    return size < room ? (room - size) / 2 : Math.min(Math.max(middle - at * zoom, room - size - AIR), AIR);
}

function move() {
    const ground = $("ground"), car = $("car"), map = $("map");
    const x = shift(map.clientWidth / 2, place.x, map.clientWidth);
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
        riding = false;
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
    if (!riding) {
        riding = true;
        requestAnimationFrame(ride);
    }
}

// --- Вызывает программа ---

window.atlas = {
    enter(nick) {
        atlas.nick(nick);
        show("off");
    },
    nick(nick) {
        $("who").querySelector("i").textContent = nick[0] || "";
        $("who").querySelector("span").textContent = nick;
    },
    show({ screen: name, code }) {
        if (over) open("");
        show(name);
        if (code) $("code").textContent = code;
    },
    update(shot) {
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
    leave() {
        pywebview.api.leave();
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
window.addEventListener("resize", move);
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
