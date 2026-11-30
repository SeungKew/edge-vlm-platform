/* Synthetic browser-only transport: never contact a real server or LLM. */
const mockStorage = () => {
  const values = new Map();
  return { getItem: key => values.get(key) ?? null, setItem: (key, value) => values.set(key, String(value)),
    removeItem: key => values.delete(key), clear: () => values.clear(), key: i => [...values.keys()][i] ?? null,
    get length() { return values.size; } };
};
Object.defineProperty(window, "localStorage", { value: mockStorage() });
Object.defineProperty(window, "sessionStorage", { value: mockStorage() });
sessionStorage.setItem("edge_admin_token", "synthetic-browser-admin");
localStorage.setItem("edge_sound", "off");
window.__uiError = "";
window.addEventListener("error", event => { window.__uiError = String(event.message); });
window.__mock = { agents: [], reports: [], mode: "stream", calls: [] };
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
window.fetch = async (url, options = {}) => {
  const path = String(url);
  __mock.calls.push(path);
  const json = value => new Response(JSON.stringify(value), { status: 200, headers: { "Content-Type": "application/json" } });
  if (path === "/api/v1/event-alarms") {
    const snapshot = mockEventFeed();
    if (__mock.eventAlarmDefer) return new Promise(resolve => { __mock.eventAlarmPending = { options, resolve: () => resolve(json(snapshot)), rejectAuth: () => resolve(new Response("", {status:403})) }; });
    return json(snapshot);
  }
  if (path === "/api/v1/event-alarms/acknowledge") {
    const body = JSON.parse(options.body);
    (__mock.eventAckCalls ||= []).push({body, options});
    if (__mock.eventAckFail) return new Response("{}", { status: 503 });
    if (__mock.eventAckDefer) return new Promise(resolve => { __mock.eventAckPending = {options, resolve: () => resolve(json(mockAcknowledgeEvent(body))) }; });
    return json(mockAcknowledgeEvent(body));
  }
  if (path === "/api/v1/devices") return json({ devices: __mock.devices || [{ device_id: "phone001", name: "1번 현장", connection_state: "online", last_seen_at: new Date().toISOString(), app_version: "test", status: null }] });
  if (path.startsWith("/api/v1/reports")) {
    if (__mock.deferReports) {
      __mock.deferReports = false;
      const reports = structuredClone(__mock.reports);
      return new Promise(resolve => { __mock.lateReports = () => resolve(json({ reports })); });
    }
    return json({ reports: __mock.reports });
  }
  if (path.startsWith("/api/v1/messages/cleanup-preview")) {
    const days = Number(new URL(path, "https://synthetic.test").searchParams.get("keep_days"));
    const cutoff = new Date(Date.now() - days * 86400000).toISOString();
    const targets = __mock.reports.filter(row => new Date(row.received_at) < new Date(cutoff));
    const preview = { preview_id: agentUUID(), keep_days: days, cutoff,
      delete_reports: targets.filter(row => row.type === "report").length,
      delete_events: targets.filter(row => row.type === "event").length,
      delete_total: targets.length, remaining_messages: __mock.reports.length - targets.length };
    (__mock.cleanupPreviews ||= []).push({ preview, options, ids: new Set(targets.map(row => row.id)) });
    if (__mock.cleanupPreviewFailure) return new Response(JSON.stringify({ detail: { message: "미리보기 실패" } }), { status: 500 });
    if (__mock.cleanupPreviewDefer) return new Promise(resolve => { __mock.latePreview = () => resolve(json(preview)); });
    return json(preview);
  }
  if (path === "/api/v1/messages/cleanup") {
    const body = JSON.parse(options.body);
    (__mock.cleanupPosts ||= []).push({ body, options });
    const plan = __mock.cleanupPreviews.find(item => item.preview.preview_id === body.preview_id);
    if (__mock.cleanupFailure) return new Response(JSON.stringify({ detail: { message: "삭제 미리보기가 만료되었습니다." } }), { status: 409 });
    const commit = () => {
      __mock.reports = __mock.reports.filter(row => !plan.ids.has(row.id));
      return json({ deleted_reports: plan.preview.delete_reports, deleted_events: plan.preview.delete_events,
        deleted_messages: plan.preview.delete_total, remaining_messages: __mock.reports.length });
    };
    if (__mock.cleanupCommitDefer) return new Promise(resolve => { __mock.finishCleanup = () => resolve(commit()); });
    return commit();
  }
  if (path.startsWith("/api/v1/monitor-jobs")) return json({ jobs: __mock.monitorJobs || [] });
  if (path === "/api/v1/monitor-alerts/stream") {
    const stream = new ReadableStream({ start(controller) {
      options.signal?.addEventListener("abort", () => controller.error(new DOMException("aborted", "AbortError")), { once: true });
    } });
    return new Response(stream, { headers: { "Content-Type": "text/event-stream" } });
  }
  if (path.startsWith("/api/v1/monitor-alerts")) return json({ alerts: [], unread_count: 0, has_more: false, next_before_id: null });
  if (path === "/api/v1/agent") {
    const item = { options, body: JSON.parse(options.body) };
    __mock.agents.push(item);
    if (__mock.mode === "defer") return new Promise(resolve => { item.resolve = resolve; });
    if (__mock.mode === "http-error") return new Response(JSON.stringify({ error_code: "LLM_NOT_CONFIGURED", message: "로컬 LLM 설정을 확인하세요." }), { status: 503 });
    const stream = new ReadableStream({ start(controller) { item.controller = controller; } });
    return new Response(stream, { headers: { "Content-Type": "text/event-stream" } });
  }
  if (path === "/api/v1/analysis") return new Response('data: {"type":"delta","text":"기존 기간 분석 답변"}\n\ndata: {"type":"done"}\n\n', { headers: { "Content-Type": "text/event-stream" } });
  if (path.includes("/devices/") && path.endsWith("/queries")) return new Response(JSON.stringify({ request_id: "synthetic-query" }), { status: 202 });
  if (path.includes("/queries/")) return json({ status: "completed", answer: "기존 실시간 답변" });
  throw new Error("unexpected synthetic route: " + path);
};
// BROWSER_CHECKS
(async () => {
  const failures = [], passes = [];
  const check = (name, condition) => { (condition ? passes : failures).push(name); };
  const wait = async condition => {
    for (let n = 0; n < 100; n++) { if (condition()) return; await new Promise(resolve => setTimeout(resolve, 10)); }
    throw new Error("condition timed out");
  };
  const send = async prompt => {
    const before = __mock.agents.length;
    $("agent-prompt").value = prompt;
    $("agent-form").requestSubmit();
    await wait(() => __mock.agents.length === before + 1);
    return __mock.agents.at(-1);
  };
  const emit = (item, event) => {
    const bytes = new TextEncoder().encode("data: " + JSON.stringify(event) + "\n\n");
    // Split UTF-8 characters across byte boundaries, as a real stream may do.
    for (let i = 0; i < bytes.length; i++) item.controller.enqueue(bytes.slice(i, i + 1));
  };
  const complete = async (item, text = "관찰 결과입니다.", sources = []) => {
    emit(item, { type: "delta", text }); emit(item, { type: "done", sources });
    item.controller.close();
    await wait(() => !$("agent-send").disabled);
  };
  const last = () => document.querySelector(".agent-exchange:last-child");
  const source = { tool: "get_observation_history", device_id: "phone001", start_at: "2026-10-29T15:00:00+09:00", end_at: "2026-10-29T18:00:00+09:00", count: 2, truncated: false };
  try {
    check("Agent 입력창 존재", !!document.getElementById("agent-form"));
    if (!$("agent-form")) throw new Error("Agent UI is required for behavior checks");
    await wait(() => $("device-grid").children.length === 1);
    check("장치와 알림 영역 유지", !!$("alert-panel") && $("online-count").textContent.includes("1/1"));
    check("장치와 대화에 접근 가능", $("devices-card").getBoundingClientRect().width > 0 && $("agent-card").getBoundingClientRect().width > 0);
    check("초기 대화는 비어 있음", !document.querySelector(".agent-exchange") && !$("agent-empty").hidden);
    const intro = $("agent-empty").querySelector("img");
    await intro.decode();
    check("안내 이미지 로딩 및 원본 크기", intro.naturalWidth === 1448 && intro.naturalHeight === 1086);
    check("기존 아이콘 대신 이미지 표시", !$("agent-empty").querySelector(".empty-symbol") && intro.getBoundingClientRect().width > 0);
    check("보조 기능 기본 접힘", !$("legacy-tools").open);
    const beforeExamples = __mock.agents.length;
    for (const button of document.querySelectorAll("[data-agent-question]")) {
      button.click();
      check("예시 질문 입력 " + button.textContent, $("agent-prompt").value === button.dataset.agentQuestion);
    }
    check("예시는 자동 질의하지 않음", __mock.agents.length === beforeExamples);
    const first = await send("어제 오후 3~6시 변화 <img src=x onerror=alert(1)>");
    check("인증 및 명시 시간대", first.options.headers.Authorization === "Bearer synthetic-browser-admin" && first.body.timezone === localTimezone());
    check("대화·요청 UUID 전달", /^[0-9a-f-]{36}$/.test(first.body.conversation_id) && /^[0-9a-f-]{36}$/.test(first.body.turn_id));
    $("agent-form").dispatchEvent(new Event("submit", { bubbles: true, cancelable: true }));
    check("중복 요청 방지", __mock.agents.length === 1 && $("agent-send").disabled);
    check("대화 시작 시 안내 이미지 숨김", $("agent-empty").hidden);
    const firstRun = agentRun;
    check("전송 직후 첫 단계 표시", $("agent-status").textContent.includes("(1/6)") && firstRun.progressHistory.textContent.includes("1. 요청 준비"));
    emit(first, { type: "status", step: 3, total: 6, text: "phone001 · 기록 조회 완료 · 2건" });
    await wait(() => $("agent-status").textContent.includes("2건"));
    check("실제로 진입한 이전 단계 보존", firstRun.progressHistory.textContent.includes("1. 요청 준비") && firstRun.progressHistory.textContent.includes("3. 자료 조회") && !firstRun.progressHistory.textContent.includes("2. 질의"));
    check("단계 및 구체적인 진행 상태 표시", last().textContent.includes("(3/6)") && last().textContent.includes("phone001 · 기록 조회 완료 · 2건"));
    firstRun.startedAt -= 3500; firstRun.phaseStartedAt -= 2500; tickAgentProgress(firstRun);
    check("실측 전체 및 단계 경과 표시", $("agent-status").textContent.includes("전체 3초") && $("agent-status").textContent.includes("현재 단계 2초"));
    check("경과초의 반복 음성 안내 방지", $("agent-status").querySelector(".agent-elapsed")?.getAttribute("aria-hidden") === "true");
    emit(first, {type: "status", step: 4, total: 6, text: "LLM 해석 중 <img src=x onerror=alert(1)>", iteration: 2, max_iterations: 6});
    await wait(() => $("agent-status").textContent.includes("LLM 검토 2/6회"));
    check("모델 검토 회차와 HTML 안전 표시", $("agent-status").textContent.includes("(4/6)") && !$("agent-status").querySelector("img"));
    emit(first, { type: "meta", sources: [source] });
    await complete(first, "한글 답변 **변화** <img src=x onerror=alert(1)> 안전을 보장하지 않습니다.", [source]);
    check("질문과 답변 HTML 실행 방지", !last().querySelector("img") && last().querySelector("strong").textContent === "변화");
    const completedStatus = $("agent-status").textContent; tickAgentProgress(firstRun);
    check("완료 후에도 실제 진행 기록 유지", firstRun.progressHistory.textContent.includes("1. 요청 준비") && firstRun.progressHistory.textContent.includes("4. 관찰 결과 해석"));
    check("완료 후 진행 타이머 정리", firstRun.progressTimer === null && $("agent-status").textContent === completedStatus && !$("agent-status").querySelector(".agent-elapsed"));
    check("UTF-8 분할 및 마크다운", last().querySelector(".agent-answer").textContent.includes("한글 답변"));
    check("출처 장치와 로컬 기간", last().querySelector(".agent-sources").textContent.includes("phone001") && !last().querySelector(".agent-sources").textContent.includes(localTimezone()) && last().textContent.includes("2026"));
    const denseSource = { ...source, count: 200, observations: Array.from({length: 200}, (_, i) => ({
      id: i + 1, received_at: "2026-10-29T15:30:00+09:00", device_timestamp: null,
      capture_timestamp: i ? "2026-10-29T15:29:00+09:00" : null })) };
    const timeProbe = renderStructured({ capture_timestamp: "2026-11-09T00:30:00Z" });
    check("상세 촬영 시각은 로컬 표시", timeProbe.querySelector("dd")?.textContent === fmtDT("2026-11-09T00:30:00Z") && !timeProbe.textContent.includes("T00:30:00Z"));
    const auditStamp = "2026-11-09T03:00:00Z";
    const auditRow = { device_id: "synthetic-time", type: "report", message_id: "display-time", received_at: auditStamp,
      device_timestamp: auditStamp, payload: { text: `관찰 ${auditStamp}`, capture_timestamp: auditStamp, nested: [{at: auditStamp}] } };
    const auditOriginal = JSON.stringify(auditRow);
    check("시간대 변경에도 UTC 원문을 그대로 표시하지 않음", /^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/.test(agentTime(auditStamp)) && !agentTime(auditStamp).includes("T03:00:00Z"));
    if (localTimezone() === "America/New_York") check("DST 로컬 변환 유지 및 접미사 생략", agentTime("2026-11-01T05:30:00Z") === "2026-11-01 01:30:00" && agentTime("2026-11-01T06:30:00Z") === "2026-11-01 01:30:00");
    check("기존 접미사 본문도 로컬 변환 후 간소화", localTimeText("촬영 2026-11-10 16:29:24 +0900 (Asia/Seoul)") === "촬영 " + agentTime("2026-11-10T07:29:24Z"));
    check("초를 생략한 ISO 시각도 변환", agentTime("2026-11-09T03:00Z") === agentTime(auditStamp) && !localTimeText("2026-11-09T03:00Z").includes("T03:00Z"));
    check("한글 조사에 붙은 본문 시각도 변환", localTimeText(`촬영${auditStamp}입니다`).includes(agentTime(auditStamp)));
    const timeRow = makeRow(auditRow);
    check("타임라인 툴팁의 시각 로컬 변환", timeRow.firstElementChild.title.includes(agentTime(auditStamp)) && !timeRow.firstElementChild.title.includes(auditStamp));
    openDetail(auditRow);
    check("보고 상세 수신·단말 시각 로컬 변환", $("detail-meta").textContent.includes(agentTime(auditStamp)) && !$("detail-meta").textContent.includes(auditStamp));
    check("본문 ISO 시각 로컬 변환", $("detail-body").querySelector(".md-body").textContent.includes(agentTime(auditStamp)));
    check("JSON 표시 복사본만 로컬 변환", !$("detail-payload").textContent.includes(auditStamp) && $("detail-payload").textContent.includes(agentTime(auditStamp)) && JSON.stringify(auditRow) === auditOriginal);
    $("detail-dialog").close();
    openDeviceDetail({device_id: "synthetic-time", connection_state: "offline", last_seen_at: auditStamp, status: {received_at: auditStamp}});
    const stateFields = [...$("detail-body").querySelectorAll("dd")].map(node => node.textContent);
    check("장치 상세 마지막수신·상태갱신 로컬 변환", stateFields.filter(text => text === agentTime(auditStamp)).length === 2);
    check("장치 JSON도 로컬 표시", !$("detail-body").querySelector("pre").textContent.includes(auditStamp));
    $("detail-dialog").close();
    check("날짜만·시간대미지정·잘못된 시각은 추측하지 않음", localTimeText("2026-11-09 2026-11-09T03:00:00 2026-02-30T03:00:00Z") === "2026-11-09 2026-11-09T03:00:00 2026-02-30T03:00:00Z" && agentTime(null) === "시각 미확인");
    const sourceProbe = document.createElement("div");
    sourceProbe.className = "agent-sources";
    last().appendChild(sourceProbe);
    renderAgentSources(sourceProbe, [denseSource]);
    const evidenceDetails = sourceProbe.querySelector("details");
    check("다량 출처는 기본 접힘", !!evidenceDetails && !evidenceDetails.open && sourceProbe.getBoundingClientRect().height < 100);
    evidenceDetails?.querySelector("summary").click();
    check("출처 펼치기에서 전체 기록 보존", evidenceDetails?.open && sourceProbe.querySelectorAll(".agent-source-record").length === 200);
    check("출처 촬영 미확인·수신 시각 구별", sourceProbe.querySelector(".agent-source-record")?.textContent.includes("미확인") && sourceProbe.textContent.includes("수신"));
    check("펼친 출처 모바일 폭 유지", sourceProbe.scrollWidth <= sourceProbe.clientWidth + 1);
    evidenceDetails?.querySelector("summary").click();
    check("출처 다시 접기", evidenceDetails && !evidenceDetails.open && sourceProbe.getBoundingClientRect().height < 100);
    renderAgentSources(sourceProbe, [{...denseSource, observations: [{id: '<img src=x onerror=alert(1)>', received_at: null, capture_timestamp: null}]}]);
    check("기록별 출처 HTML 실행 방지", !sourceProbe.querySelector("img") && sourceProbe.textContent.includes("<img"));
    renderAgentSources(sourceProbe, []);
    check("출처 초기화 시 상세 기록 제거", !sourceProbe.querySelector("details") && sourceProbe.textContent === "");
    sourceProbe.remove();
    const answerProbe = document.createElement("div"); answerProbe.className = "agent-answer md-body";
    last().appendChild(answerProbe);
    const answerMain = "사무 공간이 정리되어 있습니다. <img src=x onerror=alert(1)>";
    const answerFooter = "\n\n조회 출처:\nphone001 · 실시간 확인 · 촬영 2026-11-26 17:03:07 · 수신 2026-11-26 17:03:43 · 상태 completed\n최신 관찰 시각: phone001 2026-11-26 17:03:07\n";
    const answerCaution = "\n불확실성: 관찰 공백이 있을 수 있습니다. 보이지 않음은 존재하지 않음을 뜻하지 않습니다. 프레임의 독립성과 모델 확신의 확률은 검증되지 않았으며 현장 안전을 보장하지 않습니다.";
    renderAgentAnswer(answerProbe, answerMain + answerFooter + answerCaution);
    check("답변 본문 보존·HTML 실행 방지", answerProbe.firstElementChild.textContent === answerMain && !answerProbe.querySelector("img"));
    check("중복 출처 대신 짧은 보조 안내", !answerProbe.textContent.includes("조회 출처") && !answerProbe.textContent.includes("수신") && answerProbe.querySelector("aside").children.length === 2);
    check("보조 안내의 관찰 시각·안전 한계 보존", answerProbe.querySelector("aside").textContent.includes("17:03:07") && answerProbe.querySelector("aside").textContent.includes("현장 안전을 보장하지 않습니다"));
    check("보조 안내 모바일 폭 유지", answerProbe.scrollWidth <= answerProbe.clientWidth + 1);
    renderAgentAnswer(answerProbe, answerMain + answerFooter + "같은 촬영 시각의 반복 결과입니다. 독립적인 확인 증거로 계산하지 않습니다.\n일부 실시간 확인이 실패했습니다. 확인하지 못한 장치의 현재 상태와 전체 비교는 불확실합니다." + answerCaution);
    check("실패·반복 프레임 주의사항 유지", answerProbe.querySelector("aside").textContent.includes("실패") && answerProbe.querySelector("aside").textContent.includes("반복 결과"));
    renderAgentAnswer(answerProbe, answerMain + answerFooter);
    check("스트리밍 도중·일반 본문 임의 삭제 방지", answerProbe.textContent.includes("조회 출처") && !answerProbe.querySelector("aside"));
    answerProbe.remove();
    const second = await send("현재 상황을 확인해 줘.");
    check("대화 참조 유지·요청 키 분리", second.body.conversation_id === first.body.conversation_id && second.body.turn_id !== first.body.turn_id);
    emit(second, { type: "status", text: "스마트폰에 현재 현장 분석을 요청하고 있습니다…" });
    await wait(() => $("agent-status").textContent.includes("스마트폰"));
    check("구버전 서버 status 원문도 보존", $("agent-status").textContent.includes("스마트폰에 현재 현장 분석을 요청하고 있습니다"));
    emit(second, {type: "status", step: 3, total: 6, text: "phone001 분석 완료 · 1/2대 응답 · 성공 1대, 실패 0대"});
    await wait(() => $("agent-status").textContent.includes("1/2대 응답"));
    check("장치별 응답 수 보존", last().textContent.includes("phone001 분석 완료") && last().textContent.includes("1/2대 응답"));
    const live = { tool: "request_visual_analysis", device_id: "phone001", status: "completed", capture_timestamp: "2026-10-30T12:00:00+09:00", received_at: "2026-10-30T03:00:01Z", same_capture_as: "older" };
    await complete(second, "현재 프레임에 사람이 보입니다. 관찰 공백이 있을 수 있습니다.", [live]);
    check("대화 누적", document.querySelectorAll(".agent-exchange").length === 2);
    check("촬영 시각 및 중복 관찰 안내", last().textContent.includes("촬영") && last().textContent.includes("독립적인 확인 증거"));
    const splitTime = await send("합성 시각 분할 응답");
    emit(splitTime, {type: "delta", text: "관찰 2026-11-09T03:"});
    emit(splitTime, {type: "delta", text: "00:00Z"});
    emit(splitTime, {type: "done", sources: []});
    splitTime.controller.close();
    await wait(() => !$("agent-send").disabled);
    check("분할 SSE 본문의 시각 로컬 변환", last().querySelector(".agent-answer").textContent.includes(agentTime(auditStamp)) && !last().querySelector(".agent-answer").textContent.includes(auditStamp));
    const smsSource = { tool: "send_sms", device_id: "phone001", request_id: "synthetic-sms-id", status: "unknown", error_code: "SMS_STATUS_UNKNOWN" };
    await complete(await send("합성 SMS 발송"), "SMS 발송 결과 미확인", [smsSource]);
    check("SMS 미확정 결과와 요청 ID 표시", last().querySelector(".agent-sources").textContent.includes("결과 미확인") && last().textContent.includes(smsSource.request_id) && last().textContent.includes("자동 재발송 없음"));
    await complete(await send("합성 SMS 상태 조회"), "단말 발송 성공", [{ ...smsSource, tool: "get_sms_status", status: "sent", error_code: null }]);
    check("SMS 발송 성공과 수신 확인 구분", last().querySelector(".agent-sources").textContent.includes("수신자 도착/열람 미확인"));
    const needsPeriod = await send("감시 시작해줘");
    emit(needsPeriod, {type: "delta", text: "어떤 조건을 감시할까요? 감시할 대상이나 상황을 입력해 주세요."});
    emit(needsPeriod, {type: "done", clarification_required: true, partial: false, sources: []});
    needsPeriod.controller.close();
    await wait(() => !$("agent-send").disabled);
    check("조건 질문은 등록 성공/분석 완료와 구분", last().querySelector(".agent-turn-status").textContent.includes("추가 정보") && !last().querySelector(".agent-turn-status").classList.contains("error") && last().querySelector(".agent-answer").textContent.includes("조건"));
    const failedCreate = await send("합성 감시 등록 실패");
    emit(failedCreate, { type: "delta", text: "감시가 등록되지 않았습니다. 발송 장치를 확인해 주세요." });
    emit(failedCreate, { type: "error", code: "MONITOR_CLARIFY", message: "발송 장치를 확인해 주세요.", partial: false, sources: [] });
    await wait(() => last().querySelector(".agent-turn-status").classList.contains("error"));
    check("미등록 안내 본문이 있어도 부분 성공으로 표시하지 않음", last().querySelector(".agent-turn-status").textContent.startsWith("분석 실패"));
    failedCreate.controller.close();
    await wait(() => !$("agent-send").disabled);
    const partial = await send("과거와 현재를 비교해 줘.");
    emit(partial, { type: "delta", text: "확보한 관찰: 통로 장애물 의심" });
    emit(partial, { type: "error", code: "AGENT_LIMIT", message: "limit", partial: true, sources: [source] });
    partial.controller.close();
    await wait(() => !$("agent-send").disabled);
    check("한도 초과 부분 답변 보존", last().textContent.includes("통로 장애물 의심") && last().textContent.includes("부분 답변") && last().textContent.includes("실행 한도") && last().textContent.includes("phone001"));
    const offline = await send("두 현장 비교");
    emit(offline, { type: "delta", text: "일부 현장은 확인하지 못했습니다." });
    emit(offline, { type: "done", partial: true, sources: [{ ...live, status: "failed", error_code: "DEVICE_OFFLINE", capture_timestamp: null }] });
    offline.controller.close();
    await wait(() => !$("agent-send").disabled);
    check("오프라인 및 정상 부분 결과", last().textContent.includes("오프라인") && last().textContent.includes("일부 결과"));
    const empty = await send("어제 이벤트");
    await complete(empty, "해당 기간 기록이 없습니다.", [{ ...source, count: 0 }]);
    check("관찰 결과 없음 안내", last().textContent.includes("조회된 기록이 없습니다"));
    await complete(await send("어제 발생한 중요 이벤트를 알려줘."), "저장된 이벤트는 없습니다. 별도로 관찰 보고 44건이 확인됐습니다.",
      [{...source, tool: "get_event_history", count: 0}, {...source, count: 44}]);
    check("이벤트0건 보고존재는 오류 아닌 정상 완료", last().querySelector(".agent-turn-status").textContent === "분석 완료" && !last().querySelector(".agent-turn-status").classList.contains("error"));
    check("이벤트와 관찰보고 구분 표시", last().querySelector(".agent-answer").textContent.includes("이벤트는 없습니다") && last().textContent.includes("44건"));
    await complete(await send("어제 발생한 관찰보고 중에 특이사항 있어?"), "관찰 보고 44건을 기준으로 특이사항을 정리했습니다.",
      [{...source, count: 43}, {...source, device_id: "phone002", count: 1}]);
    check("관찰보고 특이사항 정상 완료", last().querySelector(".agent-turn-status").textContent === "분석 완료" && last().querySelector(".agent-answer").textContent.includes("특이사항"));
    check("오프라인 장치의 과거 보고도 근거 표시", last().querySelector(".agent-sources").textContent.includes("phone002"));
    await complete(await send("현재 어느 현장인지 미지정"), "확인할 장치를 지정해 주세요.", [{ tool: "get_devices", devices: [{ device_id: "phone001", connection_state: "online" }, { device_id: "phone002", connection_state: "online" }] }]);
    check("장치 미지정 안내와 선택 근거", last().textContent.includes("장치를 지정") && last().textContent.includes("phone002"));
    const jobReceipt = { tool: "create_monitor_job", job_id: "10000000-0000-4000-8000-000000000001", device_id: "phone001", mode: "event_driven", status: "active", expires_at: "2026-10-30T09:00:00Z" };
    await complete(await send("3시간 감시 등록"), "감시 등록 결과", [jobReceipt]);
    check("실제 감시 출처 표시", last().querySelector(".agent-sources").textContent.includes(jobReceipt.job_id) && last().textContent.includes("만료"));
    const broken = await send("중간 연결 종료");
    emit(broken, { type: "delta", text: "연결 종료 전에 확보한 답변" }); broken.controller.close();
    await wait(() => !$("agent-send").disabled);
    check("잘린 스트림은 완료로 표시하지 않음", last().textContent.includes("연결이 종료") && last().textContent.includes("확보한 답변"));
    __mock.mode = "http-error";
    await send("설정 오류"); await wait(() => !$("agent-send").disabled);
    check("HTTP 오류 안내", last().textContent.includes("설정"));
    __mock.mode = "stream";
    const stopped = await send("중지할 요청"); const stoppedRun = agentRun; $("agent-cancel").click();
    check("중지 시 진행 타이머 정리", stoppedRun.progressTimer === null);
    check("중지 즉시 재질의 가능", stopped.options.signal.aborted && !$("agent-send").disabled && last().textContent.includes("중지"));
    const replacement = await send("중지 후 새 질문");
    emit(stopped, { type: "error", code: "INTERNAL_ERROR", message: "OLD ERROR" }); stopped.controller.close();
    await complete(replacement, "새 질문의 정상 답변");
    check("늦은 응답이 새 질문을 덮지 않음", last().textContent.includes("새 질문의 정상 답변") && !$("agent-status").textContent.includes("OLD ERROR"));
    $("agent-clear").click();
    check("대화 지우기", !document.querySelector(".agent-exchange") && !$("agent-empty").hidden && document.activeElement === $("agent-prompt"));
    check("지우기 후 안내 이미지 복원", intro.getBoundingClientRect().height > 0);
    __mock.mode = "defer";
    const old = await send("늦은 인증 오류"); $("agent-clear").click();
    __mock.mode = "stream";
    const current = await send("새 요청"); old.resolve(new Response("", { status: 401 }));
    check("대화 지우기로 감시 참조 초기화", current.body.conversation_id !== old.body.conversation_id);
    await complete(current, "새 요청 유지");
    check("취소된 인증 오류가 새 로그인 상태를 지우지 않음", !$("dash").hidden && last().textContent.includes("새 요청 유지"));
    const pending = await send("알림 확인 중");
    __mock.reports = [{ id: 1, type: "event", device_id: "phone001", message_id: "synthetic-critical", received_at: new Date().toISOString(), payload: { severity: "critical", event_code: "smoke_suspected", text: "합성 연기 의심 알림" } }];
    await pollTimeline(); await refreshEventAlarms();
    check("Agent 처리 중 알림 유지", !$("alarm-banner").hidden && $("alert-list").textContent.includes("합성 연기"));
    await complete(pending);
    $("agent-card").scrollIntoView({ block: "start" });
    await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
    check("스크롤 중 알림이 상단 상태바를 가리지 않음", $("topbar").getBoundingClientRect().top >= $("alarm-banner").getBoundingClientRect().bottom - 1);
    $("legacy-tools").open = true;
    $("analysis-prompt").value = "어제 변화"; $("analysis-form").requestSubmit();
    await wait(() => $("analysis-answer").textContent.includes("기존 기간 분석 답변"));
    $("prompt").value = "사람?"; $("query-form").requestSubmit();
    await wait(() => $("query-answer").textContent.includes("기존 실시간 답변"));
    check("기존 두 입력 기능 유지", __mock.calls.includes("/api/v1/analysis") && __mock.calls.some(path => path.includes("/devices/phone001/queries")));
    $("legacy-tools").open = false;
    __mock.monitorJobs = [{ job_id: "00000000-0000-4000-8000-000000000001", device_id: "phone001",
      condition_text: "삭제 검증 감시", status: "expired", mode: "event_driven", starts_at: new Date(Date.now() - 3600000).toISOString(),
      expires_at: new Date(Date.now() - 1000).toISOString() }];
    await refreshMonitor();
    await complete(await send("만료된 감시 목록을 지워"), "만료된 감시 1건을 목록에서 삭제할까요?", [
      { tool: "delete_monitor_jobs", operation: "preview", scope: "expired", count: 1, stopped_count: 0 }]);
    check("목록 삭제 확인 전 항목 유지", $("monitor-job-list").children.length === 1 && last().textContent.includes("삭제 확인 대기"));
    const deletion = await send("그래, 지워"); __mock.monitorJobs = [];
    await complete(deletion, "감시 목록에서 1건을 삭제했습니다.", [
      { tool: "delete_monitor_jobs", operation: "deleted", scope: "expired", count: 1, stopped_count: 0 }]);
    await wait(() => $("monitor-job-list").children.length === 0);
    check("실제 삭제 영수증과 목록 자동 갱신", last().textContent.includes("감시 목록 삭제 · 1건"));
    __mock.monitorJobs = [{ job_id: "00000000-0000-4000-8000-000000000001", device_id: "phone001", condition_text: "유지할 감시", status: "active", mode: "event_driven", starts_at: new Date().toISOString(), expires_at: new Date(Date.now()+3600000).toISOString() }];
    await refreshMonitor();
    await complete(await send("최근 감시 알림 내역을 다 삭제헤줘"), "확인·미확인 알림 내역 3건을 모두 삭제할까요?", [
      {tool:"delete_monitor_alerts", operation:"preview", count:3, read_count:1, unread_count:2}]);
    check("알림 내역 삭제 미리보기와 감시 유지", last().textContent.includes("감시 알림 삭제 확인 대기") && $("monitor-job-list").children.length === 1);
    monitorSession.alertCursor = "old-alert"; monitorSession.alertHistory = [null];
    await complete(await send("네, 삭제해줘"), "감시 알림 내역 3건을 삭제했습니다.", [
      {tool:"delete_monitor_alerts", operation:"deleted", count:3}]);
    await wait(() => monitorSession.alertCursor === null && !monitorSession.refreshing);
    check("알림 삭제 영수증·페이지 초기화", last().textContent.includes("감시 알림 내역 삭제 · 3건") && monitorSession.alertHistory.length === 0);
    check("알림 삭제가 감시 목록을 지우지 않음", $("monitor-job-list").children.length === 1);
    for (let n = 0; n < 11; n++) await complete(await send("질문 " + n), "답변 " + n);
    check("대화 10개 상한", document.querySelectorAll(".agent-exchange").length === 10 && !$("agent-messages").textContent.includes("질문 0"));
    check("대화 원문을 저장소에 쓰지 않음", [sessionStorage, localStorage].every(storage => !Array.from({ length: storage.length }, (_, i) => storage.getItem(storage.key(i))).some(value => /질문 10|답변 10/.test(value))));
    check("반응형 가로 넘침 없음", document.documentElement.scrollWidth <= window.innerWidth);
    const box = $("agent-prompt").getBoundingClientRect();
    check("입력창 화면 폭 안에 배치", box.left >= 0 && box.right <= window.innerWidth);
    check("상단 버튼 줄바꿈 방지", getComputedStyle($("logout-btn")).whiteSpace === "nowrap" && getComputedStyle($("alarm-dismiss")).whiteSpace === "nowrap");
    // 실제 입력창의 키 이벤트가 기존 submit 흐름을 사용하는지 확인한다.
    const keyboardBefore = __mock.agents.length;
    const press = options => {
      const event = new KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true, ...options });
      $("agent-prompt").dispatchEvent(event);
      return event;
    };
    $("agent-prompt").value = "한글 입력 중";
    check("한글 조합 Enter 전송 방지", !press({ isComposing: true }).defaultPrevented && __mock.agents.length === keyboardBefore);
    check("조합 확정 229 Enter 전송 방지", !press({ keyCode: 229 }).defaultPrevented && __mock.agents.length === keyboardBefore);
    check("Shift Enter 기본 줄바꿈 허용", !press({ shiftKey: true }).defaultPrevented && __mock.agents.length === keyboardBefore);
    check("다른 키 전송 방지", !press({ key: "a" }).defaultPrevented && __mock.agents.length === keyboardBefore);
    $("agent-prompt").value = "   "; press({});
    check("공백 Enter 전송 방지", __mock.agents.length === keyboardBefore);
    $("agent-prompt").value = "첫 줄\n둘째 줄";
    const enter = press({});
    check("Enter로 기존 전송 실행", enter.defaultPrevented && __mock.agents.length === keyboardBefore + 1);
    const keyboardRequest = __mock.agents.length > keyboardBefore ? __mock.agents.at(-1) : null;
    check("Enter 전송 줄바꿈 본문 보존", keyboardRequest?.body.prompt === "첫 줄\n둘째 줄");
    $("agent-prompt").value = "처리 중 중복 질문"; press({});
    check("처리 중 Enter 중복 방지", __mock.agents.length === keyboardBefore + 1);
    if (keyboardRequest) await complete(keyboardRequest);
    press({ repeat: true });
    check("누른 채 반복 Enter 중복 방지", __mock.agents.length === keyboardBefore + 1);
    // Retain a representative state for desktop/mobile screenshot inspection.
    $("agent-clear").click();
    await complete(await send("과거와 현재 비교"), "과거에는 장애물이 의심됐고 현재 프레임에서는 보이지 않습니다. 관찰 범위 밖은 확인할 수 없습니다.", [source, live]);
    $("agent-messages").scrollTop = 0;
    window.scrollTo(0, 0);
    check("브라우저 실행 오류 없음", !window.__uiError);
    // Exercise auth-expiry reset last, then rebuild a screenshot-only example.
    __mock.mode = "defer";
    const expired = await send("인증 만료"); expired.resolve(new Response("", { status: 403 }));
    await wait(() => $("dash").hidden);
    check("인증 만료 시 대화 삭제", !document.querySelector(".agent-exchange") && !sessionStorage.getItem("edge_admin_token"));
    sessionStorage.setItem("edge_admin_token", "synthetic-browser-admin"); showDash(); __mock.mode = "stream";
    await complete(await send("로그아웃 전 대화"));
    rememberLatest({ source: "monitor_query", type: "query_result", device_id: "phone001", received_at: new Date(Date.now() + 1000).toISOString(), payload: { answer: "private-monitor-answer" } });
    renderDevices(); $("device-grid").firstElementChild.click();
    $("logout-btn").click();
    check("로그아웃 버튼으로도 대화 삭제", !document.querySelector(".agent-exchange") && $("dash").hidden);
    check("로그아웃 시 감시 원문과 캐시 제거", latestByDev.size === 0 && !$("detail-dialog").open && !$("detail-body").textContent.includes("private-monitor-answer") && !$("device-grid").children.length);
    sessionStorage.setItem("edge_admin_token", "synthetic-browser-admin"); showDash();
    await complete(await send("과거와 현재 비교"), "과거에는 장애물이 의심됐고 현재 프레임에서는 보이지 않습니다. 관찰 범위 밖은 확인할 수 없습니다.", [source, live]);
    window.scrollTo(0, 0);
  } catch (error) { failures.push(error.message); }
  window.__uiResult = { passed: passes.length, failures };
})();
