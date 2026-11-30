/* Control-room dashboard (vanilla JS). Admin SSE is separate from device WS. */
"use strict";
const $ = (id) => document.getElementById(id);
const TERMINAL = new Set(["completed", "failed", "timed_out"]);
const PAGE_SIZE = 50;
const ERR_KO = {
  DEVICE_OFFLINE: "장치가 오프라인입니다. 연결 후 다시 시도하세요.",
  DEVICE_BUSY: "장치가 다른 질의를 처리 중입니다. 잠시 후 다시 시도하세요.",
  CAMERA_UNAVAILABLE: "장치 카메라를 사용할 수 없습니다. 앱 상태를 확인하세요.",
  VLM_FAILURE: "장치 모델 추론에 실패했습니다. 앱 로그를 확인하세요.",
  QUERY_TIMEOUT: "제한 시간 내 응답이 없습니다. 다시 질문하세요.",
  QUERY_EXPIRED: "질의 유효기간이 지났습니다. 새로 질문하세요.",
  INVALID_PAYLOAD: "입력 값을 확인하세요.",
  INTERNAL_ERROR: "서버 오류입니다. 서버 로그를 확인하세요.",
};

// state
let pollTimer = null, activeRequest = null, dashTimer = null;
let maxSeenId = null, oldestLoadedId = null; // timeline cursors (top-incremental / bottom-older)
let timelineGeneration = 0;
let historyCleanupRun = null;
let devicesCache = [], latestByDev = new Map();
let soundOn = localStorage.getItem("edge_sound") !== "off";
let audioCtx = null;
let analysisController = null;
let agentRun = null;
let agentConversationId = agentUUID();
let monitorSession = null;
let photoView = null;

// Keep the device/auth bar visible below a wrapping critical alarm while scrolling.
if (typeof ResizeObserver !== "undefined") {
  const alarmSize = new ResizeObserver(() => {
    document.documentElement.style.setProperty("--alarm-offset", `${$("alarm-banner").getBoundingClientRect().height}px`);
  });
  alarmSize.observe($("alarm-banner"));
}

const token = () => sessionStorage.getItem("edge_admin_token");
function authHeaders() {
  return { "Content-Type": "application/json", "Authorization": `Bearer ${token()}` };
}
function fail(msg) { $("global-error").textContent = localTimeText(msg || ""); }
function toKo(code, fallback) { return localTimeText(ERR_KO[code] || fallback || "요청에 실패했습니다."); }

// XSS-safe markdown-lite (render then only our tags)
function escHTML(s) { return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); }
function mdLite(text) {
  const out = [];
  let list = null;
  const closeList = () => { if (list) { out.push(`</${list}>`); list = null; } };
  for (const raw of localTimeText(text).split("\n")) {
    const ind = raw.match(/^\s*/)[0].length;
    const line = escHTML(raw).replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
    if (!line.trim()) { closeList(); continue; }
    const mNum = line.match(/^(?:&nbsp;|\s)*\d+\.\s+(.*)$/);
    const mBul = line.match(/^(?:&nbsp;|\s)*[*-]\s+(.*)$/);
    if (mNum || mBul) {
      const want = mNum ? "ol" : "ul";
      if (list !== want) { closeList(); out.push(`<${list = want} class="mlist">`); }
      const pad = ind >= 2 ? ` style="margin-left:${Math.min(ind, 8)}ch"` : "";
      out.push(`<li${pad}>${(mNum || mBul)[1]}</li>`);
    } else { closeList(); out.push(`<p>${line}</p>`); }
  }
  closeList();
  return out.join("");
}
function renderMD(id, text) { $(id).innerHTML = mdLite(text); }

function updateClock() { // topbar clock, minute precision (MM-DD HH:mm)
  $("live-clock").textContent = fmtDT(new Date().toISOString()).slice(0, -3);
}
function rel(ts) {
  if (!ts) return "-";
  const t = Date.parse(ts);
  if (isNaN(t)) return "-";
  let s = Math.max(0, (Date.now() - t) / 1000);
  if (s < 60) return `${Math.floor(s)}초 전`;
  if (s < 3600) return `${Math.floor(s / 60)}분 전`;
  if (s < 86400) return `${Math.floor(s / 3600)}시간 전`;
  return `${Math.floor(s / 86400)}일 전`;
}

function localTimezone() {
  return Intl.DateTimeFormat().resolvedOptions().timeZone || "Asia/Seoul";
}
function displayDate(value) {
  const parts = typeof value === "string" && value.match(/^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::(\d{2})(?:\.\d+)?)?(?:Z|[+-]\d{2}:?\d{2})$/);
  if (!parts || +parts[4] > 23 || +parts[5] > 59 || +parts[6] > 59) return null;
  const calendar = new Date(0);
  calendar.setUTCFullYear(+parts[1], +parts[2] - 1, +parts[3]);
  const date = new Date(value);
  return calendar.getUTCFullYear() === +parts[1] && calendar.getUTCMonth() === +parts[2] - 1 && calendar.getUTCDate() === +parts[3] && !isNaN(date.getTime()) ? date : null;
}
function localTimeText(value) {
  return String(value ?? "").replace(/(?<![\w])(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)[ \t]*(Z|[+-]\d{2}:?\d{2})(?:[ \t]*\((?:UTC|GMT|[A-Za-z_+-]+(?:\/[A-Za-z0-9_+.-]+)+)\))?(?![\w:+-])/g,
    (original, date, clock, offset) => {
      const stamp = `${date}T${clock}${offset}`;
      return displayDate(stamp) ? agentTime(stamp) : original;
    });
}

