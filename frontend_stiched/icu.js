"use strict";
const root = document.documentElement;
const nurse = root.dataset.view === "nurse";
const byId = id => document.getElementById(id);
const set = (id, text) => { if (byId(id).textContent !== text) byId(id).textContent = text; };
const format = (x, places = 0) => Number.isFinite(x) ? x.toFixed(places) : "—";
const pct = x => Number.isFinite(x) ? (x * 100).toFixed(1) + "%" : "—";
const vitals = [
    ["hr", "Heart rate", "bpm", 0], ["o2sat", "SpO₂", "%", 0],
    ["map", "Mean pressure", "mmHg", 0], ["resp", "Respiratory rate", "br/min", 0],
    ["temp", "Temperature", "°C", 1], ["lactate", "Lactate", "mmol/L", 1]
];
const levels = {
    NORMAL: ["✓", "No current rule alert"], WARNING: ["!", "Warning"],
    CRITICAL: ["!", "Critical alert"], UNKNOWN: ["?", "Incomplete assessment"]
};
const states = {
    waiting: "Waiting for observations", unavailable: "Observations unavailable",
    stale: "Observations paused"
};
let historyRows = [], expires = 0, deadline;
// Nurse sessions: the gateway is authoritative. Polling never extends the
// session; only real interaction does, at most once a minute.
let lockAt = 0, lastTouch = 0;
const lock = () => location.replace("/");
set("title", nurse ? "Nurse station" : "Bedside monitor");
document.title = byId("title").textContent + " · Bed 01";
for (const [key, title, unit] of vitals) {
    const card = document.createElement("article");
    card.id = key;
    card.className = "card reading missing";
    for (const [tag, value] of [["h2", title], ["b", "—"], ["small", unit]]) {
        const node = document.createElement(tag);
        node.textContent = value;
        card.append(node);
    }
    byId("vitals").append(card);
}

function chart(id, series, risk) {
    const c = byId(id), w = c.clientWidth, h = c.clientHeight;
    const scale = window.devicePixelRatio || 1;
    c.width = w * scale;
    c.height = h * scale;
    const ctx = c.getContext("2d");
    ctx.scale(scale, scale);
    const color = name => getComputedStyle(root).getPropertyValue("--" + name).trim();
    ctx.font = '12px "Segoe UI", sans-serif';
    ctx.fillStyle = color("mu");
    const samples = historyRows.flatMap(row => series.map(([field]) => row[field])).filter(Number.isFinite);
    if (!samples.length) {
        ctx.textAlign = "center";
        ctx.fillText("No measurements available", w / 2, h / 2);
        return;
    }
    const factor = risk ? 100 : 1;
    const high = Math.max(...samples) * factor;
    const low = Math.min(0, Math.floor(Math.min(...samples) * factor / 10) * 10);
    const step = risk ? 10 : 20;
    const top = Math.max(step, Math.ceil(high / step) * step);
    const y = v => 10 + (top - v) / (top - low) * (h - 37);
    const x = i => 48 + (w - 70) * (historyRows.length === 1 ? .5 : i / (historyRows.length - 1));
    ctx.textAlign = "right";
    for (let i = 0; i <= 2; i++) {
        const tick = low + (top - low) * i / 2;
        ctx.fillText(tick + (risk ? "%" : ""), 38, y(tick) + 4);
        ctx.fillStyle = color("ln");
        ctx.fillRect(45, y(tick), w - 62, 1);
        ctx.fillStyle = color("mu");
    }
    ctx.textAlign = "center";
    const stride = Math.ceil(historyRows.length * 48 / Math.max(w - 70, 1));
    historyRows.forEach((row, i) => {
        if ((historyRows.length - i - 1) % stride === 0) ctx.fillText("H" + row.icu_hour, x(i), h - 4);
    });
    for (const [field, tone] of series) {
        ctx.strokeStyle = ctx.fillStyle = color(tone);
        ctx.lineWidth = 2.5;
        ctx.setLineDash(field === "map" ? [7, 4] : []);
        historyRows.forEach((row, i) => {
            const v = row[field], prev = historyRows[i - 1]?.[field];
            if (!Number.isFinite(v)) return;
            if (Number.isFinite(prev)) {
                ctx.beginPath();
                ctx.moveTo(x(i - 1), y(prev * factor));
                ctx.lineTo(x(i), y(v * factor));
                ctx.stroke();
            }
            ctx.beginPath();
            ctx.arc(x(i), y(v * factor), 3.5, 0, 2 * Math.PI);
            ctx.fill();
        });
    }
}
function draw() {
    chart("riskPlot", [["ml_risk", "ac"]], true);
    chart("vitalsPlot", [["hr", "hr"], ["map", "mp"]], false);
}

function criteria(d, field, total) {
    const known = d?.[field + "_known"];
    if (!known) return "Unavailable";
    return d[field] + " positive · " + known + " of " + total + " observed";
}

