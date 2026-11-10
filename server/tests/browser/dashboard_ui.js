/* Uses the Agent synthetic transport. No real server, device, DB or LLM. */
(async () => {
  const failures = [], passes = [];
  const check = (name, value) => (value ? passes : failures).push(name);
  const wait = async condition => {
    for (let n = 0; n < 150; n++) {
      if (condition()) return;
      await new Promise(resolve => setTimeout(resolve, 10));
    }
    throw new Error("condition timed out");
  };
  const frame = () => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
  const fits = () => document.documentElement.scrollWidth <= innerWidth;
  const event = (id, severity) => ({ id, type: "event", device_id: "phone001", message_id: "event-" + id,
    received_at: new Date().toISOString(), payload: { severity, event_code: "PERSON_DETECTED",
      text: '<img src=x onerror="window.unsafe=true"> ' + "통로에서 움직임이 관찰되었습니다. ".repeat(40) } });
  try {
    await wait(() => $("online-count").textContent.includes("1/1"));
    const themeButton = $("theme-toggle"), root = document.documentElement;
    const initialTheme = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
    check("initial theme follows system", root.dataset.theme === initialTheme);
    $("agent-prompt").value = "테마 변경 중 입력 유지";
    themeButton.click();
    check("theme toggle persists preference", root.dataset.theme !== initialTheme && localStorage.getItem("edge_theme") === root.dataset.theme);
    check("theme toggle preserves current work", $("agent-prompt").value === "테마 변경 중 입력 유지" && $("online-count").textContent.includes("1/1"));
    check("theme toggle accessible state", themeButton.getAttribute("aria-pressed") === String(root.dataset.theme === "dark"));
    themeButton.click();
    check("theme toggle returns to original", root.dataset.theme === initialTheme);
    $("agent-prompt").value = "";
    await frame();
    check("empty alarms and monitor state", !$("alert-empty").hidden && !$("monitor-job-empty").hidden);
    check("initial layout fits", fits());
    if (innerWidth > 1100) {
      const ai = $("agent-card").getBoundingClientRect(), alarm = $("alert-panel").getBoundingClientRect();
      check("desktop AI is central", ai.left > $("devices-card").getBoundingClientRect().left && ai.right <= alarm.left);
      check("desktop AI emphasis", ai.width >= $("devices-card").getBoundingClientRect().width * 1.5);
      check("all primary panels in first viewport", ["devices-card", "alert-panel", "agent-card", "monitor-panel"].every(id => $(id).getBoundingClientRect().top < innerHeight) && document.querySelector(".timeline-card").getBoundingClientRect().top < innerHeight);
    } else if (innerWidth <= 768) {
      check("mobile alarm then AI", $("alert-panel").getBoundingClientRect().top < $("agent-card").getBoundingClientRect().top && $("agent-card").getBoundingClientRect().top < $("devices-card").getBoundingClientRect().top);
    }
    devicesCache = [
      { device_id: "phone001", name: "1번 현장", app_version: "test-full-version", connection_state: "online", last_seen_at: new Date().toISOString(), status: { battery_percent: 71, camera_state: "ready", vlm_state: "idle", received_at: new Date().toISOString() } },
      { device_id: "field_" + "x".repeat(58), connection_state: "offline", status: null }
    ];
    latestByDev.set("phone001", event(90, "info"));
    renderDevices(); await frame();
    check("mixed connection count", $("online-count").textContent === "ONLINE 1/2");
    check("device telemetry retained", $("device-grid").textContent.includes("71%") && $("device-grid").textContent.includes("ready"));
    if (innerWidth > 1100) {
      const panel = $("devices-card"), bounds = panel.getBoundingClientRect();
      check("two device cards visible without scrolling", panel.scrollHeight <= panel.clientHeight + 1 && [...$("device-grid").children].every(card => card.getBoundingClientRect().bottom <= bounds.bottom && card.getBoundingClientRect().bottom < innerHeight));
    }
    const card = $("device-grid").firstElementChild;
    card.click();
    check("device click opens full status and observation", $("detail-dialog").open && $("detail-body").textContent.includes("test-full-version") && $("detail-body").textContent.includes(event(90, "info").payload.text));
    check("device dialog escapes observation", !$("detail-body").querySelector("img:not(#photo-image), img[onerror]") && !window.unsafe);
    if ($("detail-dialog").open) $("detail-dialog").close();
    card.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
    check("device keyboard detail", $("detail-dialog").open);
    if ($("detail-dialog").open) $("detail-dialog").close();
    $("device-grid").lastElementChild.click();
    check("device without report opens detail", $("detail-dialog").open && $("detail-body").textContent.includes(devicesCache[1].device_id));
    if ($("detail-dialog").open) $("detail-dialog").close();
    const savedDevices = devicesCache;
    const stamp = Date.now();
    const monitorResult = { source: "monitor_query", type: "query_result", device_id: "phone001", message_id: null,
      request_id: "synthetic-monitor-request", job_id: "synthetic-monitor-job", received_at: new Date(stamp + 1000).toISOString(),
      payload: { answer: '<img src=x onerror="window.unsafe=true"> 사람이 보이지 않습니다. ' + "감시 원문 ".repeat(100), capture_timestamp: new Date(stamp).toISOString() } };
    __mock.devices = savedDevices.map(d => ({ ...d, latest_observation: d.device_id === "phone001" ? monitorResult : null }));
    await loadDevices();
    check("monitor analysis appears without alert", $("device-grid").firstElementChild.textContent.includes("감시 분석") && $("device-grid").firstElementChild.textContent.includes("사람이 보이지 않습니다"));
    $("device-grid").firstElementChild.click();
    check("monitor device detail has full answer and identifiers", $("detail-body").textContent.includes(monitorResult.payload.answer) && $("detail-meta").textContent.includes(monitorResult.job_id) && $("detail-meta").textContent.includes(monitorResult.request_id));
    check("monitor answer is escaped", !$("detail-body").querySelector("img:not(#photo-image), img[onerror]") && !window.unsafe);
    if ($("detail-dialog").open) $("detail-dialog").close();
    __mock.reports = [{ ...event(91, "info"), received_at: new Date(stamp).toISOString(), payload: { text: "older report" } }];
    await pollTimeline();
    check("late report response cannot replace newer monitor", $("device-grid").firstElementChild.textContent.includes("감시 분석"));
    __mock.reports = [{ ...event(92, "info"), received_at: new Date(stamp + 2000).toISOString(), payload: { text: "newer event" } }];
    await pollTimeline();
    check("newer event replaces monitor", $("device-grid").firstElementChild.textContent.includes("이벤트") && $("device-grid").firstElementChild.textContent.includes("newer event"));
    __mock.devices = null; __mock.reports = []; devicesCache = savedDevices;
    latestByDev.set("phone001", event(90, "info")); resetTimeline(); renderDevices();
    devicesCache.forEach(d => d.connection_state = "offline"); renderDevices();
    check("all offline count", $("online-count").textContent === "ONLINE 0/2");
    const publishAlarm = async rep => {
      (__mock.eventAlarms ||= []).push(rep);
      await refreshEventAlarms();
      await wait(() => activeAlerts.some(item => item._key === alarmKey(rep)));
    };
    await clearAlerts();
    await publishAlarm(event(1, "warning"));
    check("warning severity presentation", $("alert-panel").dataset.severity === "warning" && $("alert-empty").hidden);
    check("collapsed alarm shows text preview", $("alert-list").querySelector(".alert-preview").getBoundingClientRect().height > 0);
    await publishAlarm(event(2, "critical"));
    check("critical severity and banner", $("alert-panel").dataset.severity === "critical" && !$("alarm-banner").hidden);
    check("alarm text safely rendered", !$("alert-list").querySelector("img") && !window.unsafe);
    const details = $("alert-list").querySelector("details");
    details.querySelector("summary").click();
    check("full alarm accessible", details.open && getComputedStyle(details.querySelector(".alert-full")).display !== "none" && details.querySelector(".alert-full").textContent === event(2, "critical").payload.text);
    details.querySelector("summary").click();
    check("alarm collapse", !details.open);
    __mock.eventAckFail = true;
    $("alert-list").querySelector(".xbtn").click();
    await wait(() => $("event-alarm-error").textContent.includes("저장하지 못했습니다"));
    check("failed acknowledgement preserves card and banner", activeAlerts.length === 2 && !$("alarm-banner").hidden);
    __mock.eventAckFail = false; __mock.eventAckDefer = true;
    $("alert-list").querySelector(".xbtn").click();
    await wait(() => !!__mock.eventAckPending);
    check("acknowledgement waits for server commit", activeAlerts.length === 2 && !$("alarm-banner").hidden && $("alert-clear").disabled);
    __mock.eventAckPending.resolve(); __mock.eventAckDefer = false;
    await wait(() => activeAlerts.length === 1);
    check("dismiss retains remaining severity", $("alert-panel").dataset.severity === "warning" && $("alarm-banner").hidden);
    await clearAlerts();
    check("clear restores neutral state", !$("alert-empty").hidden && $("alert-panel").dataset.severity === "neutral");
    await publishAlarm(event(201, "warning"));
    await dismissAlert(alarmKey(event(201, "warning")));
    await publishAlarm(event(202, "critical"));
    await dismissAlarmBanner();
    check("banner confirmation clears same event card", activeAlerts.length === 0 && $("alarm-banner").hidden);
    // 서버 원장은 그대로 두고 브라우저 저장소/세션을 초기화한다.
    stopEventAlarms(); localStorage.clear(); localStorage.setItem("edge_sound", "off"); startEventAlarms();
    await wait(() => eventAlarmSession.hydrated);
    check("independent browser storage cannot revive confirmed alarms", activeAlerts.length === 0 && $("alarm-banner").hidden);
    await publishAlarm(event(204, "warning"));
    await publishAlarm(event(205, "critical"));
    await clearAlerts();
    check("clear all hides banner", activeAlerts.length === 0 && $("alarm-banner").hidden);
    startEventAlarms(); await wait(() => eventAlarmSession.hydrated);
    check("cleared alarms stay cleared after refresh", activeAlerts.length === 0 && $("alarm-banner").hidden);
    await publishAlarm(event(206, "warning"));
    check("new alarm still appears after refresh", activeAlerts.some(item => item._key === "phone001/event-206"));
    __mock.eventAlarmDefer = true; const oldRead = refreshEventAlarms();
    await wait(() => !!__mock.eventAlarmPending);
    const staleRead = __mock.eventAlarmPending;
    await clearAlerts(); staleRead.resolve(); __mock.eventAlarmDefer = false; await oldRead;
    check("late pre-acknowledgement response cannot revive card", activeAlerts.length === 0 && $("alarm-banner").hidden);
    __mock.eventAlarmDefer = true; const oldSessionRead = refreshEventAlarms();
    await wait(() => __mock.eventAlarmPending !== staleRead);
    const oldSession = __mock.eventAlarmPending;
    __mock.eventAlarmDefer = false; startEventAlarms(); await wait(() => eventAlarmSession.hydrated);
    oldSession.rejectAuth(); await oldSessionRead;
    check("stale auth error cannot log out new alarm session", !$("dash").hidden && !!eventAlarmSession?.hydrated);
    const migrated = { ...event(300, "critical"), message_id: "00000000-0000-4000-8000-000000000300" };
    __mock.eventAlarms.push(migrated);
    localStorage.setItem("edge_alarm_banner_dismissed", JSON.stringify([alarmKey(migrated), "bad-key"]));
    localStorage.setItem("edge_alerts", JSON.stringify([{ text: "legacy-private-cache" }]));
    startEventAlarms(); await wait(() => eventAlarmSession.hydrated);
    check("legacy valid acknowledgement migrates to shared server", __mock.eventAcknowledged.has(alarmKey(migrated)) && activeAlerts.length === 0);
    check("legacy local alarm text removed after migration", !localStorage.getItem("edge_alerts") && !localStorage.getItem("edge_alarm_banner_dismissed"));
    __mock.eventAlarms.push(event(301, "critical"));
    const originalBeep = beep, sounds = []; beep = count => sounds.push(count);
    startEventAlarms(); await wait(() => eventAlarmSession.hydrated);
    check("restored unacknowledged alarm is silent", sounds.length === 0 && !$("alarm-banner").hidden);
    await publishAlarm(event(302, "warning"));
    check("new event still requests alarm sound", sounds.length === 1);
    beep = originalBeep;
    mockAcknowledgeEvent({all:true});
    document.dispatchEvent(new Event("visibilitychange"));
    await wait(() => activeAlerts.length === 0);
    check("returning tab synchronizes another browser acknowledgement", $("alarm-banner").hidden);
    await clearAlerts();
    __mock.reports = [];
    resetTimeline();
    __mock.reports = Array.from({ length: 25 }, (_, n) => n === 0 ? event(100, "info") : {
      id: 100 - n, type: "report", device_id: "field_" + "x".repeat(58), message_id: "report-" + n,
      received_at: new Date(Date.now() - n * 1000).toISOString(), payload: { text: "긴현장관찰".repeat(80) }
    });
    await pollTimeline(); await frame();
    check("timeline preserves records", $("report-rows").children.length === 25);
    for (const type of ["event", "report"]) {
      const row = [...$("report-rows").children].find(item => item.children[2].textContent === type);
      const [time, device, tag, body] = [...row.children].map(cell => cell.getBoundingClientRect());
      const bounds = row.getBoundingClientRect();
      check(type + " body uses full timeline width", Math.abs(body.left - device.left) <= 1 && bounds.right - body.right <= 12 && bounds.right - body.right >= 8);
      check(type + " tag stays at right above body", Math.abs(tag.right - body.right) <= 1 && tag.left >= device.right && body.top >= Math.max(device.bottom, tag.bottom));
      check(type + " preview keeps three line clamp", getComputedStyle(row.lastElementChild).webkitLineClamp === "3" && body.height <= parseFloat(getComputedStyle(row.lastElementChild).lineHeight) * 3 + 1);
    }
    check("timeline keyboard detail", (() => {
      $("report-rows").firstChild.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
      return $("detail-dialog").open && $("detail-body").textContent.includes("통로");
    })());
    $("detail-dialog").close();
    const timelineHeading = document.querySelector('.timeline-heading') || document.querySelector('.timeline-head h2');
    const headingBox = timelineHeading.getBoundingClientRect();
    const cleanupBox = document.querySelector('.history-cleanup-controls').getBoundingClientRect();
    const headBox = document.querySelector('.timeline-head').getBoundingClientRect();
    check("cleanup controls stay at heading right edge", cleanupBox.left >= headingBox.right && cleanupBox.top < headingBox.bottom && Math.abs(cleanupBox.right - headBox.right) <= 2);
    check("empty cleanup result reserves no record space", $("history-cleanup-result").getBoundingClientRect().height === 0 && getComputedStyle($("history-cleanup-result")).display === "none");
    check("history cleanup defaults to five days", $("history-keep-days").value === "5");
    __mock.reports[0] = { ...__mock.reports[0], type: "report", payload: { text: "정리할 오래된 기록1" }, received_at: new Date(Date.now() - 20 * 86400000).toISOString() };
    __mock.reports[1] = { ...__mock.reports[1], type: "event", payload: { text: "정리할 오래된 기록2" }, received_at: new Date(Date.now() - 20 * 86400000).toISOString() };
    $("timeline-delete-btn").click();
    await wait(() => !$("history-cleanup-confirm").disabled);
    check("history preview before destructive request", $("history-cleanup-dialog").open && !$("delete-dialog").open && !__mock.cleanupPosts?.length);
    check("history preview shows fixed date and type counts", $("history-cleanup-preview").textContent.includes(agentTime(historyCleanupRun.plan.cutoff)) && historyCleanupRun.plan.delete_reports === 1 && historyCleanupRun.plan.delete_events === 1);
    $("history-cleanup-cancel").click(); await frame();
    check("history preview cancel preserves records", !$("history-cleanup-dialog").open && __mock.reports.length === 25 && !__mock.cleanupPosts?.length);
    $("history-keep-days").value = "custom"; $("history-keep-days").dispatchEvent(new Event("change"));
    check("custom retention input appears", !$("history-custom-label").hidden);
    const previewCount = __mock.cleanupPreviews.length;
    $("history-custom-days").value = "1.5"; $("timeline-delete-btn").click();
    check("fractional retention cannot preview", __mock.cleanupPreviews.length === previewCount && !$("history-cleanup-dialog").open);
    $("history-custom-days").value = "10"; $("timeline-delete-btn").click();
    await wait(() => !$("history-cleanup-confirm").disabled);
    check("custom retention uses requested days", historyCleanupRun.plan.keep_days === 10);
    $("history-cleanup-cancel").click(); await frame();
    $("history-keep-days").value = "5"; $("history-keep-days").dispatchEvent(new Event("change"));
    const savedReports = __mock.reports; __mock.reports = [];
    $("timeline-delete-btn").click(); await wait(() => !!historyCleanupRun?.plan);
    check("empty preview cannot execute", $("history-cleanup-confirm").disabled && historyCleanupRun.plan.delete_total === 0);
    $("history-cleanup-cancel").click(); await frame(); __mock.reports = savedReports;
    __mock.cleanupPreviewFailure = true; $("timeline-delete-btn").click();
    await wait(() => $("history-cleanup-error").textContent.includes("미리보기 실패"));
    check("failed preview cannot execute", $("history-cleanup-confirm").disabled && !historyCleanupRun.plan);
    $("history-cleanup-cancel").click(); await frame(); __mock.cleanupPreviewFailure = false;
    __mock.cleanupPreviewDefer = true; $("timeline-delete-btn").click();
    await wait(() => !!__mock.latePreview);
    const latePreview = __mock.latePreview;
    $("history-cleanup-cancel").click(); await frame(); __mock.cleanupPreviewDefer = false;
    $("timeline-delete-btn").click(); await wait(() => !$("history-cleanup-confirm").disabled);
    const currentPreview = historyCleanupRun.plan.preview_id;
    latePreview(); await frame();
    check("late cancelled preview cannot replace current plan", historyCleanupRun.plan.preview_id === currentPreview);
    __mock.deferReports = true; const staleTimeline = loadOlder();
    await wait(() => !!__mock.lateReports);
    __mock.reports.push({ ...event(9000, "info"), received_at: new Date(Date.now() - 20 * 86400000).toISOString() });
    __mock.cleanupCommitDefer = true;
    $("history-cleanup-confirm").click();
    $("history-cleanup-confirm").dispatchEvent(new MouseEvent("click"));
    await wait(() => !!__mock.finishCleanup);
    check("confirmation locks duplicate execution", __mock.cleanupPosts.length === 1 && $("history-cleanup-confirm").disabled && $("history-cleanup-cancel").disabled);
    check("confirmation sends only server plan", JSON.stringify(Object.keys(__mock.cleanupPosts[0].body)) === '["preview_id"]' && __mock.cleanupPosts[0].body.preview_id === currentPreview);
    __mock.finishCleanup(); __mock.cleanupCommitDefer = false;
    await wait(() => !$("history-cleanup-dialog").open && $("report-rows").children.length === 24);
    __mock.lateReports(); await staleTimeline; await frame();
    check("late pre-cleanup timeline cannot restore deleted rows", !$("report-rows").textContent.includes("정리할 오래된 기록") && $("report-rows").children.length === 24);
    check("new records outside preview are retained", __mock.reports.some(row => row.id === 9000) && __mock.reports.length === 24);
    check("actual deletion and remaining counts displayed", $("history-cleanup-result").textContent.includes("보고 1건") && $("history-cleanup-result").textContent.includes("남은 기록 24건"));
    __mock.cleanupFailure = true; $("timeline-delete-btn").click();
    await wait(() => !$("history-cleanup-confirm").disabled); $("history-cleanup-confirm").click();
    await wait(() => $("history-cleanup-error").textContent.includes("만료"));
    check("expired plan requires fresh preview", !historyCleanupRun.plan && $("history-cleanup-confirm").disabled && __mock.reports.length === 24);
    $("history-cleanup-cancel").click(); await frame(); __mock.cleanupFailure = false;
    $("delete-btn").click();
    check("legacy full wipe retains separate typed confirmation", $("delete-dialog").open && $("delete-confirm-btn").disabled && $("delete-confirm-input").value === "");
    $("delete-cancel-btn").click();
    check("retention controls fit viewport", fits());
    check("info event does not activate alarm", activeAlerts.length === 0 && $("alarm-banner").hidden);
    $("agent-prompt").value = "현장의 현재 상황을 확인해 줘"; $("agent-form").requestSubmit();
    await wait(() => __mock.agents.length === 1);
    check("submission and loading", $("agent-send").disabled && $("agent-messages").getAttribute("aria-busy") === "true");
    const item = __mock.agents.at(-1);
    for (const data of [{ type: "delta", text: "## 관찰 결과\n- 통로 움직임 의심\n- 추가 현장 확인이 필요합니다.\n<img src=x onerror=alert(1)>" }, { type: "done", sources: [] }]) {
      item.controller.enqueue(new TextEncoder().encode("data: " + JSON.stringify(data) + "\n\n"));
    }
    item.controller.close(); await wait(() => !$("agent-send").disabled);
    check("answer safely rendered", $("agent-messages").textContent.includes("통로 움직임") && !$("agent-messages").querySelector(".agent-exchange img"));
    check("long data fits viewport", fits());
    $("legacy-tools").open = true; await frame();
    check("auxiliary controls accessible", $("analysis-prompt").getBoundingClientRect().width > 0 && $("prompt").getBoundingClientRect().width > 0 && fits());
    $("legacy-tools").open = false;
    __mock.cleanupPreviewDefer = true;
    const previousPreview = __mock.latePreview;
    $("timeline-delete-btn").click(); await wait(() => __mock.latePreview !== previousPreview);
    const logoutPreview = __mock.latePreview;
    $("logout-btn").click(); logoutPreview(); await frame();
    check("logout cancels preview and ignores late response", !$("history-cleanup-dialog").open && !historyCleanupRun && !$("history-cleanup-result").textContent);
    __mock.cleanupPreviewDefer = false;
    sessionStorage.setItem("edge_admin_token", "synthetic-browser-admin"); showDash();
    await wait(() => $("report-rows").children.length === 24);
    await document.fonts.ready;
    check("no runtime errors", !window.__uiError);
    window.scrollTo(0, 0);
  } catch (error) { failures.push(error.message); }
  window.__uiResult = { passed: passes.length, failures };
})();