function localJSON(value) {
  if (typeof value === "string") return localTimeText(value);
  if (Array.isArray(value)) return value.map(localJSON);
  if (value && typeof value === "object") return Object.fromEntries(Object.entries(value).map(([key, item]) => [key, localJSON(item)]));
  return value;
}
function fmtDT(ts) {
  const d = displayDate(ts);
  if (!d) return "-";
  const p = (n) => String(n).padStart(2, "0");
  return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}`;
}

async function api(path, opts = {}) {
  const r = await fetch(path, opts);
  if (r.status === 401 || r.status === 403) { showLogin(); throw new Error("auth"); }
  return r;
}

/* alarm (panel: warning/critical stay until dismissed; banner+sound on arrival) */
function beep(n = 3) {
  if (!soundOn) return;
  try {
    audioCtx = audioCtx || new (window.AudioContext || window.webkitAudioContext)();
    if (audioCtx.state === "suspended") audioCtx.resume().catch(() => {});
    const t0 = audioCtx.currentTime + 0.05;
    Array.from({ length: n }, (_, i) => i * 0.35).forEach((off) => {
      const o = audioCtx.createOscillator(), g = audioCtx.createGain();
      o.type = "square"; o.frequency.value = 880;
      g.gain.setValueAtTime(0.08, t0 + off);
      g.gain.exponentialRampToValueAtTime(0.001, t0 + off + 0.3);
      o.connect(g).connect(audioCtx.destination); o.start(t0 + off); o.stop(t0 + off + 0.32);
    });
  } catch (e) { /* audio unavailable */ }
}
function alarmKey(rep) { return `${rep.device_id}/${rep.message_id}`; }
function loadKeySet(key) {
  try { return new Set(JSON.parse(localStorage.getItem(key)) || []); } catch (error) { return new Set(); }
}
let activeAlerts = [];
let currentAlarmKey = null;
let alarmTotal = 0;
let eventAlarmSession = null;
function raiseAlarm(rep, isNew = false) {
  currentAlarmKey = alarmKey(rep);
  $("alarm-text").textContent = localTimeText(`[CRITICAL] ${rep.device_id} · ${rep.payload.event_code}: ${rep.payload.text || ""}`);
  $("alarm-banner").hidden = false;
  if (isNew) beep(3);
}
function addAlert(rep, isNew = false, render = true) {
  const key = alarmKey(rep);
  if (activeAlerts.some(item => item._key === key)) return;
  activeAlerts.push({ _key: key, device_id: rep.device_id, message_id: rep.message_id,
    event_code: rep.payload.event_code || "-", severity: rep.payload.severity || "warning",
    text: rep.payload.text || "", received_at: rep.received_at });
  if (render) renderAlertPanel();
  if (isNew) beep(rep.payload.severity === "critical" ? 3 : 1);
}
function applyEventAlarmFeed(session, data, notify) {
  const fresh = [...data.alarms, ...(data.critical ? [data.critical] : [])].filter(item => item.id > session.latestId);
  activeAlerts = [];
  for (const item of data.alarms) addAlert(item, false, false);
  alarmTotal = data.total;
  currentAlarmKey = null; $("alarm-banner").hidden = true;
  if (data.critical) raiseAlarm(data.critical);
  renderAlertPanel();
  $("alert-empty").textContent = "현재 활성 알람이 없습니다";
  if (notify && fresh.length) beep(fresh.some(item => item.payload.severity === "critical") ? 3 : 1);
  session.latestId = Math.max(session.latestId, data.latest_id);
  session.hydrated = true;
}
async function eventAlarmFetch(session, path, options = {}) {
  const response = await fetch(path, { ...options, signal: session.controller.signal,
    headers: { "Content-Type": "application/json", "Authorization": `Bearer ${session.token}` } });
  // 이전 로그인 응답의 401/403이 새 로그인을 해제하지 못하게 한다.
  if (session !== eventAlarmSession || token() !== session.token) throw new DOMException("종료된 로그인 요청", "AbortError");
  if (response.status === 401 || response.status === 403) { showLogin(); throw new Error("auth"); }
  return response;
}
async function migrateEventAlarmKeys(session) {
  if (session.migrated) return;
  const keys = [...new Set([...loadKeySet("edge_alert_dismissed"), ...loadKeySet("edge_alarm_banner_dismissed")])].slice(-1000);
  const uuid = /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
  const events = keys.map(key => typeof key === "string" ? key.split("/") : []).filter(parts =>
    parts.length === 2 && /^[A-Za-z0-9_-]{1,64}$/.test(parts[0]) && uuid.test(parts[1]));
  if (events.length) {
    const inventoryResponse = await eventAlarmFetch(session, "/api/v1/devices", { headers: authHeaders(), signal: session.controller.signal });
    if (!inventoryResponse.ok) throw new Error("이전 알람 확인 상태를 이관하지 못했습니다.");
    const inventory = await inventoryResponse.json();
    const registered = new Set(inventory.devices.map(device => device.device_id));
    const valid = events.filter(parts => registered.has(parts[0])).map(parts => ({ device_id: parts[0], message_id: parts[1] }));
    if (eventAlarmSession !== session || token() !== session.token) return;
    if (valid.length) {
      const response = await eventAlarmFetch(session, "/api/v1/event-alarms/acknowledge", { method: "POST", headers: authHeaders(),
        signal: session.controller.signal, body: JSON.stringify({ events: valid }) });
      if (!response.ok) throw new Error("이전 알람 확인 상태를 이관하지 못했습니다.");
    }
  }
  if (eventAlarmSession !== session || token() !== session.token) return;
  for (const key of ["edge_alerts", "edge_alert_dismissed", "edge_alarm_banner_dismissed"]) localStorage.removeItem(key);
  session.migrated = true;
}
async function refreshEventAlarms(session = eventAlarmSession) {
  if (!session || session !== eventAlarmSession || session.acknowledging) return;
  if (session.refreshing) { session.again = true; return; }
  session.refreshing = true;
  const version = session.version;
  let migrationError = "";
  try {
    try { await migrateEventAlarmKeys(session); } catch (error) { migrationError = "이전 알람 확인 상태 이관에 실패했습니다. 다시 연결되면 재시도합니다."; }
    if (session !== eventAlarmSession || token() !== session.token) return;
    const response = await eventAlarmFetch(session, "/api/v1/event-alarms", { headers: authHeaders(), signal: session.controller.signal });
    if (!response.ok) throw new Error("알람 상태를 불러오지 못했습니다.");
    const data = await response.json();
    if (session !== eventAlarmSession || token() !== session.token || version !== session.version || session.acknowledging) return;
    applyEventAlarmFeed(session, data, session.hydrated);
    $("event-alarm-error").textContent = migrationError;
  } catch (error) {
    if (session !== eventAlarmSession || error.name === "AbortError") return;
    $("event-alarm-error").textContent = "알람 상태를 불러오지 못했습니다. 기존 알람은 유지됩니다.";
    if (!session.hydrated) $("alert-empty").textContent = "알람 상태를 확인하지 못했습니다.";
  } finally {
    session.refreshing = false;
    if (session === eventAlarmSession && session.again) { session.again = false; refreshEventAlarms(session); }
  }
}
function stopEventAlarms() {
  const session = eventAlarmSession; eventAlarmSession = null;
  if (session) session.controller.abort();
  activeAlerts = []; alarmTotal = 0; currentAlarmKey = null;
  $("alarm-banner").hidden = true; $("event-alarm-error").textContent = "";
  renderAlertPanel();
}
function startEventAlarms() {
  stopEventAlarms();
  const session = { token: token(), controller: new AbortController(), version: 0, latestId: 0,
    hydrated: false, migrated: false, refreshing: false, again: false, acknowledging: false };
  eventAlarmSession = session;
  $("alert-empty").textContent = "알람 상태를 확인하고 있습니다…";
  refreshEventAlarms(session);
}
function invalidateEventAlarms() {
  if (eventAlarmSession) { eventAlarmSession.version++; refreshEventAlarms(); }
}
async function acknowledgeEventAlarms(body) {
  const session = eventAlarmSession;
  if (!session || session.acknowledging) return;
  session.acknowledging = true; session.version++;
  renderAlertPanel(); $("event-alarm-error").textContent = "";
  try {
    const response = await eventAlarmFetch(session, "/api/v1/event-alarms/acknowledge", { method: "POST", headers: authHeaders(),
      signal: session.controller.signal, body: JSON.stringify(body) });
    if (!response.ok) throw new Error("알람 확인을 저장하지 못했습니다.");
    const data = await response.json();
    if (session !== eventAlarmSession || token() !== session.token) return;
    session.version++;
    applyEventAlarmFeed(session, data, session.hydrated);
  } catch (error) {
    if (session === eventAlarmSession && error.name !== "AbortError") $("event-alarm-error").textContent = "알람 확인을 저장하지 못했습니다. 알람을 유지합니다. 다시 시도해 주세요.";
  } finally {
    session.acknowledging = false;
    if (session === eventAlarmSession) renderAlertPanel();
  }
}
async function dismissAlert(key) {
  const [device_id, message_id] = key.split("/");
  return acknowledgeEventAlarms({ events: [{ device_id, message_id }] });
}
async function dismissAlarmBanner() {
  if (currentAlarmKey) return dismissAlert(currentAlarmKey);
}
async function clearAlerts() { return acknowledgeEventAlarms({ all: true }); }
function renderAlertPanel() {
  const ls = $("alert-list");
  $("alert-panel").dataset.severity = (currentAlarmKey || activeAlerts.some(a => a.severity === "critical")) ? "critical"
    : activeAlerts.some(a => a.severity === "warning") ? "warning" : "neutral";
  ls.innerHTML = "";
  for (const a of activeAlerts) {
    const row = document.createElement("div");
    row.className = `alert-row ${a.severity}`;
    const head = document.createElement("div"); head.className = "alert-head";
    const lab = document.createElement("strong");
    lab.textContent = `[${a.severity.toUpperCase()}] ${a.device_id} · ${a.event_code}`;
    const tm = document.createElement("span"); tm.className = "muted"; tm.textContent = a.received_at ? fmtDT(a.received_at) : "-";
    head.append(lab, tm);
    const body = document.createElement("details"); body.className = "alert-content";
    const summary = document.createElement("summary"); summary.textContent = "알람 내용 펼치기";
    const preview = document.createElement("span"); preview.className = "alert-preview"; preview.textContent = localTimeText(a.text);
    const full = document.createElement("p"); full.className = "alert-full"; full.textContent = localTimeText(a.text);
    summary.appendChild(preview);
    body.append(summary, full);
    const x = document.createElement("button"); x.className = "xbtn"; x.type = "button"; x.textContent = "✕";
    x.title = "모든 브라우저에서 이 알람 확인";
    x.disabled = !!eventAlarmSession?.acknowledging;
    x.addEventListener("click", () => dismissAlert(a._key));
    row.append(head, body, x);
    ls.appendChild(row);
  }
  $("alert-empty").hidden = activeAlerts.length > 0;
  const n = alarmTotal;
  $("alarm-dismiss").disabled = !!eventAlarmSession?.acknowledging;
  $("alert-clear").disabled = !!eventAlarmSession?.acknowledging;
  $("alarm-btn").hidden = n === 0;
  $("alarm-btn").textContent = `🔔 ${n}`;
}
$("alarm-btn").addEventListener("click", () => {
  $("alert-panel").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" });
});
$("alert-clear").addEventListener("click", clearAlerts);
$("alarm-dismiss").addEventListener("click", dismissAlarmBanner);
$("sound-toggle").addEventListener("click", () => {
  soundOn = !soundOn;
  localStorage.setItem("edge_sound", soundOn ? "on" : "off");
  paintSound();
});
function paintSound() { $("sound-toggle").textContent = soundOn ? "🔊" : "🔇"; }
$("fullscreen-btn").addEventListener("click", () => {
  if (document.fullscreenElement) document.exitFullscreen();
  else document.documentElement.requestFullscreen().catch(() => {});
});

/* devices grid */
function observationSource(item) {
  return item.source === "monitor_query" || item.type === "query_result" ? "감시 분석" : item.type === "event" ? "이벤트" : "주기 보고";
}
function observationTime(item) {
  const value = item.received_at || "";
  const milliseconds = Date.parse(value);
  if (!Number.isFinite(milliseconds)) return -Infinity;
  const fraction = /\.(\d+)(?:Z|[+-]\d\d:\d\d)$/.exec(value)?.[1] || "";
  return milliseconds * 1000 + Number(fraction.padEnd(6, "0").slice(3, 6));
}
function rememberLatest(item) {
  if (!item) return;
  const old = latestByDev.get(item.device_id);
  const currentTime = observationTime(item), previousTime = old ? observationTime(old) : -Infinity;
  if (!old || currentTime > previousTime || (currentTime === previousTime && item.source === "monitor_query")) latestByDev.set(item.device_id, item);
}
function renderDevices() {
  const grid = $("device-grid");
  grid.innerHTML = "";
  let online = 0;
  for (const d of devicesCache) {
    if (d.connection_state === "online") online += 1;
    const c = document.createElement("div");
    c.className = `dev-card ${d.connection_state}`;
    c.tabIndex = 0;
    c.setAttribute("role", "button");
    c.setAttribute("aria-haspopup", "dialog");
    c.setAttribute("aria-label", `${d.device_id} 장치 상태 및 최근 분석 상세 보기`);
    c.addEventListener("click", () => openDeviceDetail(d));
    c.addEventListener("keydown", event => {
      if (event.key === "Enter" || event.key === " ") { event.preventDefault(); openDeviceDetail(d); }
    });
    const head = document.createElement("div"); head.className = "dev-head";
    const dot = document.createElement("span");
    dot.className = d.connection_state === "online" ? "dot online" : "dot offline";
    const name = document.createElement("strong"); name.textContent = d.device_id;
    name.title = d.device_id;
    const st = document.createElement("span"); st.textContent = d.connection_state;
    head.append(dot, name, st);
    c.appendChild(head);
    const meta = document.createElement("div"); meta.className = "muted";
    meta.textContent = `마지막 수신 ${rel(d.last_seen_at).replace(/ 전$/, " 경과")}`;
    meta.title = d.last_seen_at ? fmtDT(d.last_seen_at) : "수신 시각 미확인";
    const chips = document.createElement("div"); chips.className = "chips";
    const s = d.status;
    const pair = (label, v) => { const sp = document.createElement("span"); sp.className = "chip"; sp.textContent = `${label} ${v}`; return sp; };
    chips.append(
      pair("배터리", s?.battery_percent == null ? "-" : `${s.battery_percent}%`),
      pair("카메라", s?.camera_state || "-"),
      pair("VLM", s?.vlm_state || "-"),
    );
    c.append(chips, meta);
    const last = latestByDev.get(d.device_id);
    const snip = document.createElement("div"); snip.className = "snippet";
    if (last) {
      const preview = document.createElement("span");
      preview.className = "snippet-preview";
      preview.textContent = `${observationSource(last)} · ${reportText(last)}`;
      preview.title = "장치 카드를 클릭하면 전체 내용을 볼 수 있습니다";
      snip.appendChild(preview);
    } else { snip.textContent = "최근 보고 없음"; }
    c.appendChild(snip);
    grid.appendChild(c);
  }
  $("online-count").textContent = `ONLINE ${online}/${devicesCache.length}`;
  $("device-status").textContent = devicesCache.length ? "" : "등록된 장치가 없습니다.";
}

function reportText(r) {
  const p = r.payload || {};
  return localTimeText(p.text || p.answer || p.event_code || JSON.stringify(p));
}

async function loadDevices(quiet = false) {
  const sessionToken = token();
  const generation = timelineGeneration;
  try {
    const r = await api("/api/v1/devices", { headers: authHeaders() });
    const data = await r.json();
    if (token() !== sessionToken || generation !== timelineGeneration) return;
    devicesCache = data.devices;
    const sel = $("device-select");
    const prev = sessionStorage.getItem("edge_device") || sel.value;
    sel.innerHTML = "";
    let firstOnline = null;
    for (const d of devicesCache) {
      rememberLatest(d.latest_observation);
      const o = document.createElement("option");
      o.value = d.device_id;
      o.textContent = `${d.device_id} (${d.connection_state})`;
      if (!firstOnline && d.connection_state === "online") firstOnline = d.device_id;
      sel.appendChild(o);
    }
    if (devicesCache.some((d) => d.device_id === prev)) sel.value = prev;
    else if (firstOnline) sel.value = firstOnline;
    if (sel.value) sessionStorage.setItem("edge_device", sel.value);
    renderDevices();
    updatePhotoAvailability();
    if (monitorSession) renderMonitorJobs(monitorSession);
    fail("");
  } catch (e) { if (e.message !== "auth" && !quiet) fail("장치 목록을 불러오지 못했습니다."); }
}

/* timeline: incremental fresh rows on top; older pages appended via before_id */
function makeRow(rep) {
  const tr = document.createElement("tr");
  const tdt = document.createElement("td"); tdt.textContent = fmtDT(rep.received_at);
  tdt.title = `${agentTime(rep.received_at)} / 단말 ${agentTime(rep.device_timestamp)}`;
  const tdd = document.createElement("td"); tdd.textContent = rep.device_id;
  const tdk = document.createElement("td"); tdk.textContent = rep.type;
  const tdc = document.createElement("td"); tdc.textContent = reportText(rep);
  tr.append(tdt, tdd, tdk, tdc);
  tr.className = "report-row";
  tr.style.cursor = "pointer";
  tr.title = "클릭하면 상세를 볼 수 있습니다";
  tr.tabIndex = 0;
  tr.addEventListener("keydown", event => {
    if (event.key === "Enter" || event.key === " ") { event.preventDefault(); openDetail(rep); }
  });
  tr.addEventListener("click", () => openDetail(rep));
  return tr;
}

async function pollTimeline() {
  const sessionToken = token();
  const generation = timelineGeneration;
  try {
    const r = await api(`/api/v1/reports?limit=${PAGE_SIZE}`, { headers: authHeaders() });
    const rows = (await r.json()).reports;
    if (token() !== sessionToken || generation !== timelineGeneration) return;
    const tb = $("report-rows");
    const firstLoad = maxSeenId == null; // 타임라인 최초 조회에는 전체 묶음을 표시한다.
    const fresh = firstLoad ? rows : rows.filter((x) => x.id > maxSeenId);
    // API rows are newest first; prepend oldest first to preserve that order.
    for (const rep of [...fresh].reverse()) {
      tb.insertBefore(makeRow(rep), tb.firstChild);
      rememberLatest(rep);
    }
    if (rows.length) {
      maxSeenId = Math.max(maxSeenId == null ? 0 : maxSeenId, ...rows.map((x) => x.id));
      oldestLoadedId = Math.min(oldestLoadedId ?? Infinity, ...rows.map((x) => x.id));
    }
    $("report-empty").hidden = tb.children.length > 0;
    renderDevices();
    fail("");
  } catch (e) { if (e.message !== "auth") fail("타임라인을 불러오지 못했습니다."); }
}

async function loadOlder() {
  if (oldestLoadedId == null) return;
  const sessionToken = token(), generation = timelineGeneration;
  try {
    const r = await api(`/api/v1/reports?limit=${PAGE_SIZE}&before_id=${oldestLoadedId}`, { headers: authHeaders() });
    const rows = (await r.json()).reports;
    if (token() !== sessionToken || generation !== timelineGeneration) return;
    const tb = $("report-rows");
    for (const rep of rows) tb.appendChild(makeRow(rep));
    if (rows.length) {
      oldestLoadedId = Math.min(...rows.map((x) => x.id));
      for (const rep of rows) rememberLatest(rep);
    }
    $("more-btn").hidden = rows.length < PAGE_SIZE; // full page -> older may exist
    fail("");
  } catch (e) { if (e.message !== "auth") fail("이전 기록을 불러오지 못했습니다."); }
}

function resetTimeline() {
  timelineGeneration++;
  $("report-rows").innerHTML = "";
  maxSeenId = null; oldestLoadedId = null;
  $("more-btn").hidden = true;
}

/* detail modal (structured) */
function renderStructured(p) {
  const wrap = document.createElement("div");
  const text = typeof p.text === "string" ? p.text : p.answer;
  if (typeof text === "string") {
    const box = document.createElement("div");
    box.className = "md-body";
    box.innerHTML = mdLite(text);
    wrap.appendChild(box);
  }
  const kv = [["event_code", p.event_code], ["severity", p.severity],
              ["analysis_kind", p.analysis_kind], ["capture_timestamp", p.capture_timestamp]];
  const dl = document.createElement("dl");
  dl.className = "kvs";
  for (const [k, v] of kv) {
    if (v != null && k in p) {
      const dt = document.createElement("dt"); dt.textContent = k;
      const dd = document.createElement("dd"); dd.textContent = k === "capture_timestamp" ? fmtDT(v) : v;
      dl.append(dt, dd);
    }
  }
  if (dl.children.length) wrap.appendChild(dl);
  return wrap;
}

function openDetail(r) {
  resetPhotoView();
  const p = r.payload || {};
  $("detail-title").textContent = `${observationSource(r)} · ${r.message_id || r.request_id || "-"}`;
  const bits = [`출처 ${observationSource(r)}`, `수신 ${agentTime(r.received_at)}`, `단말 ${agentTime(r.device_timestamp)}`, `장치 ${r.device_id}`];
  if (r.request_id) bits.push(`요청 ${r.request_id}`);
  if (r.job_id) bits.push(`Job ${r.job_id}`);
  if (p.inference_ms != null) bits.push(`추론 ${p.inference_ms}ms`);
  $("detail-meta").textContent = bits.join(" · ");
  const body = document.getElementById("detail-body");
  body.innerHTML = "";
  body.appendChild(renderStructured(p));
  const det = document.createElement("details");
  const sum = document.createElement("summary"); sum.textContent = "JSON 보기 (로컬 시각)";
  const pre = document.createElement("pre");
  pre.id = "detail-payload";
  pre.textContent = JSON.stringify(localJSON(p), null, 2);
  det.append(sum, pre);
  body.appendChild(det);
  $("detail-dialog").showModal();
}

function openDeviceDetail(device) {
  const last = latestByDev.get(device.device_id);
  openDetail(last || { type: "device", device_id: device.device_id, payload: {} });
  $("detail-title").textContent = `장치 상세 · ${device.device_id}`;
  const body = $("detail-body");
  if (!last) { body.replaceChildren(); $("detail-meta").textContent = "최근 수신된 보고·이벤트가 없습니다."; }
  const section = document.createElement("section");
  const heading = document.createElement("h3"); heading.textContent = "장치 상태";
  const fields = document.createElement("dl"); fields.className = "kvs";
  const status = device.status || {};
  for (const [label, value] of [
    ["장치 ID", device.device_id], ["이름", device.name], ["연결 상태", device.connection_state],
    ["배터리", status.battery_percent == null ? "-" : `${status.battery_percent}%`],
    ["카메라", status.camera_state], ["VLM", status.vlm_state],
    ["마지막 수신", agentTime(device.last_seen_at)], ["상태 갱신", agentTime(status.received_at)], ["앱 버전", device.app_version],
  ]) {
    const term = document.createElement("dt"); term.textContent = label;
    const description = document.createElement("dd"); description.textContent = value ?? "-";
    fields.append(term, description);
  }
  const raw = document.createElement("details");
  const summary = document.createElement("summary"); summary.textContent = "장치 JSON 보기 (로컬 시각)";
  const pre = document.createElement("pre"); pre.textContent = JSON.stringify(localJSON(device), null, 2);
  raw.append(summary, pre); section.append(heading, fields, raw);
  if (last) {
    const observation = document.createElement("h3"); observation.textContent = "최근 관찰 원문";
    section.appendChild(observation);
  }
  body.prepend(section);
  mountPhotoView(device, section);
}

/* E-23: explicit photos only. The phone checks its local sharing permission. */
function clearPhotoImage(view) {
  clearTimeout(view.expiryTimer);
  if ($("photo-dialog").open) $("photo-dialog").close();
  view.image.hidden = true;
  view.image.removeAttribute("src");
  if (view.url) URL.revokeObjectURL(view.url);
  view.url = null;
}
function resetPhotoView() {
  const view = photoView;
  photoView = null;
  if (!view) return;
  view.controller?.abort();
  clearTimeout(view.timeoutTimer);
  clearPhotoImage(view);
}
$("detail-dialog").addEventListener("close", () => { if (!$("detail-dialog").open) resetPhotoView(); });
function closePhotoDialog() {
  if (photoView) clearPhotoImage(photoView);
  else $("photo-dialog").close();
}
$("photo-close-btn").addEventListener("click", closePhotoDialog);
$("photo-dialog").addEventListener("cancel", event => { event.preventDefault(); closePhotoDialog(); });
$("photo-dialog").addEventListener("close", () => {
  if (!$("photo-dialog").open && photoView) clearPhotoImage(photoView);
});
$("photo-image").addEventListener("error", () => {
  const view = photoView;
  if (!view?.url || !view.image.hasAttribute("src")) return;
  clearPhotoImage(view); view.status.textContent = "사진을 표시하지 못했습니다. 새 사진을 요청하세요.";
});
function updatePhotoAvailability() {
  const view = photoView;
  if (!view) return;
  const device = devicesCache.find(item => item.device_id === view.device.device_id) || view.device;
  const unavailable = device.connection_state !== "online" ? "장치가 오프라인입니다." :
    device.photo_supported !== true ? "이 장치는 현장 사진 공유 기능을 지원하지 않습니다." : "";
  view.button.disabled = view.busy || !!unavailable;
  view.button.title = unavailable;
  if (unavailable) {
    view.controller?.abort();
    view.key = null;
    clearPhotoImage(view);
    view.status.textContent = unavailable;
  }
}
function mountPhotoView(device, parent) {
  const panel = document.createElement("section"); panel.className = "photo-panel";
  const button = document.createElement("button"); button.type = "button";
  button.id = "photo-view-btn"; button.textContent = "현장 사진 보기";
  const status = document.createElement("p"); status.id = "photo-status"; status.setAttribute("role", "status");
  status.setAttribute("aria-live", "polite"); status.textContent = "요청 시 스마트폰에서 공유 허용 여부를 확인합니다.";
  const image = $("photo-image");
  panel.append(button, status); parent.appendChild(panel);
  const view = photoView = { device, button, status, image, url: null, busy: false, key: null,
    controller: null, expiryTimer: null, timeoutTimer: null, authorization: token() };
  button.addEventListener("click", () => requestPhoto(view));
  updatePhotoAvailability();
}
function photoWait(signal) {
  return new Promise((resolve, reject) => {
    const aborted = () => { clearTimeout(timer); reject(new DOMException("aborted", "AbortError")); };
    const timer = setTimeout(() => { signal.removeEventListener("abort", aborted); resolve(); }, 1000);
    if (signal.aborted) aborted();
    else signal.addEventListener("abort", aborted, { once: true });
  });
}
async function requestPhoto(view) {
  if (photoView !== view || view.busy || view.button.disabled) return;
  view.busy = true; view.button.disabled = true;
  clearPhotoImage(view);
  view.status.textContent = "스마트폰에 새 현장 사진을 요청하고 있습니다…";
  const controller = view.controller = new AbortController();
  const current = () => photoView === view && token() === view.authorization && !controller.signal.aborted;
  view.timeoutTimer = setTimeout(() => controller.abort(), 65000);
  view.key ||= agentUUID();
  const read = async (path, options = {}) => {
    const response = await api(path, { ...options, headers: { ...authHeaders(), ...options.headers },
      signal: controller.signal, cache: "no-store", redirect: "error" });
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(error.message || toKo(error.error_code, "현장 사진 요청에 실패했습니다."));
    }
    return response;
  };
  try {
    let row = await (await read(`/api/v1/devices/${encodeURIComponent(view.device.device_id)}/photos`, {
      method: "POST", body: "{}", headers: { "Idempotency-Key": view.key },
    })).json();
    if (!current()) return;
    while (!TERMINAL.has(row.status)) {
      view.status.textContent = row.status === "accepted" ? "촬영한 사진을 전송하고 있습니다…" : "스마트폰의 응답을 기다리고 있습니다…";
      await photoWait(controller.signal);
      row = await (await read(`/api/v1/photos/${encodeURIComponent(row.request_id)}`)).json();
      if (!current()) return;
    }
    view.key = null;
    if (row.status !== "completed") throw new Error(row.message || toKo(row.error_code, "현장 사진을 가져오지 못했습니다."));
    if (row.availability !== "available") throw new Error("사진이 만료되었거나 삭제됐습니다. 새 사진을 요청하세요.");
    // Construct the authenticated content path locally, never follow an arbitrary server URL.
    const response = await read(`/api/v1/photos/${encodeURIComponent(row.request_id)}/content`);
    const blob = await response.blob();
    if (!current()) return;
    const remaining = Date.parse(row.content_expires_at) - Date.now();
    if (!(remaining > 0) || blob.type !== "image/jpeg") throw new Error("사진이 만료되었거나 올바르지 않습니다.");
    view.url = URL.createObjectURL(blob);
    view.image.src = view.url; view.image.hidden = false;
    $("photo-dialog").showModal();
    view.status.textContent = `촬영 ${fmtDT(row.capture_timestamp)} · ${fmtDT(row.content_expires_at)}까지 임시 보존`;
    view.expiryTimer = setTimeout(() => {
      if (photoView !== view) return;
      clearPhotoImage(view); view.status.textContent = "사진이 만료됐습니다. 새 사진을 요청하세요.";
    }, remaining);
  } catch (error) {
    if (photoView === view && token() === view.authorization) {
      clearPhotoImage(view);
      view.status.textContent = controller.signal.aborted ? "사진 요청 대기가 중지됐습니다. 다시 시도하세요." : error.message;
    }
  } finally {
    clearTimeout(view.timeoutTimer);
    if (photoView === view) { view.busy = false; updatePhotoAvailability(); }
  }
}

/* query flow (unchanged contract; markdown answer) */
function stopPolling() { clearInterval(pollTimer); pollTimer = null; activeRequest = null; $("ask-btn").disabled = false; }

async function pollQuery(rid) {
  stopPolling();
  activeRequest = rid;
  sessionStorage.setItem("edge_active_query", rid);
  $("ask-btn").disabled = true;
  $("query-answer").innerHTML = "";
  const step = async () => {
    try {
      const r = await api(`/api/v1/queries/${encodeURIComponent(rid)}`, { headers: authHeaders() });
      const q = await r.json();
      if (TERMINAL.has(q.status)) {
        stopPolling();
        sessionStorage.removeItem("edge_active_query");
        if (q.status === "completed") {
          $("query-status").textContent = ""; // success shows in the answer box; no extra text
          renderMD("query-answer", q.answer || "");
          $("query-answer").scrollTop = 0; // read from the top; long answers scroll inside
        } else {
          $("query-status").textContent = "실패";
          fail(toKo(q.error_code, `질의 실패 (${q.status})`));
        }
        pollTimeline(); loadDevices(true);
      } else {
        $("query-status").textContent = `분석 중 (${q.status})…`;
      }
    } catch (e) { if (e.message !== "auth") { stopPolling(); fail("결과 조회에 실패했습니다."); } }
  };
  $("query-status").textContent = "분석 중…";
  pollTimer = setInterval(step, 1000);
  await step();
}

/* local LLM history analysis: separate from live device queries */
async function readAnalysisStream(response, onEvent, { handleErrors = false } = {}) {
  if (!response.body) throw new Error("분석 응답 스트림을 읽을 수 없습니다.");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "", finished = false;
  try {
    while (true) {
      const { value, done } = await reader.read();
      buffer += done ? decoder.decode() : decoder.decode(value, { stream: true });
      let boundary;
      while ((boundary = buffer.indexOf("\n\n")) !== -1) {
        const frame = buffer.slice(0, boundary);
        buffer = buffer.slice(boundary + 2);
        const data = frame.split("\n").filter(line => line.startsWith("data: "))
          .map(line => line.slice(6)).join("\n");
        if (!data) continue;
        const event = JSON.parse(data);
        if (event.type === "error" && !handleErrors) throw new Error(event.message || "분석에 실패했습니다.");
        onEvent(event);
        if (event.type === "done" || event.type === "error") { finished = true; return; }
      }
      if (done) break;
    }
    throw new Error("분석 연결이 종료되었습니다. 답변이 일부만 표시되었을 수 있습니다.");
  } finally {
    if (!finished) await reader.cancel().catch(() => {});
    reader.releaseLock();
  }
}

$("analysis-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (analysisController) return;
  const prompt = $("analysis-prompt").value.trim();
  if (!prompt) { $("analysis-status").textContent = "기간을 포함한 질문을 입력하세요."; return; }
  const controller = new AbortController();
  analysisController = controller;
  $("analysis-btn").disabled = true;
  $("analysis-cancel").hidden = false;
  $("analysis-status").classList.remove("error");
  $("analysis-status").textContent = "분석을 요청하고 있습니다…";
  $("analysis-range").textContent = "";
  $("analysis-answer").innerHTML = "";
  let answer = "";
  try {
    const timezone = localTimezone();
    const response = await api("/api/v1/analysis", {
      method: "POST", headers: authHeaders(), signal: controller.signal,
      body: JSON.stringify({ prompt, timezone }),
    });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new Error(body.message || "분석 요청에 실패했습니다. 입력 내용과 서버 설정을 확인하세요.");
    }
    await readAnalysisStream(response, event => {
      if (controller.signal.aborted || analysisController !== controller) return;
      if (event.type === "status") $("analysis-status").textContent = event.text;
      if (event.type === "meta") {
        const fmt = value => new Date(value).toLocaleString("ko-KR", { timeZone: event.timezone });
        $("analysis-range").textContent = `${fmt(event.start)} ~ ${fmt(event.end)} · 기록 ${event.count}건`;
      }
      if (event.type === "delta") { answer += event.text; renderMD("analysis-answer", answer); }
      if (event.type === "done") $("analysis-status").textContent = "분석 완료";
    });
  } catch (error) {
    if (analysisController === controller && !$("dash").hidden && error.message !== "auth") {
      $("analysis-status").classList.add("error");
      $("analysis-status").textContent = controller.signal.aborted ? "분석을 중지했습니다. 표시된 답변은 일부일 수 있습니다."
        : (error instanceof TypeError ? "서버 연결에 실패했습니다. 잠시 후 다시 요청하세요." : error.message);
    }
  } finally {
    if (analysisController === controller) {
      analysisController = null;
      $("analysis-btn").disabled = false;
      $("analysis-cancel").hidden = true;
    }
  }
});
$("analysis-cancel").addEventListener("click", () => analysisController?.abort());

function resetAnalysis(focusInput = false) {
  analysisController?.abort();
  analysisController = null;
  $("analysis-form").reset();
  $("analysis-answer").innerHTML = "";
  $("analysis-answer").scrollTop = 0;
  $("analysis-range").textContent = "";
  $("analysis-status").textContent = "";
  $("analysis-status").classList.remove("error");
  $("analysis-btn").disabled = false;
  $("analysis-cancel").hidden = true;
  if (focusInput) $("analysis-prompt").focus();
}
$("analysis-reset").addEventListener("click", () => resetAnalysis(true));

/* Only verified Job references share a conversation; evidence questions stay independent. */
function agentUUID() {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 15) | 64; bytes[8] = (bytes[8] & 63) | 128;
  const hex = [...bytes].map(value => value.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}
const AGENT_ERRORS = {
  AGENT_LIMIT: "실행 한도에 도달했습니다. 장치나 기간을 좁혀 다시 질문하세요.",
  AGENT_TIMEOUT: "분석 시간이 초과되었습니다. 장치나 기간을 좁혀 다시 질문하세요.",
  TOOL_TIMEOUT: "기록 조회 시간이 초과되었습니다. 다시 시도하세요.",
  DEVICE_NOT_FOUND: "등록된 장치를 찾을 수 없습니다. 장치 ID를 확인하세요.",
  INVALID_ARGUMENT: "장치 ID와 조회 기간을 확인하세요.",
  TOO_MUCH_DATA: "조회 자료가 많습니다. 기간이나 장치 수를 줄여 주세요.",
};
function agentError(code, message) { return AGENT_ERRORS[code] || toKo(code, message); }
function agentTime(value) {
  const date = displayDate(value);
  if (!date) return "시각 미확인";
  const parts = Object.fromEntries(new Intl.DateTimeFormat("en-CA", {
    timeZone: localTimezone(), year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23"
  }).formatToParts(date).map(part => [part.type, part.value]));
  return `${parts.year}-${parts.month}-${parts.day} ${parts.hour}:${parts.minute}:${parts.second}`;
}

function agentProgress(update = {}) {
  const text = typeof update.text === "string" && update.text.trim() ? localTimeText(update.text) : "질의 처리 중…";
  const numbered = Number.isInteger(update.step) && Number.isInteger(update.total) && update.step >= 1 && update.step <= update.total && update.total <= 20;
  const iteration = Number.isInteger(update.iteration) && Number.isInteger(update.max_iterations)
    ? ` · LLM 검토 ${update.iteration}/${update.max_iterations}회` : "";
  return `${numbered ? `(${update.step}/${update.total}) ` : ""}${text}${iteration}`;
}
function showAgentProgress(run, update) {
  if (agentRun !== run || run.controller.signal.aborted || run.terminal) return;
  const phase = update.step ?? update.text;
  const phaseNames = {1: "요청 준비", 2: "질의·대상 확인", 3: "자료 조회", 4: "관찰 결과 해석", 5: "답변 정리", 6: "답변 표시"};
  if (phaseNames[update.step] && !run.visitedSteps.includes(update.step)) {
    run.visitedSteps.push(update.step);
    run.progressHistory.textContent = "진행 기록: " + run.visitedSteps.map(step => `${step}. ${phaseNames[step]}`).join(" → ");
  }
  if (run.progressPhase !== phase) { run.progressPhase = phase; run.phaseStartedAt = performance.now(); }
  run.elapsedNodes = [];
  for (const status of [run.status, $("agent-status")]) {
    const label = document.createElement("span"); label.textContent = agentProgress(update);
    const elapsed = document.createElement("span"); elapsed.className = "muted agent-elapsed";
    elapsed.setAttribute("aria-hidden", "true");
    status.replaceChildren(label, elapsed); run.elapsedNodes.push(elapsed);
  }
  tickAgentProgress(run);
}
function tickAgentProgress(run) {
  if (agentRun !== run || run.controller.signal.aborted || run.terminal) return;
  const now = performance.now();
  const total = Math.floor((now - run.startedAt) / 1000);
  const phase = Math.floor((now - run.phaseStartedAt) / 1000);
  for (const node of run.elapsedNodes || []) node.textContent = ` · 전체 ${total}초 · 현재 단계 ${phase}초 경과`;
}
function stopAgentProgress(run) {
  clearInterval(run.progressTimer); run.progressTimer = null; run.terminal = true;
}

function renderAgentAnswer(container, text) {
  const marker = "\n\n조회 출처:\n";
  const disclaimer = "\n불확실성: 관찰 공백이 있을 수 있습니다. 보이지 않음은 존재하지 않음을 뜻하지 않습니다. 프레임의 독립성과 모델 확신의 확률은 검증되지 않았으며 현장 안전을 보장하지 않습니다.";
  const boundary = text.lastIndexOf(marker);
  if (boundary < 0 || !text.endsWith(disclaimer)) {
    container.innerHTML = mdLite(text);
    return;
  }
  const lines = text.slice(boundary + marker.length, -disclaimer.length).split("\n");
  container.innerHTML = mdLite(text.slice(0, boundary));
  const notes = document.createElement("aside"); notes.className = "agent-answer-notes";
  const latest = lines.find(line => line.startsWith("최신 관찰 시각:"));
  const warnings = lines.filter(line => line.startsWith("일부 실시간 확인이 실패") || line.startsWith("같은 촬영 시각의 반복 결과"));
  notes.innerHTML = mdLite([
    latest?.replace("최신 관찰 시각:", "관찰 시각:"), ...new Set(warnings),
    "관찰에는 공백·오인이 있을 수 있으며, 현장 안전을 보장하지 않습니다."
  ].filter(Boolean).join("\n"));
  container.appendChild(notes);
}

function renderAgentSources(container, sources) {
  container.replaceChildren();
  if (!sources.length) return;
  const details = document.createElement("details");
  const summary = document.createElement("summary");
  const title = document.createElement("strong"); title.textContent = "조회 근거";
  summary.appendChild(title);
  details.appendChild(summary);
  const list = document.createElement("ul");
  for (const source of sources) {
    const item = document.createElement("li");
    if (source.tool === "get_devices") {
      item.textContent = "장치 목록: " + (source.devices.map(d => `${d.device_id} (${d.connection_state === "online" ? "온라인" : "오프라인"})`).join(", ") || "등록 장치 없음");
    } else if (source.tool === "request_visual_analysis") {
      item.textContent = `${source.device_id} · 실시간 관찰 · 촬영 ${agentTime(source.capture_timestamp)} · 수신 ${agentTime(source.received_at)}`;
      if (source.error_code) item.textContent += " · " + agentError(source.error_code);
      if (source.same_capture_as) item.textContent += " · 같은 촬영 시각의 반복 결과로, 독립적인 확인 증거가 아닙니다.";
    } else if (source.tool === "get_observation_history" || source.tool === "get_event_history") {
      const label = source.tool === "get_event_history" ? "이벤트" : "관찰 기록";
      item.textContent = `${source.device_id} · ${label} · ${agentTime(source.start_at)} ~ ${agentTime(source.end_at)} (종료 미포함) · ${source.count}건 · 서버 수신 시각 기준`;
      if (source.truncated) item.textContent += " · 기간 앞부분만 조회됨, 후반 미확인";
      if (source.observations?.length) {
        const records = document.createElement("ul");
        for (const record of source.observations) {
          const row = document.createElement("li"); row.className = "agent-source-record";
          row.textContent = `기록 #${record.id} · 수신 ${agentTime(record.received_at)} · 촬영 ${agentTime(record.capture_timestamp)}`;
          records.appendChild(row);
        }
        item.appendChild(records);
      }
    } else if (source.tool === "send_sms" || source.tool === "get_sms_status") {
      const status = { pending: "요청 전송 · 발송 결과 대기", accepted: "장치 수락 · 발송 결과 대기", sent: "단말 발송 성공 · 수신자 도착/열람 미확인", failed: "발송 실패", expired: "기한 만료 · 미발송", unknown: "발송 결과 미확인 · 자동 재발송 없음" };
      item.textContent = `${source.device_id} · SMS ${status[source.status] || "상태 미확인"} · 요청 ${source.request_id}`;
      if (source.error_code) item.textContent += " · " + source.error_code;
    } else if (source.tool === "delete_monitor_alerts") {
      const label = source.operation === "deleted" ? "감시 알림 내역 삭제" : source.operation === "preview" ? "감시 알림 삭제 확인 대기" : "감시 알림 삭제 안내";
      item.textContent = `${label} · ${source.count}건`;
    } else if (source.tool === "delete_monitor_jobs") {
      const label = source.operation === "deleted" ? "감시 목록 삭제" : source.operation === "empty" ? "삭제 대상 없음" : "감시 목록 삭제 확인 대기";
      item.textContent = `${label} · ${source.count}건`;
    } else if (source.tool.endsWith("monitor_job") || source.tool === "list_monitor_jobs" || source.tool === "list_monitor_alerts") {
      item.textContent = source.job_id ? `감시 Job ${source.job_id} · ${source.device_id} · ${source.status} · 만료 ${agentTime(source.expires_at)}` : `감시 조회 ${source.count}건${source.unread_count != null ? ` · 미확인 ${source.unread_count}건` : ""}${source.truncated ? " · 추가 페이지 있음" : ""}`;
    } else { continue; }
    list.appendChild(item);
  }
  details.appendChild(list);
  if (sources.some(source => ["request_visual_analysis", "get_observation_history", "get_event_history"].includes(source.tool))) {
    const limits = document.createElement("p");
    limits.textContent = "관찰 공백이 있을 수 있으며, 보이지 않음은 존재하지 않음을 뜻하지 않습니다. 프레임의 독립성과 모델 확신의 확률은 검증되지 않았으며 현장 안전을 보장하지 않습니다.";
    details.appendChild(limits);
  }
  container.appendChild(details);
}
function finishAgentRun(run) {
  stopAgentProgress(run);
  if (agentRun !== run) return;
  agentRun = null;
  $("agent-send").disabled = false;
  $("agent-cancel").hidden = true;
  $("agent-messages").setAttribute("aria-busy", "false");
}
function stopAgent() {
  const run = agentRun;
  if (!run) return;
  run.controller.abort();
  run.status.textContent = "분석을 중지했습니다. 표시된 답변은 일부일 수 있으며, 이미 시작된 장치 분석은 계속될 수 있습니다.";
  $("agent-status").textContent = "분석을 중지했습니다.";
  finishAgentRun(run);
}
function resetAgent(focusInput = false) {
  stopAgent();
  agentConversationId = agentUUID();
  $("agent-messages").querySelectorAll(".agent-exchange").forEach(node => node.remove());
  $("agent-empty").hidden = false;
  $("agent-form").reset();
  $("agent-status").textContent = "";
  $("agent-status").classList.remove("error");
  if (focusInput) $("agent-prompt").focus();
}
$("agent-cancel").addEventListener("click", stopAgent);
$("agent-clear").addEventListener("click", () => resetAgent(true));
document.querySelectorAll("[data-agent-question]").forEach(button => button.addEventListener("click", () => {
  $("agent-prompt").value = button.dataset.agentQuestion;
  $("agent-prompt").focus();
}));
$("agent-prompt").addEventListener("keydown", event => {
  // 한글 조합 확정 Enter는 전송으로 처리하지 않는다.
  if (event.key !== "Enter" || event.shiftKey || event.isComposing || event.keyCode === 229) return;
  event.preventDefault();
  if (!event.repeat && !agentRun) $("agent-form").requestSubmit($("agent-send"));
});
$("agent-form").addEventListener("submit", async event => {
  event.preventDefault();
  if (agentRun) return;
  const prompt = $("agent-prompt").value.trim();
  if (!prompt) { $("agent-status").textContent = "감시 조건이나 질문을 입력해 주세요."; return; }
  const exchange = document.createElement("article"); exchange.className = "agent-exchange";
  const userLabel = document.createElement("h3"); userLabel.textContent = "질문";
  const question = document.createElement("p"); question.className = "agent-question"; question.textContent = prompt;
  const assistantLabel = document.createElement("h3"); assistantLabel.textContent = "현장눈";
  const body = document.createElement("div"); body.className = "agent-answer md-body";
  const status = document.createElement("p"); status.className = "agent-turn-status"; status.textContent = "분석 요청 처리 중…";
  const sourceBox = document.createElement("div"); sourceBox.className = "agent-sources";
  const progressHistory = document.createElement("p"); progressHistory.className = "muted agent-progress-history";
  exchange.append(userLabel, question, assistantLabel, status, progressHistory, body, sourceBox);
  const messages = $("agent-messages"); messages.appendChild(exchange);
  const turns = messages.querySelectorAll(".agent-exchange");
  if (turns.length > 10) turns[0].remove();
  $("agent-empty").hidden = true;
  $("agent-prompt").value = "";
  const run = { controller: new AbortController(), status, progressHistory, visitedSteps: [], answer: "", sources: [], startedAt: performance.now(), phaseStartedAt: performance.now() };
  agentRun = run;
  showAgentProgress(run, { step: 1, total: 6, text: "질의를 전송하고 응답을 기다리고 있습니다…" });
  run.progressTimer = setInterval(() => tickAgentProgress(run), 1000);
  $("agent-send").disabled = true; $("agent-cancel").hidden = false;
  messages.setAttribute("aria-busy", "true");
  $("agent-status").classList.remove("error");
  messages.scrollTop = messages.scrollHeight;
  try {
    const response = await fetch("/api/v1/agent", { method: "POST", headers: authHeaders(),
      signal: run.controller.signal, body: JSON.stringify({ prompt, timezone: localTimezone(), conversation_id: agentConversationId, turn_id: agentUUID() }) });
    if (agentRun !== run) return;
    if (response.status === 401 || response.status === 403) { showLogin(); return; }
    if (!response.ok) {
      const error = await response.json().catch(() => ({}));
      throw new Error(agentError(error.error_code, error.message || "분석 요청을 처리하지 못했습니다."));
    }
    await readAnalysisStream(response, update => {
      if (agentRun !== run || run.controller.signal.aborted || run.terminal) return;
      if (Array.isArray(update.sources)) {
        run.sources = update.sources; renderAgentSources(sourceBox, run.sources);
        if (monitorSession && run.sources.some(source => source.tool === "delete_monitor_alerts" && source.operation === "deleted")) {
          monitorSession.alertCursor = null; monitorSession.alertHistory = []; monitorSession.nextAlert = null;
          monitorSession.version++;
        }
        if (run.sources.some(source => source.tool.includes("monitor_"))) refreshMonitor();
      }
      if (update.type === "status") showAgentProgress(run, update);
      if (update.type === "delta") { run.answer += update.text || ""; renderAgentAnswer(body, run.answer); }
      if (update.type === "done") {
        stopAgentProgress(run);
        const histories = run.sources.filter(s => s.tool === "get_observation_history" || s.tool === "get_event_history");
        const empty = histories.length && histories.every(s => s.count === 0) && !run.sources.some(s => s.tool === "request_visual_analysis" && s.status === "completed");
        status.textContent = update.clarification_required ? "추가 정보 필요" : update.partial ? "일부 결과입니다. 확인하지 못한 범위와 불확실성을 확인하세요." : (empty ? "분석 완료 · 조회된 기록이 없습니다." : "분석 완료");
      }
      if (update.type === "error") {
        stopAgentProgress(run);
        status.classList.add("error");
        status.textContent = (update.partial === true ? "부분 답변 · " : "분석 실패 · ") + agentError(update.code, update.message);
      }
      if (update.type === "done" || update.type === "error") $("agent-status").textContent = status.textContent;
    }, { handleErrors: true });
  } catch (error) {
    if (agentRun !== run) return;
    status.classList.add("error");
    status.textContent = error instanceof TypeError ? "서버 연결에 실패했습니다. 다시 시도하세요." : error.message;
    $("agent-status").textContent = status.textContent;
  } finally { finishAgentRun(run); }
});