function paint(state, d = null) {
    const [mark, headline] = d ? levels[d.alarm_level] : ["–", states[state]];
    const alert = d?.active && !["WARNING", "CRITICAL"].includes(d.alarm_level);
    root.dataset.alarm = alert ? "warning" : d?.alarm_level.toLowerCase() ?? "offline";
    set("mark", alert ? "!" : mark);
    set("headline", (nurse ? "Bed 01 · " : "") + (alert ? "Active risk episode" : headline));
    set("detail", !d ? "No current measurements" :
        (alert ? headline + " · " : "") +
        (d.ml_risk === null ? "Risk estimate unavailable" :
            d.delivered ? "Notification recorded this hour" :
            d.active ? "Risk episode remains active" : "No active risk episode"));
    set("hour", d ? "ICU hour " + d.icu_hour : "ICU hour —");
    set("risk", pct(d?.ml_risk));
    set("episode", d?.ml_risk == null ? "Unavailable" : "Hourly estimate");
    set("notification", d?.delivered ? "Notification recorded" : d?.active ? "Active episode" : "");
    for (const [key, , , precision] of vitals) {
        const value = d?.[key], card = byId(key);
        card.querySelector("b").textContent = format(value, precision);
        card.classList.toggle("missing", !Number.isFinite(value));
    }
    set("sirs", criteria(d, "sirs", 4));
    set("qsofa", criteria(d, "qsofa", 3));
    set("shock", d?.shock_flag == null ? "Unknown" : d.shock_flag ? "Present" : "Absent");
    historyRows = d?.history ?? [];
    byId("empty").hidden = historyRows.length > 0;
    byId("rows").replaceChildren();
    if (nurse) for (const row of [...historyRows].reverse()) {
        const tr = byId("rows").insertRow();
        for (const text of [row.icu_hour, pct(row.ml_risk), format(row.hr), format(row.map)])
            tr.insertCell().textContent = text;
    }
    draw();
}

function clock() {
    const now = new Date(), hour = now.getHours();
    const phase = hour < 6 || hour >= 22 ? "night" : hour < 9 ? "morning" : hour < 18 ? "day" : "evening";
    if (phase !== root.dataset.phase) { root.dataset.phase = phase; draw(); }
    set("clock", now.toTimeString().slice(0, 5));
    if (expires && Date.now() >= expires) { expires = 0; paint("stale"); }
    if (nurse && lockAt) {
        const left = Math.ceil((lockAt - Date.now()) / 1000);
        if (left <= 0) return lock();
        byId("idlewarn").hidden = left > 60;
        set("idlewarn", "Screen locks in " + left + " s. Touch the screen or press a key to stay signed in.");
    }
}

function session(response) {
    if (response.status === 401) return lock();
    return response.json().then(s => {
        lockAt = Date.now() + s.idle_s * 1000;
        set("who", "Signed in · " + s.user);
        byId("session").hidden = false;
    });
}

async function activity() {
    if (Date.now() - lastTouch < 60000) return;
    lastTouch = Date.now();
    try {
        session(await fetch("/api/activity", {method: "POST", cache: "no-store",
            headers: {"Content-Type": "application/json"}, body: "{}"}));
    } catch { /* the next poll reports an unreachable gateway */ }
}

if (nurse) {
    // Built only on the nurse view so the bedside page has no controls at all.
    const box = document.createElement("div"), who = document.createElement("span"),
        out = document.createElement("button");
    box.className = "session";
    box.id = "session";
    box.hidden = true;
    who.id = "who";
    out.type = "button";
    out.id = "signout";
    out.textContent = "Sign out";
    box.append(who, out);
    byId("clock").before(box);
    fetch("/api/session", {cache: "no-store"}).then(session).catch(() => {});
    for (const type of ["pointerdown", "keydown", "wheel", "touchstart"])
        addEventListener(type, activity, {passive: true});
    byId("signout").addEventListener("click", async () => {
        await fetch("/api/logout", {method: "POST", cache: "no-store",
            headers: {"Content-Type": "application/json"}, body: "{}"}).catch(() => {});
        lock();
    });
}

async function poll() {
    const ctrl = new AbortController(), timer = setTimeout(() => ctrl.abort(), 3000);
    try {
        const response = await fetch("/api/observation", {signal: ctrl.signal, cache: "no-store"});
        if (nurse && response.status === 401) return lock();
        if (!response.ok) throw Error();
        const d = await response.json();
        if (d.state === "replay" && d.valid_ms > 0) {
            paint("replay", d);
            expires = Date.now() + d.valid_ms;
            clearTimeout(deadline);
            deadline = setTimeout(clock, d.valid_ms + 1);
        } else {
            expires = 0;
            paint(d.state === "waiting" ? "waiting" : "stale");
        }
    } catch {
        expires = 0;
        paint("unavailable");
    } finally {
        clearTimeout(timer);
        setTimeout(poll, 900);
    }
}
paint("waiting");
clock();
setInterval(clock, 1000);
new ResizeObserver(draw).observe(byId("vitalsPlot").parentElement);
document.addEventListener("visibilitychange", clock);
poll();
