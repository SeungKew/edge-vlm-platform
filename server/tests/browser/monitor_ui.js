/* J5 browser behavior checks: synthetic DB/API/SSE, no operational server. */
const mockStorage = () => {
  const values = new Map();
  return { getItem: key => values.get(key) ?? null, setItem: (key, value) => values.set(key, String(value)),
    removeItem: key => values.delete(key), clear: () => values.clear(), key: i => [...values.keys()][i] ?? null,
    get length() { return values.size; } };
};
Object.defineProperty(window, "localStorage", { value: mockStorage() });
Object.defineProperty(window, "sessionStorage", { value: mockStorage() });
sessionStorage.setItem("edge_admin_token", "synthetic-admin"); localStorage.setItem("edge_sound", "off");
window.__uiError = "";
window.addEventListener("error", event => { window.__uiError = String(event.message); });
window.confirm = () => true;
const uuid = (n, prefix = "00000000") => `${prefix}-0000-4000-8000-${String(n).padStart(12, "0")}`;
const makeJob = (n, status = "active") => ({ job_id: uuid(n), device_id: n === 2 ? "phone002" : "phone001",
  condition_text: n === 1 ? '통로 <img src=x onerror=alert(1)> 장애' : `조건 ${n}`, mode: n === 2 ? "periodic_query" : "event_driven",
  interval_seconds: n === 2 ? 60 : null, status, starts_at: new Date(Date.now() - 3600000).toISOString(),
  expires_at: new Date(Date.now() + (status === "expired" ? -1000 : 7200000)).toISOString(),
  sms_action: n === 2 ? { device_id: "phone001", recipient_masked: "***0000" } : null,
  next_run_at: n === 2 ? new Date(Date.now() + 60000).toISOString() : null });
const makeAlert = n => ({ alert_id: uuid(n, "10000000"), job_id: uuid(1), device_id: "phone001", device_name: "1번 현장",
  condition_text: '통로 <img src=x onerror=alert(1)> 장애', evidence: '<script>window.bad=true<\/script> 상자 관찰',
  sms_status: n === 1 ? "queued" : null, sms_request_id: n === 1 ? uuid(9) : null,
  reason: "통로 장애 의심", observed_at: new Date().toISOString(), created_at: new Date(Date.now() + n * 1000).toISOString(), read_at: null });
window.__mock = { jobs: [makeJob(1), makeJob(2, "paused"), makeJob(3, "expired")], alerts: [makeAlert(1), makeAlert(2)],
  streams: [], calls: [], deny: false, failure: 0, deferAlerts: false, pending: null };
