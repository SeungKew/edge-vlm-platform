/* M2 admin UI: login -> devices -> reports -> query POST 202 -> 1s GET poll. */
"use strict";
const $ = (id) => document.getElementById(id);
const TERMINAL = new Set(["completed", "failed", "timed_out"]);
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
let pollTimer = null, refreshTimer = null, activeRequest = null;

const token = () => sessionStorage.getItem("edge_admin_token");
function authHeaders() {
  return { "Content-Type": "application/json", "Authorization": `Bearer ${token()}` };
}
function fail(msg) { $("global-error").textContent = msg; }
function toKo(code, fallback) { return ERR_KO[code] || fallback || "요청에 실패했습니다."; }

async function api(path, opts = {}) {
  const r = await fetch(path, opts);
  if (r.status === 401 || r.status === 403) { showLogin(); throw new Error("auth"); }
  return r;
}

function showLogin() {
  stopPolling(); clearInterval(refreshTimer);
  sessionStorage.removeItem("edge_admin_token");
  $("dash").hidden = true; $("login-section").hidden = false; $("logout-btn").hidden = true;
}
function showDash() {
  $("login-section").hidden = true; $("dash").hidden = false; $("logout-btn").hidden = false;
  loadDevices();
  clearInterval(refreshTimer);
  refreshTimer = setInterval(() => { loadDevices(true); }, 5000);
  // reload-after-navigation: resume polling a pending query (WEB-003)
  const rid = sessionStorage.getItem("edge_active_query");
  if (rid) pollQuery(rid);
}

async function loadDevices(quiet = false) {
  try {
    const r = await api("/api/v1/devices", { headers: authHeaders() });
    const { devices } = await r.json();
    const sel = $("device-select");
    const prev = sessionStorage.getItem("edge_device") || sel.value;
    sel.innerHTML = "";
    for (const d of devices) {
      const o = document.createElement("option");
      o.value = d.device_id;
      o.textContent = `${d.device_id} (${d.connection_state})`;
      sel.appendChild(o);
    }
    if (devices.some((d) => d.device_id === prev)) sel.value = prev;
    if (sel.value) { sessionStorage.setItem("edge_device", sel.value); renderDevice(devices); loadReports(); }
    else $("device-status").textContent = "등록된 장치가 없습니다.";
    fail("");
  } catch (e) { if (e.message !== "auth" && !quiet) fail("장치 목록을 불러오지 못했습니다."); }
}

function renderDevice(devices) {
  const d = devices.find((x) => x.device_id === $("device-select").value);
  if (!d) return;
  const on = d.connection_state === "online";
  $("device-status").innerHTML = "";
  const dot = document.createElement("span");
  dot.className = on ? "online" : "offline";
  dot.textContent = on ? "● 온라인" : "○ 오프라인";
  $("device-status").append(dot, ` ${d.device_id} · 마지막 상태 ${d.last_seen_at || "-"} · 앱 ${d.app_version || "-"}`);
}

function reportText(r) {
  const p = r.payload || {};
  return p.text || p.answer || p.event_code || JSON.stringify(p);
}

async function loadReports() {
  const id = $("device-select").value;
  if (!id) return;
  try {
    const r = await api(`/api/v1/reports?device_id=${encodeURIComponent(id)}&limit=50`, { headers: authHeaders() });
    const { reports } = await r.json();
    const tb = $("report-rows");
    tb.innerHTML = "";
    for (const rep of reports) {
      const tr = document.createElement("tr");
      const tdt = document.createElement("td"); tdt.textContent = rep.received_at || rep.device_timestamp || "-";
      const tdk = document.createElement("td"); tdk.textContent = rep.type;
      const tdc = document.createElement("td"); tdc.textContent = reportText(rep);
      tr.append(tdt, tdk, tdc);
      tb.appendChild(tr);
    }
    $("report-empty").hidden = reports.length > 0;
    fail("");
  } catch (e) { if (e.message !== "auth") fail("이력을 불러오지 못했습니다."); }
}

function stopPolling() { clearInterval(pollTimer); pollTimer = null; activeRequest = null; $("ask-btn").disabled = false; }

async function pollQuery(rid) {
  stopPolling();
  activeRequest = rid;
  sessionStorage.setItem("edge_active_query", rid);
  $("ask-btn").disabled = true; // no duplicate submit (M2 gate)
  $("query-answer").textContent = "";
  const step = async () => {
    try {
      const r = await api(`/api/v1/queries/${encodeURIComponent(rid)}`, { headers: authHeaders() });
      const q = await r.json();
      if (TERMINAL.has(q.status)) {
        stopPolling();
        sessionStorage.removeItem("edge_active_query");
        if (q.status === "completed") {
          $("query-status").textContent = "완료";
          $("query-answer").textContent = q.answer || "";
        } else {
          $("query-status").textContent = "실패";
          fail(toKo(q.error_code, `질의 실패 (${q.status})`));
        }
        loadReports();
      } else {
        $("query-status").textContent = `분석 중 (${q.status})…`;
      }
    } catch (e) { if (e.message !== "auth") { stopPolling(); fail("결과 조회에 실패했습니다."); } }
  };
  $("query-status").textContent = "분석 중…";
  pollTimer = setInterval(step, 1000);
  await step();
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
  showDash();
});
$("logout-btn").addEventListener("click", () => showLogin());
$("device-select").addEventListener("change", () => {
  sessionStorage.setItem("edge_device", $("device-select").value);
  loadDevices(true);
});
$("refresh-btn").addEventListener("click", () => { loadDevices(true); });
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

if (token()) showDash();
