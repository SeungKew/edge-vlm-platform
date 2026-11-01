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
    clearAlerts();
    addAlert(event(1, "warning"), false);
    check("warning severity presentation", $("alert-panel").dataset.severity === "warning" && $("alert-empty").hidden);
    check("collapsed alarm shows text preview", $("alert-list").querySelector(".alert-preview").getBoundingClientRect().height > 0);
    addAlert(event(2, "critical"), false); raiseAlarm(event(2, "critical"));
    check("critical severity and banner", $("alert-panel").dataset.severity === "critical" && !$("alarm-banner").hidden);
    check("alarm text safely rendered", !$("alert-list").querySelector("img") && !window.unsafe);
    const details = $("alert-list").querySelector("details");
    details.querySelector("summary").click();
    check("full alarm accessible", details.open && getComputedStyle(details.querySelector(".alert-full")).display !== "none" && details.querySelector(".alert-full").textContent === event(2, "critical").payload.text);
    details.querySelector("summary").click();
    check("alarm collapse", !details.open);
    $("alert-list").querySelector(".xbtn").click();
    check("dismiss retains remaining severity", activeAlerts.length === 1 && $("alert-panel").dataset.severity === "warning");
    $("alert-clear").click(); $("alarm-dismiss").click();
    check("clear restores neutral state", !$("alert-empty").hidden && $("alert-panel").dataset.severity === "neutral");
    // Dismissed alerts and the banner must stay dismissed after a refresh-like hydration.
    clearAlerts();
    addAlert(event(201, "warning"), false);
    $("alert-list").querySelector(".xbtn").click();
    addAlert(event(202, "critical"), false); raiseAlarm(event(202, "critical"));
    $("alarm-dismiss").click();
    $("alert-list").querySelector(".xbtn").click();
    check("dismissed alarm stays hidden before refresh", activeAlerts.length === 0 && $("alarm-banner").hidden);
    resetTimeline(); activeAlerts = loadAlerts();
    __mock.reports = [event(201, "warning"), event(202, "critical")];
    await pollTimeline();
    check("dismissed alarms stay dismissed after refresh", activeAlerts.length === 0 && $("alarm-banner").hidden);
    clearAlerts();
    addAlert(event(204, "warning"), false);
    addAlert(event(205, "critical"), false); raiseAlarm(event(205, "critical"));
    $("alert-clear").click();
    check("clear all hides banner", activeAlerts.length === 0 && $("alarm-banner").hidden);
    resetTimeline(); activeAlerts = loadAlerts();
    __mock.reports = [event(204, "warning"), event(205, "critical")];
    await pollTimeline();
    check("cleared alarms stay cleared after refresh", activeAlerts.length === 0 && $("alarm-banner").hidden);
    __mock.reports = [event(206, "warning")];
    await pollTimeline();
    check("new alarm still appears after refresh", activeAlerts.some(a => a._key === "phone001/event-206"));
    clearAlerts();
    __mock.reports = [];
    resetTimeline();
    __mock.reports = Array.from({ length: 25 }, (_, n) => n === 0 ? event(100, "info") : {
      id: 100 - n, type: "report", device_id: "field_" + "x".repeat(58), message_id: "report-" + n,
      received_at: new Date(Date.now() - n * 1000).toISOString(), payload: { text: "긴현장관찰".repeat(80) }
    });
    await pollTimeline(); await frame();
    check("timeline preserves records", $("report-rows").children.length === 25);
    check("timeline keyboard detail", (() => {
      $("report-rows").firstChild.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", bubbles: true }));
      return $("detail-dialog").open && $("detail-body").textContent.includes("통로");
    })());
    $("detail-dialog").close();
    check("timeline delete opens shared dialog", (() => {
      $("timeline-delete-btn").click();
      const ready = $("delete-dialog").open && $("delete-confirm-btn").disabled && $("delete-confirm-input").value === "";
      $("delete-dialog").close();
      return ready;
    })());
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
    await document.fonts.ready;
    check("no runtime errors", !window.__uiError);
    window.scrollTo(0, 0);
  } catch (error) { failures.push(error.message); }
  window.__uiResult = { passed: passes.length, failures };
})();
