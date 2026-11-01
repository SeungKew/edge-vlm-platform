/* E-23 focused DOM checks; transport is synthetic, not Android acceptance. */
(async () => {
  const failures = [], passes = [];
  const check = (name, condition) => (condition ? passes : failures).push(name);
  const wait = async condition => {
    for (let i = 0; i < 250; i++) { if (condition()) return; await new Promise(resolve => setTimeout(resolve, 10)); }
    throw new Error("photo condition timed out");
  };
  const originalFetch = window.fetch, createURL = URL.createObjectURL.bind(URL), revokeURL = URL.revokeObjectURL.bind(URL);
  const calls = [], revoked = [];
  let mode = "success", delayed = null, serial = 0, contentWait = false;
  const rejections = {
    resolution: { code: "PHOTO_RESOLUTION_EXCEEDED", message: "사진의 긴 변이 최대 1280px를 초과했습니다." },
    metadata: { code: "PHOTO_METADATA_FORBIDDEN", message: "사진에 허용되지 않은 메타데이터가 포함되어 있습니다." },
  };
  const json = (value, status = 200) => new Response(JSON.stringify(value), { status, headers: { "Content-Type": "application/json" } });
  const row = (rid, status = "completed") => ({ request_id: rid, status, availability: "available",
    capture_timestamp: new Date().toISOString(), content_expires_at: new Date(Date.now() + (mode === "expire" ? 500 : 300000)).toISOString(),
    error_code: status === "failed" ? rejections[mode]?.code || "PHOTO_SHARING_DISABLED" : null,
    message: status === "failed" ? rejections[mode]?.message || "현장 사진 공유가 허용되지 않았습니다." : null });
  // A generated canvas JPEG is synthetic and contains no personal data.
  const canvas = document.createElement("canvas"); canvas.width = 320; canvas.height = 180;
  const ctx = canvas.getContext("2d"); ctx.fillStyle = "#24476a"; ctx.fillRect(0, 0, 320, 180);
  ctx.fillStyle = "#ffffff"; ctx.font = "20px sans-serif"; ctx.fillText("Synthetic site photo", 55, 92);
  const jpeg = await new Promise(resolve => canvas.toBlob(resolve, "image/jpeg"));
  URL.createObjectURL = blob => createURL(blob);
  URL.revokeObjectURL = url => { revoked.push(url); revokeURL(url); };
  window.fetch = async (url, options = {}) => {
    const path = String(url);
    if (!path.includes("/photos")) return originalFetch(url, options);
    calls.push({ path, options });
    if (options.method === "POST") {
      serial++;
      if (mode === "defer-create") return new Promise(resolve => { delayed = () => resolve(json(row(String(serial)), 202)); });
      return json(row(String(serial), mode === "deny" || mode === "poll" || rejections[mode] ? "pending" : "completed"), 202);
    }
    if (path.endsWith("/content")) {
      if (mode === "auth") return json({}, 401);
      if (mode === "defer-content") return new Promise(resolve => {
        contentWait = true; delayed = () => resolve(new Response(jpeg, { headers: { "Content-Type": "image/jpeg" } }));
      });
      return new Response(jpeg, { headers: { "Content-Type": "image/jpeg" } });
    }
    return json(row(String(serial), mode === "deny" || rejections[mode] ? "failed" : "completed"));
  };
  try {
    await wait(() => devicesCache.length > 0);
    let device = { ...devicesCache[0], photo_supported: true, connection_state: "online" };
    devicesCache = [device];
    openDeviceDetail(device);
    check("상세 사진 버튼과 요청 시 권한 안내", !$("photo-view-btn").disabled && $("photo-status").textContent.includes("요청 시"));
    mode = "deny"; $("photo-view-btn").click();
    check("중복 클릭 차단", $("photo-view-btn").disabled);
    await wait(() => !photoView.busy);
    check("OFF 응답 안내 및 재요청 허용", $("photo-status").textContent.includes("공유가 허용되지") && !$("photo-view-btn").disabled);
    check("거절에 사진GET 없음", !calls.some(c => c.path.endsWith("/content")));
    mode = "poll"; $("photo-view-btn").click();
    await wait(() => !photoView.busy);
    await wait(() => $("photo-image").naturalWidth > 0);
    check("거절 뒤 ON 새 요청·폴링·사진 표시", !$("photo-image").hidden && calls.filter(c => c.options.method === "POST").length === 2);
    const posts = calls.filter(c => c.options.method === "POST");
    check("새 촬영마다 다른 중복키", posts[0].options.headers["Idempotency-Key"] !== posts[1].options.headers["Idempotency-Key"]);
    check("인증·캐시 금지·외부 리다이렉트 차단", calls.every(c => c.options.headers.Authorization === "Bearer synthetic-browser-admin" && c.options.cache === "no-store" && c.options.redirect === "error"));
    check("촬영 시각과 보존 기한", $("photo-status").textContent.includes("촬영") && $("photo-status").textContent.includes("임시 보존"));
    const viewer = $("photo-dialog");
    check("별도 이미지 전용 창", !!viewer?.open && viewer.contains($("photo-image")) && !$("detail-body").contains($("photo-image")));
    const imageBox = $("photo-image").getBoundingClientRect();
    check("모바일·데스크톱 화면을 넓게 사용", imageBox.width >= innerWidth * .9 && imageBox.height >= innerHeight * .85 && document.documentElement.scrollWidth <= innerWidth + 1);
    const oldURL = photoView.url;
    $("photo-close-btn").click();
    await wait(() => !$("photo-dialog").open);
    check("이미지 창 닫기와 상세 복귀", $("detail-dialog").open && !$("photo-view-btn").disabled && revoked.includes(oldURL));
    mode = "success"; $("photo-view-btn").click(); await wait(() => !photoView.busy);
    check("이미지 닫은 뒤 새 사진 요청", $("photo-dialog").open && !$("photo-image").hidden);
    const escapeURL = photoView.url;
    $("photo-dialog").dispatchEvent(new Event("cancel", { cancelable: true }));
    check("ESC 취소 경로도 사진 정리", !$("photo-dialog").open && revoked.includes(escapeURL) && $("detail-dialog").open);
    mode = "expire"; $("photo-view-btn").click(); await wait(() => !photoView.busy);
    await wait(() => !$("photo-dialog").open);
    check("만료 시 이미지 창 닫기", $("photo-image").hidden && !$("photo-image").hasAttribute("src") && $("photo-status").textContent.includes("만료"));
    $("detail-dialog").close(); await wait(() => photoView === null);
    check("상세 닫기는 이미지 창도 정리", !$("photo-dialog").open && $("photo-image").hidden && !$("photo-image").hasAttribute("src"));

    for (const [name, rejection] of Object.entries(rejections)) {
      mode = name; openDeviceDetail(device); $("photo-view-btn").click();
      await wait(() => !photoView.busy);
      check(`${name}의 구체적 오류 하나만 표시`, $("photo-status").textContent === rejection.message && $("photo-image").hidden && !$("photo-view-btn").disabled);
      $("detail-dialog").close(); await wait(() => photoView === null);
    }

    openDeviceDetail(device); mode = "defer-create"; $("photo-view-btn").click();
    await wait(() => delayed);
    $("detail-dialog").close(); await wait(() => photoView === null);
    delayed(); delayed = null;
    await new Promise(resolve => setTimeout(resolve, 30));
    check("닫은 팝업의 늦은 생성응답 무시", photoView === null && !document.querySelector("#photo-image[src]"));

    openDeviceDetail(device); mode = "defer-content"; $("photo-view-btn").click();
    await wait(() => contentWait);
    openDetail({ type: "report", device_id: device.device_id, payload: { text: "다른 상세" } });
    delayed(); delayed = null;
    await new Promise(resolve => setTimeout(resolve, 30));
    check("다른 상세 전환 후 늦은 사진 무시", photoView === null && $("photo-image").hidden && !$("photo-dialog").open && $("detail-body").textContent.includes("다른 상세"));

    mode = "success"; openDeviceDetail(device); $("photo-view-btn").click();
    await wait(() => !photoView.busy);
    const disconnectURL = photoView.url;
    devicesCache = [{ ...device, connection_state: "offline", photo_supported: false }]; updatePhotoAvailability();
    check("장치 단절 사진 삭제와 버튼 비활성", $("photo-view-btn").disabled && $("photo-image").hidden && !$("photo-dialog").open && revoked.includes(disconnectURL));
    devicesCache = [device]; updatePhotoAvailability();
    check("재접속 뒤 다시 요청 가능", !$("photo-view-btn").disabled);
    mode = "auth"; $("photo-view-btn").click(); await wait(() => photoView === null);
    check("인증 만료 시 로그아웃과 사진 제거", !token() && !$("detail-dialog").open && !$("photo-dialog").open && !$("detail-body").children.length);

    sessionStorage.setItem("edge_admin_token", "synthetic-browser-admin"); devicesCache = [device];
    openDeviceDetail({ ...device, photo_supported: false });
    // Availability follows the freshest device list, so make that list unsupported too.
    devicesCache = [{ ...device, photo_supported: false }]; updatePhotoAvailability();
    check("미지원 장치 이유 표시", $("photo-view-btn").disabled && $("photo-status").textContent.includes("지원하지"));
    devicesCache = [device]; mode = "success"; openDeviceDetail(device); $("photo-view-btn").click();
    await wait(() => !photoView.busy); await wait(() => $("photo-image").naturalWidth > 0);
    $("detail-dialog").scrollTop = $("detail-dialog").scrollHeight;
  } catch (error) { failures.push(String(error.stack || error)); }
  window.__uiResult = { passes: passes.length, failures };
})();