/* J5 persistent monitor history; all actions use the existing admin Bearer token. */
const MONITOR_STATUS = { active: "실행 중", paused: "일시정지", expired: "만료", cancelled: "취소" };
function monitorText(tag, text, className = "") {
  const element = document.createElement(tag);
  element.textContent = localTimeText(text); element.className = className;
  return element;
}
function monitorButton(text, action, id, session) {
  const button = monitorText("button", text);
  button.type = "button"; button.dataset.monitorAction = action; button.dataset.monitorId = id;
  button.disabled = session.busy.has(id);
  button.addEventListener("click", () => changeMonitor(session, id, action));
  return button;
}
function renderMonitorJobs(session) {
  if (monitorSession !== session) return;
  const list = $("monitor-job-list"); list.replaceChildren();
  for (const job of session.jobs) {
    const device = devicesCache.find(d => d.device_id === job.device_id);
    const ended = Date.parse(job.expires_at) <= Date.now();
    const status = ended && ["active", "paused"].includes(job.status) ? "expired" : job.status;
    const item = monitorText("article", "", "monitor-item monitor-job"); item.dataset.jobId = job.job_id;
    const head = monitorText("div", "", "monitor-job-head");
    const title = monitorText("strong", `${device?.name || job.device_id} · ${device?.connection_state === "online" ? "온라인" : "오프라인"}`);
    title.title = title.textContent;
    const actions = monitorText("div", "", "monitor-actions");
    if (status === "active") actions.appendChild(monitorButton("일시정지", "pause", job.job_id, session));
    if (status === "paused") actions.appendChild(monitorButton("재개", "resume", job.job_id, session));
    if (["active", "paused"].includes(status)) actions.appendChild(monitorButton("감시 취소", "cancel", job.job_id, session));
    head.append(title, actions); item.appendChild(head);
    item.appendChild(monitorText("p", job.condition_text));
    if (job.sms_action) item.appendChild(monitorText("p", `조건부 문자 · ${job.sms_action.device_id} → ${job.sms_action.recipient_masked} · 웹 감시 알림과 동시 요청`, "muted"));
    const state = status === "active" && Date.parse(job.starts_at) > Date.now() ? "시작 대기" : MONITOR_STATUS[status];
    item.appendChild(monitorText("p", `${state || status} · ${job.mode === "event_driven" ? "보고 기반" : `주기 재관찰 · ${job.interval_seconds}초`}`, "muted"));
    item.appendChild(monitorText("p", `시작 ${agentTime(job.starts_at)} · 만료 ${agentTime(job.expires_at)}`, "muted"));
    const next = status !== "active" ? "-" : job.mode === "event_driven" ? "새 보고 수신 시" : job.next_run_at ? agentTime(job.next_run_at) : "확인 중";
    if (status === "expired" || status === "cancelled") {
      item.appendChild(monitorText("p", status === "expired" ? "기간이 만료되어 실행이 종료됐습니다." : "취소되어 실행이 종료됐습니다.", "muted"));
    } else item.appendChild(monitorText("p", `다음 확인 ${next}`, "muted"));
    const identity = document.createElement("details"); identity.className = "monitor-job-identity";
    identity.append(monitorText("summary", "Job ID"), monitorText("code", job.job_id));
    item.appendChild(identity); list.appendChild(item);
  }
  $("monitor-job-empty").hidden = session.jobs.length > 0;
  $("monitor-job-page").textContent = session.jobs.length ? `${session.jobOffset + 1}~${session.jobOffset + session.jobs.length}` : "";
  $("monitor-jobs-prev").disabled = session.jobOffset === 0;
  $("monitor-jobs-next").disabled = !session.moreJobs;
}
function monitorSmsLabel(status) {
  return ({ queued: "발송 대기", dispatching: "요청 처리 중", pending: "요청 전송 · 결과 대기",
    accepted: "장치 수락 · 결과 대기", sent: "단말 발송 성공 · 수신자 도착/열람 미확인",
    failed: "발송 실패", expired: "발송 기한 만료", skipped: "미발송", unknown: "결과 미확인 · 자동 재발송 안 함" })[status] || "상태 확인 중";
}
function renderMonitorAlerts(session) {
  if (monitorSession !== session) return;
  const list = $("monitor-alert-list"); list.replaceChildren();
  for (const alert of session.alerts) {
    const item = monitorText("article", "", `monitor-item monitor-alert${alert.read_at ? "" : " unread"}`);
    item.dataset.alertId = alert.alert_id;
    item.appendChild(monitorText("strong", `${alert.device_name || alert.device_id} · ${alert.read_at ? "읽음" : "미확인"}`));
    item.appendChild(monitorText("p", alert.condition_text));
    item.appendChild(monitorText("p", `관찰 ${agentTime(alert.observed_at)} · Job ${alert.job_id}`, "muted"));
    item.appendChild(monitorText("p", `근거: ${alert.evidence || "-"}`));
    item.appendChild(monitorText("p", alert.reason || "", "muted"));
    if (alert.sms_status) {
      item.appendChild(monitorText("p", `문자: ${monitorSmsLabel(alert.sms_status)}${alert.sms_error_code ? ` · ${alert.sms_error_code}` : ""}`, "muted"));
      if (alert.sms_request_id) item.appendChild(monitorText("p", `문자 요청 ${alert.sms_request_id}`, "muted"));
    }
    if (!alert.read_at) item.appendChild(monitorButton("읽음 처리", "read", alert.alert_id, session));
    list.appendChild(item);
  }
  $("monitor-unread").textContent = String(session.unreadCount);
  $("monitor-alert-empty").hidden = session.alerts.length > 0;
  $("monitor-alerts-prev").disabled = session.alertHistory.length === 0;
  $("monitor-alerts-next").disabled = !session.nextAlert;
}
async function monitorFetch(session, path, options = {}) {
  const response = await fetch(path, { cache: "no-store", ...options, headers: { "Content-Type": "application/json", "Authorization": session.authorization, ...options.headers }, signal: session.controller.signal });
  if (monitorSession !== session) throw new DOMException("Stale monitor request", "AbortError");
  if (response.status === 401 || response.status === 403) { showLogin(); throw new DOMException("Authentication ended", "AbortError"); }
  if (!response.ok) throw new Error(`감시 요청에 실패했습니다 (${response.status}). 새로고침 후 상태를 확인하세요.`);
  return response;
}
async function refreshMonitor(session = monitorSession) {
  if (!session || monitorSession !== session) return;
  if (session.refreshing) { session.again = true; return; }
  session.refreshing = true;
  const version = session.version;
  try {
    const jobs = new URLSearchParams({ limit: "51", offset: String(session.jobOffset) });
    if (session.jobFilter) jobs.set("status", session.jobFilter);
    const alerts = new URLSearchParams({ limit: "50", unread_only: String(session.unreadOnly) });
    if (session.alertCursor) alerts.set("before_id", session.alertCursor);
    const responses = await Promise.all([monitorFetch(session, `/api/v1/monitor-jobs?${jobs}`), monitorFetch(session, `/api/v1/monitor-alerts?${alerts}`)]);
    const [jobData, alertData] = await Promise.all(responses.map(response => response.json()));
    if (monitorSession !== session) return;
    if (version !== session.version) { session.again = true; return; }
    session.jobs = jobData.jobs.slice(0, 50); session.moreJobs = jobData.jobs.length > 50;
    session.alerts = [...new Map(alertData.alerts.map(alert => [alert.alert_id, alert])).values()];
    session.unreadCount = alertData.unread_count; session.nextAlert = alertData.next_before_id;
    if (session.errorSource === "refresh") { $("monitor-error").textContent = ""; session.errorSource = null; }
    renderMonitorJobs(session); renderMonitorAlerts(session);
  } catch (error) {
    if (monitorSession === session && error.name !== "AbortError") { session.errorSource = "refresh"; $("monitor-error").textContent = error.message; }
  } finally {
    if (monitorSession === session) {
      session.refreshing = false;
      if (session.again) { session.again = false; refreshMonitor(session); }
    }
  }
}
async function changeMonitor(session, id, action) {
  if (monitorSession !== session || session.busy.has(id)) return;
  if (action === "cancel" && !window.confirm("이 감시를 취소할까요? 취소한 감시는 재개할 수 없습니다.")) return;
  session.busy.add(id); renderMonitorJobs(session); renderMonitorAlerts(session);
  $("monitor-error").textContent = ""; session.errorSource = null;
  try {
    const path = action === "read" ? `/api/v1/monitor-alerts/${encodeURIComponent(id)}/read` : `/api/v1/monitor-jobs/${encodeURIComponent(id)}/${action}`;
    await monitorFetch(session, path, { method: "POST" });
  } catch (error) {
    if (monitorSession === session && error.name !== "AbortError") { session.errorSource = "action"; $("monitor-error").textContent = error.message; }
  } finally {
    if (monitorSession === session) {
      session.busy.delete(id); session.version++;
      renderMonitorJobs(session); renderMonitorAlerts(session);
      refreshMonitor(session);
    }
  }
}
async function connectMonitor(session) {
  if (monitorSession !== session) return;
  try {
    const response = await monitorFetch(session, "/api/v1/monitor-alerts/stream", { headers: { Accept: "text/event-stream" } });
    $("monitor-connection").textContent = "실시간 알림 연결됨";
    await readAnalysisStream(response, event => {
      if (monitorSession !== session) return;
      if (event.type === "monitor_refresh") refreshMonitor(session);
      if (event.type === "error" && ["UNAUTHORIZED", "FORBIDDEN"].includes(event.code)) showLogin();
    }, { handleErrors: true });
  } catch (error) { /* DB history remains authoritative across reconnects. */ }
  if (monitorSession === session) {
    $("monitor-connection").textContent = "알림 연결 재시도 중 · 저장된 이력은 유지됩니다.";
    session.retry = setTimeout(() => connectMonitor(session), 2000);
  }
}
function stopMonitor() {
  const session = monitorSession; monitorSession = null;
  if (session) { clearTimeout(session.retry); session.controller.abort(); }
  $("monitor-job-list").replaceChildren(); $("monitor-alert-list").replaceChildren();
  $("monitor-unread").textContent = "0"; $("monitor-error").textContent = "";
  $("monitor-connection").textContent = "연결 대기";
}
function startMonitor() {
  stopMonitor();
  const session = { controller: new AbortController(), authorization: `Bearer ${token()}`, retry: null, jobs: [], alerts: [],
    busy: new Set(), refreshing: false, again: false, errorSource: null, version: 0, jobOffset: 0, jobFilter: "", moreJobs: false,
    unreadOnly: true, unreadCount: 0, alertCursor: null, alertHistory: [], nextAlert: null };
  monitorSession = session;
  $("monitor-job-filter").value = ""; $("monitor-unread-only").checked = true;
  renderMonitorJobs(session); renderMonitorAlerts(session);
  refreshMonitor(session); connectMonitor(session);
}
function monitorView(change) {
  if (!monitorSession) return;
  change(monitorSession); monitorSession.version++;
  $("monitor-error").textContent = ""; monitorSession.errorSource = null; refreshMonitor();
}
$("monitor-job-filter").addEventListener("change", event => monitorView(session => { session.jobFilter = event.target.value; session.jobOffset = 0; }));
$("monitor-jobs-prev").addEventListener("click", () => monitorView(session => { session.jobOffset = Math.max(0, session.jobOffset - 50); }));
$("monitor-jobs-next").addEventListener("click", () => monitorView(session => { session.jobOffset += 50; }));
$("monitor-unread-only").addEventListener("change", event => monitorView(session => { session.unreadOnly = event.target.checked; session.alertCursor = null; session.alertHistory = []; }));
$("monitor-alerts-next").addEventListener("click", () => monitorView(session => { session.alertHistory.push(session.alertCursor); session.alertCursor = session.nextAlert; }));
$("monitor-alerts-prev").addEventListener("click", () => monitorView(session => { session.alertCursor = session.alertHistory.pop() || null; }));
$("monitor-alerts-latest").addEventListener("click", () => monitorView(session => { session.alertCursor = null; session.alertHistory = []; }));

