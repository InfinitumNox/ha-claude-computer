import RFB from "../novnc/core/rfb.js";

/* ---------- icons ---------- */
const ICONS = {
  logo: '<rect x="2.5" y="3.5" width="19" height="13" rx="2.5"/><path d="M8 20.5h8M12 16.5v4"/><path d="M12 6.6l1 2.2 2.2 1-2.2 1-1 2.2-1-2.2-2.2-1 2.2-1z" fill="currentColor"/>',
  send: '<path d="M5 12h13M13 6l6 6-6 6"/>',
  stop: '<rect x="7" y="7" width="10" height="10" rx="2" fill="currentColor"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  menu: '<path d="M4 7h16M4 12h16M4 17h10"/>',
  attach: '<path d="m21.4 11.1-9.2 9.2a6 6 0 0 1-8.5-8.5l8.6-8.6a4 4 0 0 1 5.6 5.7l-8.6 8.5a2 2 0 0 1-2.8-2.8l8.5-8.5"/>',
  check: '<path d="M20 6 9 17l-5-5"/>',
  alert: '<path d="M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z"/><path d="M12 9v4M12 17h.01"/>',
  globe: '<circle cx="12" cy="12" r="9.5"/><path d="M2.5 12h19M12 2.5a14.5 14.5 0 0 1 4 9.5 14.5 14.5 0 0 1-4 9.5 14.5 14.5 0 0 1-4-9.5 14.5 14.5 0 0 1 4-9.5z"/>',
  click: '<path d="m4 4 7 17 2.5-7.4L21 11z"/><path d="m13.5 13.5 5.5 5.5"/>',
  pointer: '<path d="m4 4 7 17 2.5-7.4L21 11z"/>',
  type: '<rect x="2.5" y="6" width="19" height="12" rx="2"/><path d="M6.5 10h.01M10 10h.01M14 10h.01M17.5 10h.01M8 14h8"/>',
  key: '<circle cx="7.5" cy="15.5" r="4.5"/><path d="m10.7 12.3 9.8-9.8M16 7l3 3M19 4l2 2"/>',
  camera: '<path d="M14.5 4.5h-5L7.5 7H4.5a2 2 0 0 0-2 2v8.5a2 2 0 0 0 2 2h15a2 2 0 0 0 2-2V9a2 2 0 0 0-2-2h-3z"/><circle cx="12" cy="13" r="3.2"/>',
  zoom: '<circle cx="11" cy="11" r="7.5"/><path d="m21 21-4.5-4.5M11 8v6M8 11h6"/>',
  read: '<path d="M2.5 4h6a3.5 3.5 0 0 1 3.5 3.5V20a2.5 2.5 0 0 0-2.5-2.5h-7z"/><path d="M21.5 4h-6A3.5 3.5 0 0 0 12 7.5V20a2.5 2.5 0 0 1 2.5-2.5h7z"/>',
  search: '<circle cx="11" cy="11" r="7.5"/><path d="m21 21-4.5-4.5"/>',
  scroll: '<path d="m8 9 4-4 4 4M8 15l4 4 4-4"/>',
  wait: '<circle cx="12" cy="12" r="9.5"/><path d="M12 7v5l3 2"/>',
  tab: '<rect x="2.5" y="4.5" width="19" height="15" rx="2"/><path d="M2.5 9h19M9 4.5V9"/>',
  terminal: '<rect x="2.5" y="4" width="19" height="16" rx="2.5"/><path d="m7 9.5 3 2.5-3 2.5M12.5 15h4.5"/>',
  upload: '<path d="M20.5 15v3.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2V15M17 8l-5-5-5 5M12 3v12"/>',
  download: '<path d="M20.5 15v3.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2V15M7 10l5 5 5-5M12 15V3"/>',
  back: '<path d="M19 12H5M11 18l-6-6 6-6"/>',
  forward: '<path d="M5 12h14M13 6l6 6-6 6"/>',
  reload: '<path d="M20.5 12a8.5 8.5 0 1 1-2.6-6.1L20.5 8.5"/><path d="M20.5 3.5v5h-5"/>',
  chev: '<path d="m6 9 6 6 6-6"/>',
  x: '<path d="M18 6 6 18M6 6l12 12"/>',
  eye: '<path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
  hand: '<path d="M18 11.5V7a1.8 1.8 0 0 0-3.6 0v4M14.4 10.5V5a1.8 1.8 0 0 0-3.6 0v5.5M10.8 10.8V7a1.8 1.8 0 0 0-3.6 0v7.5"/><path d="M18 9.5a1.8 1.8 0 0 1 3.6 0V14a8 8 0 0 1-8 8h-1.5c-2.6 0-4.2-.8-5.6-2.2l-3.3-3.3a1.8 1.8 0 0 1 2.6-2.6L7.2 16"/>',
  max: '<path d="M8 3.5H5.5a2 2 0 0 0-2 2V8M20.5 8V5.5a2 2 0 0 0-2-2H16M3.5 16v2.5a2 2 0 0 0 2 2H8M16 20.5h2.5a2 2 0 0 0 2-2V16"/>',
  file: '<path d="M14.5 2.5H6.5a2 2 0 0 0-2 2v15a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2V7.5z"/><path d="M14 2.5v5.5h5.5"/>',
  trash: '<path d="M4 7h16M10 11v6M14 11v6M6 7l1 12.5a2 2 0 0 0 2 1.5h6a2 2 0 0 0 2-1.5L18 7M9 7V4.5h6V7"/>',
  bulb: '<path d="M9 18h6M10 21.5h4M12 2.5a6.5 6.5 0 0 0-3.8 11.8c.5.4.8 1 .8 1.6V17h6v-1.1c0-.6.3-1.2.8-1.6A6.5 6.5 0 0 0 12 2.5z"/>',
  question: '<circle cx="12" cy="12" r="9.5"/><path d="M9.3 9.3a2.8 2.8 0 0 1 5.4 1c0 1.9-2.7 2.6-2.7 2.6M12 17h.01"/>',
  steps: '<path d="M4 6h16M4 12h10M4 18h7"/>',
  dot: '<circle cx="12" cy="12" r="2.5" fill="currentColor"/>',
  keyboard: '<rect x="2.5" y="6" width="19" height="12" rx="2"/><path d="M6.5 10h.01M10 10h.01M14 10h.01M17.5 10h.01M8 14h8"/>',
};
const icon = (name, cls = "") => `<svg class="i ${cls}" viewBox="0 0 24 24" aria-hidden="true">${ICONS[name] || ICONS.dot}</svg>`;