const jsonResponse = (value, status = 200) => new Response(JSON.stringify(value), { status, headers: { "Content-Type": "application/json" } });
// 서버 확인 원장은 브라우저 저장소와 분리된 합성 상태다.
function mockEventRecords() {
  return [...new Map([...(__mock.eventAlarms || []), ...(__mock.reports || [])]
    .filter(row => row.type === "event" && ["warning", "critical"].includes(row.payload?.severity))
    .map(row => [alarmKey(row), row])).values()];
}
function mockEventFeed() {
  const acknowledged = (__mock.eventAcknowledged ||= new Set());
  const records = mockEventRecords();
  __mock.eventLatest = Math.max(__mock.eventLatest || 0, ...records.map(row => row.id), 0);
  const pending = records.filter(row => !acknowledged.has(alarmKey(row))).sort((a, b) => b.id - a.id);
  return { alarms: pending.slice(0, 50), total: pending.length,
    critical: pending.find(row => row.payload.severity === "critical") || null, latest_id: __mock.eventLatest };
}
function mockAcknowledgeEvent(body) {
  const keys = body.all ? mockEventRecords().map(alarmKey) : body.events.map(alarmKey);
  const acknowledged = (__mock.eventAcknowledged ||= new Set());
  let count = 0;
  for (const key of keys) { if (!acknowledged.has(key)) count++; acknowledged.add(key); }
  return { ...mockEventFeed(), acknowledged_count: count };
}
window.fetch = async (raw, options = {}) => {
  const path = String(raw), url = new URL(path, "https://synthetic.test");
  __mock.calls.push({ path, options });
  if (path === "/api/v1/event-alarms") {
    const snapshot = mockEventFeed();
    if (__mock.eventAlarmDefer) return new Promise(resolve => { __mock.eventAlarmPending = { options, resolve: () => resolve(jsonResponse(snapshot)), rejectAuth: () => resolve(new Response("", {status:403})) }; });
    return jsonResponse(snapshot);
  }
  if (path === "/api/v1/event-alarms/acknowledge") {
    const body = JSON.parse(options.body);
    (__mock.eventAckCalls ||= []).push({body, options});
    if (__mock.eventAckFail) return new Response("{}", { status: 503 });
    if (__mock.eventAckDefer) return new Promise(resolve => { __mock.eventAckPending = {options, resolve: () => resolve(jsonResponse(mockAcknowledgeEvent(body))) }; });
    return jsonResponse(mockAcknowledgeEvent(body));
  }
  if (url.pathname === "/api/v1/devices") return jsonResponse({ devices: [
    { device_id: "phone001", name: "1번 현장", connection_state: "online", last_seen_at: new Date().toISOString(), status: null },
    { device_id: "phone002", name: "2번 현장", connection_state: "offline", status: null }] });
  if (path.startsWith("/api/v1/reports")) return jsonResponse({ reports: [] });
  if (path === "/api/v1/monitor-alerts/stream") {
    const state = { options, controller: null };
    const stream = new ReadableStream({ start(controller) {
      state.controller = controller;
      options.signal.addEventListener("abort", () => { try { controller.error(new DOMException("aborted", "AbortError")); } catch (_) {} }, { once: true });
      controller.enqueue(new TextEncoder().encode('data: {"type":"monitor_refresh"}\n\n'));
    } });
    __mock.streams.push(state);
    return new Response(stream, { headers: { "Content-Type": "text/event-stream" } });
  }
  if (options.method === "POST" && path.startsWith("/api/v1/monitor-")) {
    if (__mock.deny) return jsonResponse({}, 403);
    if (__mock.failure) { const code = __mock.failure; __mock.failure = 0; return jsonResponse({}, code); }
    if (path.endsWith("/read")) {
      const item = __mock.alerts.find(a => path.includes(a.alert_id)); item.read_at ||= new Date().toISOString();
      return jsonResponse(item);
    }
    const item = __mock.jobs.find(j => path.includes(j.job_id));
    item.status = { pause: "paused", resume: "active", cancel: "cancelled" }[path.split("/").at(-1)];
    return jsonResponse(item);
  }
  if (url.pathname === "/api/v1/monitor-jobs") {
    const status = url.searchParams.get("status");
    const values = __mock.jobs.filter(j => !status || j.status === status);
    const offset = Number(url.searchParams.get("offset") || 0), limit = Number(url.searchParams.get("limit") || 50);
    return jsonResponse({ jobs: values.slice(offset, offset + limit) });
  }
  if (url.pathname === "/api/v1/monitor-alerts") {
    if (__mock.failList) return jsonResponse({}, 500);
    if (__mock.deferAlerts) { __mock.deferAlerts = false; return new Promise(resolve => { __mock.pending = resolve; }); }
    const unread = url.searchParams.get("unread_only") === "true", before = url.searchParams.get("before_id");
    let values = [...__mock.alerts].sort((a, b) => b.created_at.localeCompare(a.created_at) || b.alert_id.localeCompare(a.alert_id));
    if (before) values = values.slice(values.findIndex(a => a.alert_id === before) + 1);
    if (unread) values = values.filter(a => !a.read_at);
    const limit = Number(url.searchParams.get("limit") || 50), page = values.slice(0, limit);
    return jsonResponse({ alerts: page, unread_count: __mock.alerts.filter(a => !a.read_at).length,
      has_more: values.length > limit, next_before_id: values.length > limit ? page.at(-1).alert_id : null });
  }
  if (path === "/api/v1/agent") return new Response('data: {"type":"delta","text":"기존 Agent 답변"}\n\ndata: {"type":"done","sources":[]}\n\n', { headers: { "Content-Type": "text/event-stream" } });
  if (path === "/api/v1/analysis") return new Response('data: {"type":"delta","text":"기존 기간 분석"}\n\ndata: {"type":"done"}\n\n', { headers: { "Content-Type": "text/event-stream" } });
  if (path.includes("/devices/") && path.endsWith("/queries")) return jsonResponse({ request_id: "synthetic-query" }, 202);
  if (path.includes("/queries/")) return jsonResponse({ status: "completed", answer: "기존 직접 질의" });
  throw new Error("Unexpected synthetic route: " + path);
};
// BROWSER_CHECKS
(async () => {
  const passes = [], failures = [];
  const check = (name, value) => (value ? passes : failures).push(name);
  const wait = async predicate => {
    for (let n = 0; n < 500; n++) { if (predicate()) return; await new Promise(resolve => setTimeout(resolve, 10)); }
    throw new Error("condition timed out");
  };
  const pause = () => new Promise(resolve => setTimeout(resolve, 50));
  const emit = () => {
    const bytes = new TextEncoder().encode('data: {"type":"monitor_refresh"}\n\n');
    const controller = __mock.streams.at(-1).controller;
    for (let n = 0; n < bytes.length; n++) controller.enqueue(bytes.slice(n, n + 1));
  };
  const action = (id, name) => document.querySelector(`[data-monitor-id="${id}"][data-monitor-action="${name}"]`);
  const jobItem = n => document.querySelector(`[data-job-id="${uuid(n)}"]`);
  try {
    await wait(() => document.querySelectorAll(".monitor-job").length === 3 && document.querySelectorAll(".monitor-alert").length === 2);
    check("감시 UI는 Agent 아래", $("monitor-panel").getBoundingClientRect().top > $("agent-card").getBoundingClientRect().top);
    check("초기 미확인 이력 복원", $("monitor-unread").textContent === "2" && $("monitor-unread-only").checked);
    check("장치명과 오프라인 표시", jobItem(2).textContent.includes("2번 현장") && jobItem(2).textContent.includes("오프라인"));
    check("시작 만료 다음 시각 표시", jobItem(2).textContent.includes("시작") && jobItem(2).textContent.includes("만료") && jobItem(2).textContent.includes("다음 확인"));
    check("만료 Job 변경 불가", jobItem(3).textContent.includes("만료") && !jobItem(3).querySelector("button"));
    const visibleAction = (id, name) => {
      const button = action(id, name), box = button.getBoundingClientRect(), list = $("monitor-job-list").getBoundingClientRect();
      return box.top >= list.top && box.bottom <= list.bottom && box.left >= list.left && box.right <= list.right;
    };
    check("첫 감시 취소 버튼을 내부 스크롤 없이 찾음", visibleAction(uuid(1), "cancel"));
    check("긴 ID를 펼치지 않고 감시 관리", !!jobItem(1).querySelector("details") && !jobItem(1).querySelector("details").open);
    check("조건 및 근거 HTML 실행 차단", !$("monitor-panel").querySelector("img,script") && $("monitor-alert-list").textContent.includes("<script>"));
    check("알림 관찰 시각과 Job 표시", $("monitor-alert-list").textContent.includes("관찰") && $("monitor-alert-list").textContent.includes(uuid(1)));
    check("조건부 문자 설정은 마스킹 번호와 고정 장치 표시", jobItem(2).textContent.includes("***0000") && jobItem(2).textContent.includes("조건부 문자"));
    check("문자 대기는 발송 성공으로 표시하지 않음", $("monitor-alert-list").textContent.includes("발송 대기") && !$("monitor-alert-list").textContent.includes("단말 발송 성공"));
    __mock.alerts[0].sms_status = "unknown"; emit();
    await wait(() => $("monitor-alert-list").textContent.includes("결과 미확인"));
    check("SSE 변경으로 문자 미확인 상태 갱신", $("monitor-alert-list").textContent.includes("자동 재발송 안 함"));
    __mock.alerts[0].sms_status = "sent"; emit();
    await wait(() => $("monitor-alert-list").textContent.includes("단말 발송 성공"));
    check("늦은 실제 결과로 문자 성공 상태 갱신", $("monitor-alert-list").textContent.includes("수신자 도착/열람 미확인"));
    check("문자 요청 ID로 상태 대조", $("monitor-alert-list").textContent.includes(uuid(9)));
    const streamRequest = __mock.calls.find(call => call.path.endsWith("/stream"));
    check("SSE Authorization 헤더 사용", streamRequest.options.headers.Authorization === "Bearer synthetic-admin" && !streamRequest.path.includes("?"));
    action(uuid(1), "pause").click();
    await wait(() => !!action(uuid(1), "resume"));
    check("일시정지 서버 반영", __mock.jobs[0].status === "paused");
    action(uuid(1), "resume").click(); await wait(() => !!action(uuid(1), "pause"));
    check("재개 서버 반영", __mock.jobs[0].status === "active");
    const beforeCancelledConfirmation = __mock.calls.filter(c => c.options.method === "POST").length;
    window.confirm = () => false;
    action(uuid(1), "cancel").click(); await pause();
    check("취소 확인 거절은 변경 요청 없음", __mock.jobs[0].status === "active" && __mock.calls.filter(c => c.options.method === "POST").length === beforeCancelledConfirmation);
    window.confirm = () => true;
    __mock.failure = 409; action(uuid(1), "cancel").click();
    await wait(() => $("monitor-error").textContent.includes("409"));
    check("실패한 취소를 성공 표시하지 않음", __mock.jobs[0].status === "active");
    await wait(() => !monitorSession.refreshing);
    action(uuid(1), "cancel").click();
    await wait(() => jobItem(1).textContent.includes("취소") && !jobItem(1).querySelector("button"));
    check("취소 서버 반영 및 종결", __mock.jobs[0].status === "cancelled");
    const aid = uuid(2, "10000000"); action(aid, "read").click();
    await wait(() => $("monitor-unread").textContent === "1");
    check("읽음은 DB 결과로 제거", __mock.alerts[1].read_at && document.querySelectorAll(".monitor-alert").length === 1);
    $("monitor-unread-only").checked = false; $("monitor-unread-only").dispatchEvent(new Event("change"));
    await wait(() => document.querySelectorAll(".monitor-alert").length === 2);
    check("읽은 이력 다시 조회", $("monitor-alert-list").textContent.includes("읽음"));
    __mock.alerts.push(makeAlert(3)); emit(); emit();
    await wait(() => document.querySelectorAll(".monitor-alert").length === 3);
    check("중복 SSE에도 알림 한 행", new Set([...document.querySelectorAll(".monitor-alert")].map(e => e.dataset.alertId)).size === 3);
    const streams = __mock.streams.length; __mock.streams.at(-1).controller.close();
    await wait(() => __mock.streams.length > streams);
    check("끊긴 SSE 자동 재접속", $("monitor-connection").textContent.includes("연결됨"));
    const oldStream = __mock.streams.at(-1);
    __mock.deferAlerts = true; refreshMonitor(); await wait(() => !!__mock.pending);
    const stale = __mock.pending; __mock.pending = null;
    showLogin();
    check("로그아웃 시 알림과 Job 제거", !$("monitor-alert-list").children.length && !$("monitor-job-list").children.length);
    check("로그아웃 시 SSE 중단", oldStream.options.signal.aborted);
    sessionStorage.setItem("edge_admin_token", "synthetic-admin"); showDash();
    await wait(() => document.querySelectorAll(".monitor-alert").length === 2);
    check("재로그인 미확인 이력 복원", $("monitor-unread").textContent === "2" && $("monitor-unread-only").checked);
    stale(jsonResponse({ alerts: [{ ...makeAlert(999), condition_text: "오래된 다른 세션" }], unread_count: 999, next_before_id: null }));
    await pause();
    check("늦은 이전 세션 응답 차단", !$("monitor-panel").textContent.includes("오래된 다른 세션") && $("monitor-unread").textContent === "2");
    $("monitor-job-filter").value = "expired"; $("monitor-job-filter").dispatchEvent(new Event("change"));
    await wait(() => document.querySelectorAll(".monitor-job").length === 1);
    check("상태 필터", jobItem(3)?.textContent.includes("만료"));
    $("monitor-job-filter").value = ""; $("monitor-job-filter").dispatchEvent(new Event("change"));
    await wait(() => document.querySelectorAll(".monitor-job").length === 3);
    __mock.jobs.push({ ...makeJob(4), expires_at: new Date(Date.now() - 1000).toISOString() }); emit();
    await wait(() => !!jobItem(4));
    check("서버 상태 갱신 전 기간 종료 표시", jobItem(4).textContent.includes("만료") && !jobItem(4).querySelector("button"));
    for (let n = 4; n <= 55; n++) __mock.alerts.push(makeAlert(n));
    emit(); await wait(() => !$("monitor-alerts-next").disabled);
    check("미확인 총수와 페이지 분리", $("monitor-unread").textContent === "54" && document.querySelectorAll(".monitor-alert").length === 50);
    $("monitor-alerts-next").click(); await wait(() => document.querySelectorAll(".monitor-alert").length === 4);
    check("이전 알림 페이지 조회", !$("monitor-alerts-prev").disabled);
    $("monitor-alerts-prev").click(); await wait(() => document.querySelectorAll(".monitor-alert").length === 50);
    check("최신 알림 페이지 복귀", $("monitor-alerts-prev").disabled);
    __mock.jobs = Array.from({ length: 55 }, (_, n) => makeJob(n + 1)); emit();
    await wait(() => document.querySelectorAll(".monitor-job").length === 50 && !$("monitor-jobs-next").disabled);
    $("monitor-jobs-next").click(); await wait(() => document.querySelectorAll(".monitor-job").length === 5);
    check("Job 다음 페이지", !$("monitor-jobs-prev").disabled && $("monitor-jobs-next").disabled);
    $("monitor-jobs-prev").click(); await wait(() => document.querySelectorAll(".monitor-job").length === 50);
    check("Job 이전 페이지", $("monitor-jobs-prev").disabled);
    __mock.failure = 500;
    const unreadButton = document.querySelector('[data-monitor-action="read"]');
    const unreadId = unreadButton.dataset.monitorId;
    unreadButton.click(); await wait(() => $("monitor-error").textContent.includes("500"));
    await wait(() => !monitorSession.refreshing);
    check("실패한 읽음은 미확인 유지", !__mock.alerts.find(a => a.alert_id === unreadId).read_at && !!action(unreadId, "read"));
    const posts = __mock.calls.filter(c => c.options.method === "POST").length;
    const readButton = action(unreadId, "read"); readButton.click(); readButton.click();
    await wait(() => $("monitor-unread").textContent === "53");
    check("읽음 중복 클릭은 한 요청", __mock.calls.filter(c => c.options.method === "POST").length === posts + 1);
    __mock.alerts.find(a => a.alert_id === uuid(1, "10000000")).read_at = new Date().toISOString(); emit();
    await wait(() => $("monitor-unread").textContent === "52");
    check("다른 화면 읽음 변경 갱신", true);
    __mock.failList = true; emit(); await wait(() => $("monitor-error").textContent.includes("500"));
    __mock.failList = false; emit(); await wait(() => !$("monitor-error").textContent);
    check("조회 실패 후 복구 시 오류 제거", true);
    // Existing user flows remain available beside monitoring.
    $("agent-prompt").value = "현재 현장"; $("agent-form").requestSubmit();
    await wait(() => !$("agent-send").disabled && $("agent-messages").textContent.includes("기존 Agent 답변"));
    check("Agent 채팅 회귀", true);
    $("legacy-tools").open = true;
    $("analysis-prompt").value = "어제"; $("analysis-form").requestSubmit();
    await wait(() => $("analysis-answer").textContent.includes("기존 기간 분석"));
    check("기간 분석 회귀", true);
    $("prompt").value = "현재 상황"; $("query-form").requestSubmit();
    await wait(() => $("query-answer").textContent.includes("기존 직접 질의"));
    check("장치 직접 질의 회귀", true);
    check("장치 현황 유지", $("device-grid").children.length === 2);
    check("브라우저 저장소에 감시 원문 없음", [sessionStorage, localStorage].every(storage => !Array.from({ length: storage.length }, (_, i) => storage.getItem(storage.key(i))).some(v => v.includes("통로 <img"))));
    check("모바일 가로 넘침 없음", document.documentElement.scrollWidth <= innerWidth);
    __mock.deny = true;
    document.querySelector('[data-monitor-action="read"]').click();
    await wait(() => $("dash").hidden);
    check("권한 오류 시 로그인 전환·정보 제거", !sessionStorage.getItem("edge_admin_token") && !$("monitor-alert-list").children.length);
    __mock.deny = false; __mock.jobs = [makeJob(1), makeJob(2, "paused"), makeJob(3, "expired")];
    __mock.alerts = [makeAlert(1), makeAlert(2)];
    sessionStorage.setItem("edge_admin_token", "synthetic-admin"); showDash();
    await wait(() => document.querySelectorAll(".monitor-job").length === 3 && document.querySelectorAll(".monitor-alert").length === 2);
    check("실행 중 JS 오류 없음", !window.__uiError);
  } catch (error) { failures.push(error.message + " (" + window.__uiError + ")"); }
  window.__uiResult = { passed: passes.length, failures };
})();