/* auth + boot */
function showLogin() {
  stopEventAlarms();
  closeHistoryCleanup();
  $("history-cleanup-result").textContent = "";
  resetPhotoView();
  stopMonitor();
  resetAgent();
  resetAnalysis();
  latestByDev.clear(); devicesCache = [];
  $("device-grid").replaceChildren();
  if ($("detail-dialog").open) $("detail-dialog").close();
  $("detail-body").replaceChildren(); $("detail-meta").textContent = "";
  clearInterval(pollTimer); clearInterval(dashTimer);
  sessionStorage.removeItem("edge_admin_token");
  $("dash").hidden = true; $("login-section").hidden = false; $("logout-btn").hidden = true;
}
function showDash() {
  $("login-section").hidden = true; $("dash").hidden = false; $("logout-btn").hidden = false;
  paintSound();
  $("alarm-banner").hidden = true; currentAlarmKey = null;
  resetTimeline();
  latestByDev.clear();
  updateClock(); // topbar clock repaint on entry/restoration
  startEventAlarms(); // 확인 상태는 서버에서 복원한다.
  startMonitor();
  loadDevices(true).then(pollTimeline);
  clearInterval(dashTimer);
  dashTimer = setInterval(() => {
    if (document.hidden) return; // relief when tab in background
    updateClock();
    pollTimeline().then(loadDevices);
    refreshMonitor(); refreshEventAlarms();
    $("poll-info").textContent = `갱신 ${fmtDT(new Date().toISOString())}`;
  }, 5000);
  const rid = sessionStorage.getItem("edge_active_query");
  if (rid) pollQuery(rid);
}