/* ---------- helpers ---------- */
const $ = (id) => document.getElementById(id);
const esc = (value) => String(value ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const money = new Intl.NumberFormat("de-DE", { style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 2 });
const fmtMoney = (v) => { v = Number(v || 0); return v > 0 && v < 0.005 ? "< 0,01 $" : money.format(v); };
function fmtDuration(sec) {
  sec = Math.max(0, Math.round(Number(sec || 0)));
  if (sec < 60) return `${sec} s`;
  if (sec < 3600) return `${Math.floor(sec / 60)}:${String(sec % 60).padStart(2, "0")} min`;
  return `${Math.floor(sec / 3600)} h ${Math.floor((sec % 3600) / 60)} min`;
}
function fmtWhen(ts) {
  const d = new Date(ts * 1000);
  const now = new Date();
  const time = d.toLocaleTimeString("de-DE", { hour: "2-digit", minute: "2-digit" });
  if (d.toDateString() === now.toDateString()) return `heute, ${time}`;
  const y = new Date(now); y.setDate(now.getDate() - 1);
  if (d.toDateString() === y.toDateString()) return `gestern, ${time}`;
  return `${d.toLocaleDateString("de-DE", { day: "numeric", month: "short" })}, ${time}`;
}
function fmtSize(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1).replace(".", ",")} MB`;
}
const url = (path) => new URL(path, document.baseURI);

async function api(path, { method, body, raw } = {}) {
  const options = { method: method || (body !== undefined ? "POST" : "GET"), headers: {} };
  if (raw) options.body = raw;
  else if (body !== undefined) { options.body = JSON.stringify(body); options.headers["Content-Type"] = "application/json"; }
  const response = await fetch(url(path), options);
  const type = response.headers.get("content-type") || "";
  const data = type.includes("json") ? await response.json() : await response.text();
  if (!response.ok) { const err = new Error(typeof data === "string" ? data : data.error || response.statusText); err.data = data; err.status = response.status; throw err; }
  return data;
}

let toastTimer;
function toast(text) {
  const t = $("toast");
  t.textContent = text;
  t.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (t.hidden = true), 3200);
}

/* ---------- markdown (safe subset) ---------- */
function inline(text) {
  const tokens = [];
  const keep = (html) => `\u0000${tokens.push(html) - 1}\u0000`;
  let out = esc(text);
  out = out.replace(/`([^`]+)`/g, (_, code) => keep(`<code>${code}</code>`));
  out = out.replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, (_, label, href) => keep(`<a href="${href}" target="_blank" rel="noopener noreferrer">${label}</a>`));
  out = out.replace(/(^|[\s(>])(https?:\/\/[^\s<)\]]+[^\s<)\].,;:!?])/g, (_, pre, href) => pre + keep(`<a href="${href}" target="_blank" rel="noopener noreferrer">${href.length > 70 ? href.slice(0, 67) + "…" : href}</a>`));
  out = out.replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>");
  out = out.replace(/(^|[^*\w])\*([^*\s][^*]*?)\*(?!\w)/g, "$1<em>$2</em>");
  return out.replace(/\u0000(\d+)\u0000/g, (_, i) => tokens[Number(i)]);
}
function md(src) {
  const lines = String(src || "").replace(/\r/g, "").split("\n");
  const html = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (/^```/.test(line)) {
      const code = [];
      i++;
      while (i < lines.length && !/^```/.test(lines[i])) code.push(lines[i++]);
      i++;
      html.push(`<pre><code>${esc(code.join("\n"))}</code></pre>`);
      continue;
    }
    if (/^\s*\|.*\|\s*$/.test(line) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
      const row = (l) => l.trim().replace(/^\||\|$/g, "").split("|").map((c) => c.trim());
      const head = row(line);
      i += 2;
      const body = [];
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) body.push(row(lines[i++]));
      html.push(`<table><thead><tr>${head.map((c) => `<th>${inline(c)}</th>`).join("")}</tr></thead><tbody>${body.map((r) => `<tr>${r.map((c) => `<td>${inline(c)}</td>`).join("")}</tr>`).join("")}</tbody></table>`);
      continue;
    }
    const heading = line.match(/^(#{1,4})\s+(.*)$/);
    if (heading) { html.push(`<h${heading[1].length <= 2 ? 3 : 4}>${inline(heading[2])}</h${heading[1].length <= 2 ? 3 : 4}>`); i++; continue; }
    if (/^\s*([-*•]|\d+[.)])\s+/.test(line)) {
      const ordered = /^\s*\d+[.)]\s+/.test(line);
      const items = [];
      while (i < lines.length && /^\s*([-*•]|\d+[.)])\s+/.test(lines[i])) items.push(lines[i++].replace(/^\s*([-*•]|\d+[.)])\s+/, ""));
      html.push(`<${ordered ? "ol" : "ul"}>${items.map((it) => `<li>${inline(it)}</li>`).join("")}</${ordered ? "ol" : "ul"}>`);
      continue;
    }
    if (!line.trim()) { i++; continue; }
    const para = [];
    while (i < lines.length && lines[i].trim() && !/^```|^#{1,4}\s|^\s*([-*•]|\d+[.)])\s+/.test(lines[i])) para.push(lines[i++]);
    html.push(`<p>${para.map(inline).join("<br>")}</p>`);
  }
  return html.join("");
}

/* ---------- state ---------- */
const state = {
  connected: false,
  status: "connecting",
  detail: "",
  session: null,
  events: [],
  question: null,
  settings: {},
  models: [],
  costs: { today: 0, month: 0 },
  run: null,
  userControl: false,
  queue: 0,
  ha: {},
  model: null,
  attachments: [],
  openGroups: new Set(),
  openThinking: new Set(),
  tab: "chat",
  drawerView: "history",
  stickToBottom: true,
};

/* ---------- websocket ---------- */
let socket;
let socketRetry = 0;
function connect() {
  const target = url("api/ws");
  target.protocol = location.protocol === "https:" ? "wss:" : "ws:";
  socket = new WebSocket(target);
  socket.onopen = () => { socketRetry = 0; state.connected = true; sendVisibility(); renderStatus(); };
  socket.onmessage = (event) => { try { handle(JSON.parse(event.data)); } catch (err) { console.error(err); } };
  socket.onclose = () => {
    state.connected = false;
    renderStatus();
    setTimeout(connect, Math.min(10000, 700 * 2 ** socketRetry++));
  };
}
function sendVisibility() {
  if (socket && socket.readyState === WebSocket.OPEN) socket.send(JSON.stringify({ t: "visibility", visible: !document.hidden }));
}

function handle(msg) {
  switch (msg.t) {
    case "snapshot": {
      const switched = !state.session || state.session.id !== msg.session.id;
      state.status = msg.status;
      state.detail = msg.detail;
      state.session = msg.session;
      state.events = msg.session.events || [];
      state.question = msg.question;
      state.settings = msg.settings || {};
      state.models = msg.models || [];
      state.costs = msg.costs || state.costs;
      state.run = msg.run;
      state.userControl = msg.user_control;
      state.queue = msg.queue;
      state.ha = msg.ha || {};
      if (switched || !state.model) state.model = msg.session.model || state.settings.model;
      if (switched) { state.openGroups.clear(); state.stickToBottom = true; }
      const [w, h] = state.settings.screen || [1280, 800];
      document.documentElement.style.setProperty("--screen-ratio", String(w / h));
      document.documentElement.style.setProperty("--screen-aspect", `${w} / ${h}`);
      renderAll();
      break;
    }
    case "event":
      state.events.push(msg.event);
      if (state.tab === "screen" && ["answer", "question", "error", "assistant"].includes(msg.event.type)) badge("chat", true);
      scheduleTimeline();
      break;
    case "event_update": {
      const ev = state.events.find((e) => e.id === msg.id);
      if (ev) Object.assign(ev, msg.changes);
      scheduleTimeline();
      break;
    }
    case "status":
      state.status = msg.status;
      state.detail = msg.detail;
      state.userControl = msg.user_control;
      state.queue = msg.queue;
      state.run = msg.run;
      state.costs = msg.costs || state.costs;
      if (msg.session && state.session) Object.assign(state.session, msg.session);
      renderStatus();
      renderComposer();
      renderControl();
      scheduleTimeline();
      break;
    case "question":
      state.question = msg.question;
      if (msg.question && state.tab === "screen") badge("chat", true);
      scheduleTimeline();
      renderComposer();
      break;
  }
}

/* ---------- rendering ---------- */
const STATUS = {
  idle: "Bereit",
  running: "Arbeitet",
  waiting: "Wartet auf dich",
  paused: "Pausiert, du steuerst",
  error: "Fehler",
};
function renderStatus() {
  renderActivity();
  const box = $("status");
  let status = state.connected ? state.status : "offline";
  let label = state.connected ? STATUS[status] || status : "Verbindung getrennt …";
  if (state.connected && status === "running" && state.detail) label = `${STATUS.running} · ${state.detail}`;
  if (state.connected && status === "waiting") label = STATUS.waiting;
  box.dataset.status = status;
  $("status-label").textContent = label;
  box.title = label;
  $("cost").textContent = `${fmtMoney(state.costs.today)} heute`;
  $("cost").title = `Diesen Monat: ${fmtMoney(state.costs.month)}`;
  renderRunInfo();
}

function renderRunInfo() {
  const info = $("run-info");
  if (state.run) {
    const elapsed = Date.now() / 1000 - state.run.started;
    info.textContent = `${state.run.steps} ${state.run.steps === 1 ? "Schritt" : "Schritte"} · ${fmtMoney(state.run.cost)} · ${fmtDuration(elapsed)}`;
  } else if (state.session && state.session.cost) {
    info.textContent = `Diese Unterhaltung: ${fmtMoney(state.session.cost)}`;
  } else {
    info.textContent = "";
  }
}

const busy = () => ["running", "waiting", "paused"].includes(state.status);

function renderComposer() {
  const input = $("input");
  const note = $("composer-note");
  if (state.question) {
    input.placeholder = "Deine Antwort …";
    note.innerHTML = `${icon("question")} Claude wartet auf deine Antwort.`;
    note.classList.remove("hidden");
  } else if (busy()) {
    input.placeholder = "Hinweis an Claude …";
    note.classList.add("hidden");
  } else {
    input.placeholder = state.events.length ? "Nachricht an Claude …" : "Was soll Claude erledigen?";
    note.classList.add("hidden");
  }
  $("btn-stop").classList.toggle("hidden", !busy());
  $("btn-send").disabled = !input.value.trim() && !state.attachments.length;
  const select = $("model");
  if (!select.options.length && state.models.length) {
    select.innerHTML = state.models.map((m) => `<option value="${esc(m.id)}">${esc(m.label)}</option>`).join("");
  }
  if (state.model) select.value = state.model;
  select.disabled = busy();
  renderAttachments();
}

function renderAttachments() {
  $("attachments").innerHTML = state.attachments
    .map((a, i) => `<span class="att">${icon("file")}${esc(a.name)}<button type="button" data-remove="${i}" title="Entfernen">${icon("x")}</button></span>`)
    .join("");
}

function renderControl() {
  $("btn-watch").classList.toggle("active", !state.userControl);
  $("btn-control").classList.toggle("active", state.userControl);
  $("control-banner").classList.toggle("hidden", !state.userControl);
  $("btn-type").classList.toggle("hidden", !state.userControl);
  $("screen-wrap").classList.toggle("control", state.userControl);
  $("pane-screen").classList.toggle("control-on", state.userControl);
  if (rfb) rfb.viewOnly = !state.userControl;
}

let timelineQueued = false;
function scheduleTimeline() {
  if (timelineQueued) return;
  timelineQueued = true;
  requestAnimationFrame(() => { timelineQueued = false; renderTimeline(); renderComposer(); });
}

function buildBlocks(events) {
  const blocks = [];
  let group = null;
  for (const ev of events) {
    if (ev.type === "action" || ev.type === "thinking") {
      if (!group) { group = { type: "work", id: ev.id, items: [] }; blocks.push(group); }
      group.items.push(ev);
    } else {
      group = null;
      blocks.push(ev);
    }
  }
  return blocks;
}

const EXAMPLES = [
  "Öffne tagesschau.de und fasse die drei wichtigsten Nachrichten des Tages kurz zusammen.",
  "Suche drei Rezepte für ein schnelles vegetarisches Abendessen und speichere sie als Textdatei.",
  "Öffne den Texteditor auf dem Desktop und schreibe eine Einkaufsliste für ein Sonntagsfrühstück.",
];

function renderEmpty() {
  const warn = state.settings.api_key_set === false
    ? `<div class="warn-box"><b>Kein API-Schlüssel eingetragen.</b><br>Du kannst Claude Computer trotzdem nutzen: Claude steuert den Desktop direkt aus dem Claude-Chat über die Home-Assistant-Verbindung. Nur für diesen Chat hier in Home Assistant bräuchtest du einen Schlüssel von platform.claude.com.</div>`
    : "";
  return `<div class="empty">
    <div class="hero">${icon("logo")}</div>
    <h2>Was soll Claude für dich erledigen?</h2>
    <p>Claude arbeitet auf seinem eigenen Computer mit Browser und Desktop-Programmen. Du kannst rechts zuschauen und jederzeit eingreifen.</p>
    <div class="chips">${EXAMPLES.map((e) => `<button type="button" class="chip" data-act="example">${esc(e)}</button>`).join("")}</div>
    ${warn}
  </div>`;
}

function renderStep(ev) {
  if (ev.type === "thinking") {
    const open = state.openThinking.has(ev.id);
    return `<div class="step thinking"><div class="step-icon">${icon("bulb")}</div><div class="step-main"><div class="step-label ${open ? "" : "clamp"}" data-act="thinking" data-id="${ev.id}">${esc(ev.text)}</div></div></div>`;
  }
  const st = ev.state || "done";
  const iconHtml = st === "running" ? '<div class="mini-spin"></div>' : st === "error" ? icon("alert") : icon(ev.icon || "dot");
  let detail = "";
  if (ev.detail && (st === "error" || ev.tool === "bash")) detail = `<div class="step-detail">${esc(ev.detail)}</div>`;
  if (ev.tool === "bash" && ev.command && ev.command.includes("\n")) detail = `<div class="step-detail">$ ${esc(ev.command)}</div>` + detail;
  const thumb = ev.shot ? `<img class="step-thumb" loading="lazy" src="${esc(url("api/shot/" + ev.shot).href)}" data-act="shot" data-shot="${esc(ev.shot)}" alt="">` : "";
  return `<div class="step ${st}"><div class="step-icon">${iconHtml}</div><div class="step-main"><div class="step-label">${esc(ev.label)}</div>${detail}</div>${thumb}</div>`;
}

function renderWork(group, isLast) {
  const actions = group.items.filter((i) => i.type === "action");
  const live = isLast && busy() && !state.question;
  const running = group.items.some((i) => i.state === "running");
  const open = state.openGroups.has(group.id);
  const last = group.items[group.items.length - 1];
  const lastAction = actions[actions.length - 1];
  const lastShot = [...actions].reverse().find((a) => a.shot);
  const errors = actions.filter((a) => a.state === "error").length;
  const title = actions.length ? `${actions.length} ${actions.length === 1 ? "Schritt" : "Schritte"}` : "Überlegt";
  const subtitle = (live || running) && lastAction ? lastAction.label : last.type === "thinking" ? last.text : lastAction ? lastAction.label : "";
  const headIcon = live || running ? '<div class="mini-spin"></div>' : errors ? icon("alert") : icon("steps");
  const showBody = open || live;
  const visible = open ? group.items : group.items.slice(-3);
  const hidden = group.items.length - visible.length;
  return `<div class="work ${open ? "open" : ""} ${live ? "live" : ""}">
    <button type="button" class="work-head" data-act="group" data-id="${group.id}">
      <span class="work-icon">${headIcon}</span>
      <span class="work-title"><b>${title}${errors ? ` · ${errors} mit Fehler` : ""}</b><span>${esc(subtitle)}</span></span>
      ${lastShot && !showBody ? `<img class="work-thumb" loading="lazy" src="${esc(url("api/shot/" + lastShot.shot).href)}" alt="">` : ""}
      <span class="chev">${icon("chev")}</span>
    </button>
    ${showBody ? `<div class="work-body">${hidden > 0 ? `<button type="button" class="work-more" data-act="group" data-id="${group.id}">${hidden} frühere ${hidden === 1 ? "Eintrag" : "Einträge"} anzeigen</button>` : ""}${visible.map(renderStep).join("")}</div>` : ""}
  </div>`;
}

function sourceLabel(ev) {
  if (ev.hint) return "Hinweis während der Arbeit";
  if (ev.source === "ha") return "aus Home Assistant";
  if (ev.source === "notification") return "per Benachrichtigung";
  return "";
}

function renderBlock(block, isLast) {
  switch (block.type) {
    case "work":
      return renderWork(block, isLast);
    case "user": {
      const meta = sourceLabel(block);
      return `<div class="msg user"><div class="bubble">${meta ? `<span class="meta">${esc(meta)}</span>` : ""}${esc(block.text)}</div></div>`;
    }
    case "assistant":
      return `<div class="msg assistant"><div class="bubble"><div class="who"><span class="dot">${icon("logo")}</span>Claude</div><div class="md">${md(block.text)}</div></div></div>`;
    case "answer":
      return `<div class="card answer"><div class="card-head">${icon("check")} Ergebnis</div><div class="md">${md(block.text)}</div>
        <div class="card-meta"><span>${fmtDuration(block.duration)}</span><span>${block.steps} ${block.steps === 1 ? "Schritt" : "Schritte"}</span><span>${fmtMoney(block.cost)}</span>${block.model ? `<span>${esc(block.model)}</span>` : ""}</div></div>`;
    case "question": {
      const pending = state.question && state.question.event === block.id;
      let body = "";
      if (block.answered !== undefined && block.answered !== null) body = `<div class="q-answer">Deine Antwort: <b>${esc(block.answered)}</b></div>`;
      else if (pending) {
        body = `${block.options && block.options.length ? `<div class="q-options">${block.options.map((o) => `<button type="button" class="btn small" data-act="option" data-value="${esc(o)}">${esc(o)}</button>`).join("")}</div>` : ""}
          <form class="q-form" data-act="qform"><input type="text" name="answer" placeholder="Eigene Antwort …" autocomplete="off"><button class="btn primary small" type="submit">Antworten</button></form>`;
      } else body = `<div class="q-answer">Nicht beantwortet.</div>`;
      return `<div class="card question"><div class="card-head">${icon("question")} Claude fragt</div><div class="q-text">${esc(block.question)}</div>${body}</div>`;
    }
    case "error":
      return `<div class="card error"><div class="card-head">${icon("alert")} Fehler</div><div>${esc(block.text)}</div></div>`;
    case "notice":
      return `<div class="notice"><span>${esc(block.text)}</span></div>`;
    default:
      return "";
  }
}

function renderTimeline() {
  const tl = $("timeline");
  const atBottom = tl.scrollHeight - tl.scrollTop - tl.clientHeight < 140;
  const previous = tl.scrollTop;
  const focused = document.activeElement && tl.contains(document.activeElement) ? document.activeElement : null;
  const draft = focused && focused.name === "answer" ? focused.value : null;
  if (!state.events.length) {
    renderActivity();
    tl.innerHTML = renderEmpty();
    $("jump").classList.add("hidden");
    return;
  }
  const blocks = buildBlocks(state.events);
  tl.innerHTML = blocks.map((b, i) => renderBlock(b, i === blocks.length - 1)).join("");
  renderActivity();
  if (draft !== null) {
    const input = tl.querySelector('.q-form input[name="answer"]');
    if (input) { input.value = draft; input.focus(); }
  }
  if (atBottom || state.stickToBottom) { tl.scrollTop = tl.scrollHeight; state.stickToBottom = false; }
  else tl.scrollTop = previous;
  updateJump();
}

function renderActivity() {
  const box = $("screen-activity");
  if (!box) return;
  const status = state.connected ? state.status : "offline";
  let label = state.connected ? STATUS[status] || status : "Verbindung getrennt …";
  if (status === "running" && state.detail) label = state.detail;
  const actions = state.events.filter((e) => e.type === "action").slice(-5).reverse();
  let html = `<div class="act-head status" data-status="${esc(status)}" style="border:0;background:none;padding:0"><span class="status-dot"></span><span>${esc(label)}</span></div>`;
  if (state.question) {
    html += `<div class="q-text" style="margin:6px 0 0">${esc(state.question.question)}</div><button type="button" class="btn primary" data-goto="chat">Im Chat antworten</button>`;
  } else if (actions.length) {
    html += actions.map(renderStep).join("");
  } else {
    html += '<div class="act-empty">Hier siehst du, was Claude gerade tut.</div>';
  }
  box.innerHTML = html;
}

function updateJump() {
  const tl = $("timeline");
  const away = tl.scrollHeight - tl.scrollTop - tl.clientHeight > 300;
  $("jump").classList.toggle("hidden", !away);
}

function renderAll() {
  renderStatus();
  renderComposer();
  renderControl();
  renderTimeline();
}

/* ---------- actions ---------- */
async function send(event) {
  event?.preventDefault();
  const input = $("input");
  let text = input.value.trim();
  if (!text && !state.attachments.length) return;
  if (state.attachments.length) {
    const files = state.attachments.map((a) => a.path).join(", ");
    text = `${text}\n\n[Angehängte Dateien: ${files}]`.trim();
  }
  input.value = "";
  autosize();
  const attachments = state.attachments;
  state.attachments = [];
  renderComposer();
  try {
    const result = await api("api/message", { body: { text, model: state.model } });
    if (result.result === "queued") toast("In die Warteschlange gestellt.");
    state.stickToBottom = true;
  } catch (err) {
    input.value = text;
    state.attachments = attachments;
    renderComposer();
    toast("Senden fehlgeschlagen. Ist die Verbindung da?");
  }
}

async function answer(text) {
  if (!state.question || !text.trim()) return;
  try {
    await api("api/answer", { body: { id: state.question.id, text } });
  } catch {
    toast("Antwort konnte nicht gesendet werden.");
  }
}

function autosize() {
  const input = $("input");
  input.style.height = "auto";
  input.style.height = Math.min(input.scrollHeight, 180) + "px";
  $("btn-send").disabled = !input.value.trim() && !state.attachments.length;
}

async function upload(files) {
  for (const file of files) {
    const form = new FormData();
    form.append("file", file, file.name);
    try {
      toast(`Lade ${file.name} hoch …`);
      const data = await api("api/upload", { method: "POST", raw: form });
      for (const saved of data.files || []) state.attachments.push(saved);
      renderComposer();
      autosize();
    } catch {
      toast(`${file.name} konnte nicht hochgeladen werden.`);
    }
  }
}

/* ---------- drawer ---------- */
async function renderDrawer() {
  const body = $("drawer-body");
  document.querySelectorAll("#drawer-tabs button").forEach((b) => b.classList.toggle("active", b.dataset.view === state.drawerView));
  if (state.drawerView === "history") {
    body.innerHTML = '<div class="empty-list">Lade …</div>';
    try {
      const data = await api("api/sessions");
      if (!data.sessions.length) { body.innerHTML = '<div class="empty-list">Noch keine Unterhaltungen.</div>'; return; }
      body.innerHTML = `<div class="list">${data.sessions.map((s) => `
        <div class="item ${s.id === data.current ? "current" : ""}">
          <div class="item-main"><div class="item-title">${esc(s.title)}</div>
          <div class="item-sub">${fmtWhen(s.updated)} · ${s.steps} Schritte · ${fmtMoney(s.cost)}</div></div>
          ${s.id === data.current ? '<span class="item-sub">aktuell</span>' : `<button class="btn small" type="button" data-open="${esc(s.id)}">Öffnen</button><button class="btn icon subtle" type="button" title="Löschen" data-delete="${esc(s.id)}">${icon("trash")}</button>`}
        </div>`).join("")}</div>`;
    } catch {
      body.innerHTML = '<div class="empty-list">Der Verlauf konnte nicht geladen werden.</div>';
    }
  } else if (state.drawerView === "files") {
    body.innerHTML = '<div class="empty-list">Lade …</div>';
    try {
      const data = await api("api/files");
      const areas = { downloads: "Downloads", uploads: "Hochgeladen", share: "Austauschordner (/share/claude_computer)" };
      let html = `<button class="btn" type="button" data-upload="1">${icon("upload")} Datei für Claude hochladen</button>`;
      for (const [area, label] of Object.entries(areas)) {
        const files = data.files.filter((f) => f.area === area);
        html += `<div class="section-title">${esc(label)}</div>`;
        html += files.length ? `<div class="list">${files.map((f) => `
          <div class="item"><div class="item-main"><div class="item-title">${esc(f.name)}</div><div class="item-sub">${fmtSize(f.size)} · ${fmtWhen(f.mtime)}</div></div>
          <a class="btn icon subtle" title="Herunterladen" href="${esc(url(`api/files/${area}/${encodeURIComponent(f.name)}`).href)}" download>${icon("download")}</a></div>`).join("")}</div>`
          : '<div class="empty-list">Leer.</div>';
      }
      body.innerHTML = html;
    } catch {
      body.innerHTML = '<div class="empty-list">Die Dateien konnten nicht geladen werden.</div>';
    }
  } else {
    const s = state.settings;
    const effort = { low: "niedrig", medium: "mittel", high: "hoch", xhigh: "sehr hoch" }[s.effort] || s.effort;
    body.innerHTML = `
      <div class="section-title">Einstellungen</div>
      <dl class="kv">
        <dt>Standardmodell</dt><dd>${esc(s.model_label || "")}</dd>
        <dt>Denkaufwand</dt><dd>${esc(effort || "")}</dd>
        <dt>Bildschirm</dt><dd>${esc((s.screen || []).join(" × "))}</dd>
        <dt>Limit je Aufgabe</dt><dd>${fmtMoney(s.max_cost_usd)} · ${esc(s.max_steps)} Schritte</dd>
        <dt>Benachrichtigung</dt><dd>${s.notify_service ? esc(s.notify_service.split(", ").map((x) => "notify." + x).join(", ")) : "nur in Home Assistant"}</dd>
        <dt>Lokales Netz im Browser</dt><dd>${s.allow_local_network ? "erlaubt" : "gesperrt"}</dd>
        <dt>Home Assistant</dt><dd>${state.ha.connected ? "verbunden" : state.ha.enabled ? "verbindet …" : "nicht verfügbar"}</dd>
        <dt>Version</dt><dd>${esc(s.version || "")}</dd>
      </dl>
      <p class="help">Ändern kannst du das unter <b>Einstellungen → Apps → Claude Computer → Konfiguration</b>. Danach die App neu starten.</p>
      <div class="section-title">Aus Home Assistant starten</div>
      <p class="help">Jede Automation oder jedes Skript kann Claude eine Aufgabe geben:</p>
      <pre class="help">event: claude_computer_task
event_data:
  task: "Prüfe, ob es neue Firmware für meinen Router gibt"</pre>
      <p class="help">Der Sensor <code>sensor.claude_computer</code> zeigt, ob Claude gerade arbeitet.</p>`;
  }
}

function openDrawer(view) {
  if (view) state.drawerView = view;
  $("drawer").hidden = false;
  renderDrawer();
}

/* ---------- screen (noVNC) ---------- */
let rfb = null;
let vncTimer = null;
let vncWanted = false;
function screenVisible() {
  return !document.hidden && (window.matchMedia("(min-width: 900px)").matches || state.tab === "screen");
}
function syncVnc() {
  vncWanted = screenVisible();
  if (vncWanted && !rfb) connectVnc();
  if (!vncWanted && rfb) { const r = rfb; rfb = null; try { r.disconnect(); } catch {} }
}
function connectVnc() {
  clearTimeout(vncTimer);
  const target = url("websockify");
  target.protocol = location.protocol === "https:" ? "wss:" : "ws:";
  const overlay = $("vnc-overlay");
  overlay.hidden = false;
  overlay.querySelector("span").textContent = "Verbinde mit dem Bildschirm …";
  let instance;
  try {
    instance = new RFB($("vnc"), target.href, { wsProtocols: ["binary"] });
  } catch (err) {
    console.error(err);
    vncTimer = setTimeout(() => { if (vncWanted && !rfb) connectVnc(); }, 3000);
    return;
  }
  rfb = instance;
  instance.viewOnly = !state.userControl;
  instance.scaleViewport = true;
  instance.resizeSession = false;
  instance.qualityLevel = 6;
  instance.compressionLevel = 2;
  instance.showDotCursor = true;
  instance.background = "#000";
  instance.addEventListener("connect", () => { overlay.hidden = true; });
  instance.addEventListener("disconnect", () => {
    if (rfb === instance) rfb = null;
    if (!vncWanted) return;
    overlay.hidden = false;
    overlay.querySelector("span").textContent = "Bildschirm getrennt, verbinde neu …";
    vncTimer = setTimeout(() => { if (vncWanted && !rfb) connectVnc(); }, 2500);
  });
}

async function setControl(enabled) {
  try {
    await api("api/control", { body: { enabled } });
    state.userControl = enabled;
    renderControl();
    if (enabled && rfb) rfb.focus();
  } catch {
    toast("Umschalten fehlgeschlagen.");
  }
}

/* ---------- tabs & badges ---------- */
function badge(tab, on) {
  const b = document.querySelector(`#tabs button[data-tab="${tab}"] .badge`);
  if (b) b.hidden = !on;
}
function setTab(tab) {
  state.tab = tab;
  $("layout").dataset.tab = tab;
  document.querySelectorAll("#tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === tab));
  badge(tab, false);
  syncVnc();
  if (tab === "chat") { state.stickToBottom = true; scheduleTimeline(); }
}

/* ---------- wiring ---------- */
function wire() {
  $("brand-mark").innerHTML = icon("logo");
  $("btn-new").innerHTML = `${icon("plus")}<span>Neu</span>`;
  $("btn-menu").innerHTML = icon("menu");
  $("btn-attach").innerHTML = icon("attach");
  $("btn-stop").innerHTML = icon("stop");
  $("btn-send").innerHTML = icon("send");
  $("btn-watch").innerHTML = `${icon("eye")}Zuschauen`;
  $("btn-control").innerHTML = `${icon("hand")}Selbst steuern`;
  $("btn-type").innerHTML = `${icon("keyboard")}Text eingeben`;
  $("btn-fullscreen").innerHTML = icon("max");
  $("btn-drawer-close").innerHTML = icon("x");

  $("composer").addEventListener("submit", send);
  $("input").addEventListener("input", autosize);
  $("input").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); }
  });
  $("btn-stop").addEventListener("click", async () => {
    try { await api("api/stop", { body: {} }); } catch { toast("Stoppen fehlgeschlagen."); }
  });
  $("btn-new").addEventListener("click", async () => {
    if (busy()) { toast("Claude arbeitet noch. Stoppe die Aufgabe zuerst."); return; }
    try { await api("api/new", { body: {} }); $("input").focus(); } catch { toast("Das ging gerade nicht."); }
  });
  $("btn-menu").addEventListener("click", () => openDrawer());
  $("btn-drawer-close").addEventListener("click", () => ($("drawer").hidden = true));
  $("drawer").addEventListener("click", async (e) => {
    if (e.target === $("drawer")) { $("drawer").hidden = true; return; }
    const tab = e.target.closest("[data-view]");
    if (tab) { state.drawerView = tab.dataset.view; renderDrawer(); return; }
    const open = e.target.closest("[data-open]");
    if (open) {
      try { await api(`api/sessions/${open.dataset.open}/open`, { body: {} }); $("drawer").hidden = true; }
      catch { toast("Öffnen geht nicht, solange Claude arbeitet."); }
      return;
    }
    const del = e.target.closest("[data-delete]");
    if (del) {
      if (!confirm("Diese Unterhaltung löschen?")) return;
      try { await api(`api/sessions/${del.dataset.delete}`, { method: "DELETE" }); renderDrawer(); } catch { toast("Löschen fehlgeschlagen."); }
      return;
    }
    if (e.target.closest("[data-upload]")) $("file-input").click();
  });
  $("btn-attach").addEventListener("click", () => $("file-input").click());
  $("file-input").addEventListener("change", async (e) => {
    const files = [...e.target.files];
    e.target.value = "";
    await upload(files);
    if (!$("drawer").hidden && state.drawerView === "files") renderDrawer();
  });
  $("attachments").addEventListener("click", (e) => {
    const btn = e.target.closest("[data-remove]");
    if (btn) { state.attachments.splice(Number(btn.dataset.remove), 1); renderComposer(); autosize(); }
  });
  $("model").addEventListener("change", (e) => { state.model = e.target.value; });

  const tl = $("timeline");
  tl.addEventListener("scroll", updateJump, { passive: true });
  $("jump").addEventListener("click", () => { tl.scrollTop = tl.scrollHeight; updateJump(); });
  tl.addEventListener("click", (e) => {
    const target = e.target.closest("[data-act]");
    if (!target) return;
    const act = target.dataset.act;
    if (act === "group") {
      const id = Number(target.dataset.id);
      if (state.openGroups.has(id)) state.openGroups.delete(id); else state.openGroups.add(id);
      renderTimeline();
    } else if (act === "thinking") {
      const id = Number(target.dataset.id);
      if (state.openThinking.has(id)) state.openThinking.delete(id); else state.openThinking.add(id);
      renderTimeline();
    } else if (act === "shot") {
      const box = $("lightbox");
      box.querySelector("img").src = url("api/shot/" + target.dataset.shot).href;
      box.hidden = false;
    } else if (act === "option") {
      answer(target.dataset.value);
    } else if (act === "example") {
      $("input").value = target.textContent;
      autosize();
      $("input").focus();
    }
  });
  tl.addEventListener("submit", (e) => {
    const form = e.target.closest('[data-act="qform"]');
    if (!form) return;
    e.preventDefault();
    const value = form.answer.value;
    if (value.trim()) answer(value);
  });

  $("lightbox").addEventListener("click", () => ($("lightbox").hidden = true));
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") { $("lightbox").hidden = true; $("drawer").hidden = true; $("type-sheet").hidden = true; }
  });

  $("btn-watch").addEventListener("click", () => setControl(false));
  $("btn-control").addEventListener("click", () => setControl(true));
  $("btn-fullscreen").addEventListener("click", () => {
    const pane = $("pane-screen");
    if (document.fullscreenElement) document.exitFullscreen();
    else if (pane.requestFullscreen) pane.requestFullscreen().catch(() => toast("Vollbild wird hier nicht unterstützt."));
  });
  $("btn-type").addEventListener("click", () => {
    $("type-sheet").hidden = false;
    $("type-text").value = "";
    $("type-text").focus();
  });
  $("type-show").addEventListener("change", (e) => { $("type-text").type = e.target.checked ? "text" : "password"; });
  $("type-cancel").addEventListener("click", () => ($("type-sheet").hidden = true));
  $("type-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const text = $("type-text").value;
    try {
      if (text) await api("api/type", { body: { text } });
      if ($("type-enter").checked) await api("api/type", { body: { key: "Return" } });
      $("type-sheet").hidden = true;
      $("type-text").value = "";
    } catch (err) {
      toast(err.status === 409 ? "Schalte zuerst auf „Selbst steuern“." : "Tippen fehlgeschlagen.");
    }
  });

  document.querySelectorAll("#tabs button").forEach((b) => b.addEventListener("click", () => setTab(b.dataset.tab)));
  $("screen-activity").addEventListener("click", (e) => {
    if (e.target.closest("[data-goto]")) setTab("chat");
    const shot = e.target.closest('[data-act="shot"]');
    if (shot) { const box = $("lightbox"); box.querySelector("img").src = url("api/shot/" + shot.dataset.shot).href; box.hidden = false; }
  });
  document.addEventListener("visibilitychange", () => { sendVisibility(); syncVnc(); });
  window.matchMedia("(min-width: 900px)").addEventListener("change", syncVnc);
  setInterval(renderRunInfo, 1000);
}

wire();
connect();
syncVnc();