$("login-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  $("login-error").textContent = "";
  const r = await fetch("/api/v1/auth/login", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ username: $("username").value, password: $("password").value }),
  });
  if (!r.ok) { $("login-error").textContent = "로그인에 실패했습니다."; return; }
  sessionStorage.setItem("edge_admin_token", (await r.json()).token);
  beep(); // user gesture: unlock WebAudio alarm sound
  showDash();
});
$("logout-btn").addEventListener("click", () => showLogin());
$("device-select").addEventListener("change", () => {
  sessionStorage.setItem("edge_device", $("device-select").value);
  loadDevices(true);
});
$("refresh-btn").addEventListener("click", () => { pollTimeline().then(loadDevices); refreshEventAlarms(); });
$("more-btn").addEventListener("click", () => loadOlder());
$("query-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  if (activeRequest) return; // duplicate guard
  const id = $("device-select").value;
  const prompt = $("prompt").value.trim();
  if (!id || !prompt) { fail("장치와 질문을 입력하세요."); return; }
  fail("");
  const r = await api(`/api/v1/devices/${encodeURIComponent(id)}/queries`, {
    method: "POST", headers: authHeaders(), body: JSON.stringify({ prompt, timeout_sec: 60 }),
  });
  if (r.status === 202) { pollQuery((await r.json()).request_id); return; }
  const body = await r.json().catch(() => ({}));
  fail(toKo(body.error_code, `질의 접수 실패 (${r.status})`));
});

/* E-32: 기간과 대상을 먼저 확인하고, 같은 로그인에서 확정한다. */
function closeHistoryCleanup() {
  const run = historyCleanupRun;
  historyCleanupRun = null;
  if (run) run.controller.abort();
  $("timeline-delete-btn").disabled = false;
  if ($("history-cleanup-dialog").open) $("history-cleanup-dialog").close();
}
$("history-keep-days").addEventListener("change", () => {
  $("history-custom-label").hidden = $("history-keep-days").value !== "custom";
  if (!$("history-custom-label").hidden) $("history-custom-days").focus();
});
$("history-cleanup-dialog").addEventListener("close", () => {
  if (!$("history-cleanup-dialog").open) closeHistoryCleanup();
});
$("history-cleanup-dialog").addEventListener("cancel", event => {
  if (historyCleanupRun?.committing) event.preventDefault();
});
$("history-cleanup-cancel").addEventListener("click", closeHistoryCleanup);
$("timeline-delete-btn").addEventListener("click", async () => {
  const raw = $("history-keep-days").value;
  const days = Number(raw === "custom" ? $("history-custom-days").value : raw);
  if (!Number.isInteger(days) || days < 1 || days > 3650) {
    $("history-cleanup-result").textContent = "보관 일수는 1~3650일의 정수로 입력하세요.";
    $("history-custom-days").focus();
    return;
  }
  const run = { controller: new AbortController(), plan: null, committing: false };
  historyCleanupRun = run;
  $("timeline-delete-btn").disabled = true;
  $("history-cleanup-confirm").disabled = true;
  $("history-cleanup-confirm").textContent = "삭제";
  $("history-cleanup-cancel").disabled = false;
  $("history-cleanup-error").textContent = "";
  $("history-cleanup-preview").textContent = "삭제 대상을 확인하고 있습니다…";
  $("history-cleanup-dialog").showModal();
  try {
    const response = await api(`/api/v1/messages/cleanup-preview?keep_days=${days}`, {
      headers: authHeaders(), signal: run.controller.signal });
    const plan = await response.json();
    if (historyCleanupRun !== run) return;
    if (!response.ok) throw new Error(plan.detail?.message || "삭제 대상을 확인하지 못했습니다. 창을 닫고 다시 시도하세요.");
    run.plan = plan;
    const cutoff = agentTime(plan.cutoff);
    $("history-cleanup-preview").textContent = `최근 ${plan.keep_days}일을 보관합니다.\n${cutoff} 이전의 보고 ${plan.delete_reports.toLocaleString()}건·이벤트 ${plan.delete_events.toLocaleString()}건을 삭제합니다.\n예상 잔여 기록: ${plan.remaining_messages.toLocaleString()}건`;
    if (!plan.delete_total) $("history-cleanup-preview").textContent += "\n삭제할 이전 기록이 없습니다.";
    $("history-cleanup-confirm").textContent = `${plan.delete_total.toLocaleString()}건 삭제`;
    $("history-cleanup-confirm").disabled = plan.delete_total === 0;
  } catch (error) {
    if (historyCleanupRun === run && error.name !== "AbortError") $("history-cleanup-error").textContent = error.message;
  }
});
$("history-cleanup-confirm").addEventListener("click", async () => {
  const run = historyCleanupRun;
  if (!run?.plan || run.committing || !run.plan.delete_total) return;
  run.committing = true;
  $("history-cleanup-confirm").disabled = true;
  $("history-cleanup-cancel").disabled = true;
  $("history-cleanup-error").textContent = "";
  try {
    const response = await api("/api/v1/messages/cleanup", { method: "POST", headers: authHeaders(),
      body: JSON.stringify({ preview_id: run.plan.preview_id }), signal: run.controller.signal });
    const result = await response.json();
    if (historyCleanupRun !== run) return;
    if (!response.ok) throw new Error(result.detail?.message || "삭제에 실패했습니다. 대상을 다시 확인하세요.");
    closeHistoryCleanup();
    $("history-cleanup-result").textContent = `보고 ${result.deleted_reports.toLocaleString()}건·이벤트 ${result.deleted_events.toLocaleString()}건 삭제 · 남은 기록 ${result.remaining_messages.toLocaleString()}건`;
    resetTimeline(); latestByDev.clear(); renderDevices(); invalidateEventAlarms();
    pollTimeline(); loadDevices(true);
  } catch (error) {
    if (historyCleanupRun !== run || error.name === "AbortError") return;
    $("history-cleanup-error").textContent = error.message;
    // 실패/기한 경과 후에는 새 미리보기로 대상을 다시 확인한다.
    run.plan = null;
    run.committing = false;
    $("history-cleanup-cancel").disabled = false;
  }
});

/* E-02 wipe: typed confirmation ('삭제'), then DELETE + counts feedback */
function openDeleteDialog() {
  $("delete-confirm-input").value = "";
  $("delete-confirm-btn").disabled = true;
  $("delete-dialog").showModal();
}
$("delete-btn").addEventListener("click", openDeleteDialog);
$("delete-confirm-input").addEventListener("input", (e) => {
  $("delete-confirm-btn").disabled = e.target.value !== "삭제";
});
$("delete-cancel-btn").addEventListener("click", () => $("delete-dialog").close());
$("delete-confirm-btn").addEventListener("click", async () => {
  try {
    const r = await fetch("/api/v1/messages", { method: "DELETE", headers: authHeaders() });
    if (r.status === 401 || r.status === 403) { showLogin(); return; }
    if (!r.ok) { $("delete-dialog").close(); fail(toKo("INTERNAL_ERROR", "삭제에 실패했습니다.")); return; }
    const n = await r.json();
    $("delete-dialog").close();
    resetTimeline(); invalidateEventAlarms();
    pollTimeline();
    latestByDev.clear();
    loadDevices(true);
    $("report-empty").textContent =
      `${n.deleted_messages}건 보고/이벤트와 ${n.deleted_queries}건 질의 이력이 삭제되었습니다.`;
    $("report-empty").hidden = false;
    fail("");
  } catch (e) {
    $("delete-dialog").close();
    fail("삭제에 실패했습니다.");
  }
});
document.addEventListener("visibilitychange", () => {
  if (!document.hidden && token() && !$("dash").hidden) { updateClock(); pollTimeline(); loadDevices(true); refreshMonitor(); refreshEventAlarms(); }
});

if (token()) showDash();
