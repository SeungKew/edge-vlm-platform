# ConnectVLM - Agent Instructions

## Project Overview
Android app (Kotlin + Jetpack Compose) that connects to a VLM (Vision Language Model) endpoint and an IoT Edge WebSocket server. Captures camera images, runs VLM inference, and sends reports/events to server. Supports auto periodic reports, multi-rule event detection, SMS alerts, and server-initiated queries.

**Package:** `com.example.connectvlm`  
**Min SDK:** 24 | **Target SDK:** 37 | **Compile SDK:** 37  
**Kotlin:** 2.2.10 | **AGP:** 9.4.1 | **Compose BOM:** 2026.02.01  
**Build:** AGP 9 DSL — `compileSdk { version = release(37) }`, Java 11; release build enables optimization.

---

## 작업 원칙 (필수 · 반드시 준수)

### 역할 분담
- **AI 에이전트:** 소스 코드 수정만 담당한다.
- **사용자:** 빌드 · 실행 · 디버깅을 Android Studio에서 직접 수행한다.

### 금지 사항 (에이전트가 직접 실행하지 않는다)
- Gradle 빌드/테스트 실행: `./gradlew assembleDebug`, `testDebugUnitTest`, `connectedAndroidTest`, `lint`, `clean`, `installDebug` 등
- 에뮬레이터/실기기 실행, `adb` 명령, APK 설치, Logcat 수집
- 백그라운드 프로세스로 앱/서버를 띄우는 행위

### 대신 해야 할 일
- 검증이 필요하면 **사용자가 Android Studio에서 수행할 절차**를 단계별로 안내한다.
  - 예: `Build > Make Project`, `Run > Run 'app'`, Logcat 필터 문자열, 시험할 UI 동작 순서, 확인할 로그 문구
- 변경 후에는 항상 (1) 수정한 파일과 이유, (2) 사용자가 확인할 검증 절차, (3) 예상되는 부작용/회귀 위험을 함께 정리한다.
- 소스 수정 전에는 관련 파일을 먼저 읽고 현재 구조를 파악한 뒤 최소 변경을 제안한다.

### 코드 수정 규칙
- 기존 구조와 코딩 방식을 유지한다 (단일 `MainViewModel` + `MainScreen` 패턴, `mutableStateOf` 기반 상태, `data/` 하위 헬퍼 object/class).
- **요청한 기능에 필요한 범위만** 수정한다. 무관한 리팩터링, 파일 이동, 네이밍 변경, 의존성 추가는 하지 않는다.
- 큰 구조 변경(파일 분리, DI 도입, 라이브러리 추가, 프로토콜 변경)이 필요해 보이면 실행 전에 사용자에게 확인을 구한다.
- 프로토콜 관련 변경은 `docs/` 의 계약 문서(websocket/sms/photo v1.0)와 일치해야 한다. 계약에 없는 필드/타입을 임의로 추가하지 않는다.
- 사용자 지시 없이 git 커밋 · 브랜치 조작 · 파일 삭제를 하지 않는다.
- 주석/UI 문자열은 기존 관례(한국어 UI 문구, 영어 로그 태그)를 따른다.

---

## Key Architecture

### Core Components
| File | Responsibility |
|------|----------------|
| `MainActivity.kt` | Entry point; splash → `MainScreen`, `by viewModels()` |
| `MainViewModel.kt` | Single ViewModel (~1,200 lines): all state, WebSocket lifecycle, timers, VLM calls, SMS/photo command handling, SharedPreferences persistence |
| `ui/MainScreen.kt` | Single Compose screen (~1,400 lines): header/server settings, auto report & event cards, SMS card, query/response, log terminal, dialogs |
| `ui/SplashScreen.kt` | Startup splash (3s) shown before `MainScreen` |
| `data/EdgeWebSocketClient.kt` | WebSocket protocol: hello handshake, heartbeat, reconnect, ack/pending queue, `query`/`sms_send`/`photo_capture` dispatch, report/event/result send |
| `data/LlmApiClient.kt` | HTTP client for OpenAI-compatible `/v1/chat/completions`; auto-retries `localhost` → `10.0.2.2` for emulator |
| `data/CameraHelper.kt` | Camera2 API silent rear-camera capture (1920x1080 max), rotation correction |
| `data/PendingQueue.kt` | File-backed JSON queue for offline `report`/`event` persistence |
| `data/photo/PhotoData.kt` | `PhotoCaptureCommand` parsing + `PhotoResult` sealed type |
| `data/photo/PhotoUploader.kt` | JPEG resize/compress (≤2MiB), metadata strip, SHA-256, HTTPS PUT upload with retry |
| `data/sms/SmsDispatcher.kt` | `sms_send` validation (E.164, length, expiry), permission/SIM/busy checks, `SmsManager` send with per-part callbacks |
| `data/sms/SmsLedger.kt` | File-backed SMS ledger: dedup, execution state, result retransmission, crash recovery |
| `data/sms/SmsRecord.kt` | SMS command/result/ledger data classes + JSON serialization |
| `data/SmsHelper.kt` | Simple legacy SMS send (local event alert) |
| `service/VlmForegroundService.kt` | Foreground service (camera\|dataSync) + wake lock to keep monitoring alive |

### Protocol (WebSocket)
- **Envelope:** `protocol_version`, `type`, `message_id`, `device_id`, `timestamp`, `request_id`, `payload`
- **Types:** `hello`/`hello_ack`, `query`, `ack`, `query_result`, `report`, `event`, `status`, `error` + extensions `sms_send`/`sms_result`(`sms_v1`), `photo_capture`/`photo_result`(`photo_v1`)
- **Auth:** `Authorization: Bearer <device_token>` on WS upgrade; canonical URL `{ws|wss}://{host}/ws/v1/devices/{device_id}`
- **Negotiation:** capabilities advertised in `hello`; server approves via `hello_ack.payload.enabled_extensions`, renegotiated on every reconnect
- **Heartbeat:** Battery + camera/VLM status every N seconds (server configures interval via `hello_ack`)
- **Pending Queue:** `report`/`event` enqueued locally; flushed on `hello_ack`; `ack` from server drops by `message_id`

### Data Flow
1. **Manual Query:** User enters prompt + optional image → `sendQuery()` → `LlmApiClient` → VLM → `sendReport()` to server
2. **Auto Report:** Timer → camera capture → VLM with `reportPromptText` → `sendReport()`
3. **Auto Event:** Timer → camera capture → VLM per enabled rule (prompt = `conditionPrompt`) → if response contains `[yes]` → `sendEvent()` + optional SMS
4. **Server Query:** `query` received → ACK immediately → camera capture → VLM → `query_result` success/error (`QUERY_EXPIRED`, `DEVICE_BUSY`, `CAMERA_UNAVAILABLE`, `VLM_FAILURE`)
5. **Server SMS:** `sms_send` → `SmsLedger.registerCommand` (dedup) → `SmsDispatcher` → `sms_result` + ack; unsent results retransmitted
6. **Server Photo:** `photo_capture` → local sharing toggle + expiry + busy checks → ACK → capture → JPEG upload (raw PUT) → `photo_result`


---

## Developer Commands

> ⚠️ 아래 명령은 **사용자가 직접 실행**한다. 에이전트는 실행하지 않고 필요 시 안내만 한다.

```bash
# Build debug APK
./gradlew assembleDebug

# Run unit tests (host JVM)
./gradlew testDebugUnitTest

# One test class (user runs; agents must not)
./gradlew testDebugUnitTest --tests "com.example.connectvlm.data.photo.PhotoProtocolTest"

# Run instrumented tests (device/emulator required)
./gradlew connectedAndroidTest

# Lint
./gradlew lint

# Clean
./gradlew clean

# Install debug APK to connected device
./gradlew installDebug
```

**Note:** Configuration cache is enabled (`org.gradle.configuration-cache=true` in `gradle.properties`). First run after build script changes may be slower.

---

## Testing Quirks
- 실제 JVM 단위 테스트가 일부 존재한다: `SmsProtocolTest` (SMS 명령 검증/마스킹), `PhotoProtocolTest` (photo payload·SHA-256·업로드 URL 처리). Android 프레임워크 없이 도는 순수 로직 대상이며 `org.json` 은 testImplementation으로 제공된다.
- `ExampleUnitTest`, `ExampleInstrumentedTest` 는 템플릿 수준이다.
- Instrumented 테스트와 실제 기능 검증(카메라/SMS/WebSocket/VLM)은 실기기·에뮬레이터 + 서버가 필요하며 **사용자가 직접** 수행한다. 에이전트는 절차만 안내한다.
- 순수 로직(파싱/검증/포맷팅)을 추가하면 `app/src/test/` 에 JVM 테스트를 함께 추가하는 편이 좋다.

---

## Important Constraints & Gotchas

1. **Single ViewModel God Class** — All state and logic in `MainViewModel`. Adding features means modifying this ~1,200-line file. Consider extracting use cases if expanding (ask the user first).

2. **Emulator Localhost Mapping** — `LlmApiClient` automatically retries `localhost` → `10.0.2.2` for emulator. For physical device, use actual LAN IP.

3. **Camera Permission** — Requested on demand. Auto report/event timers skip with a status message when missing; server `query` falls back to the last `selectedImageBitmap` or returns `CAMERA_UNAVAILABLE`; photo requests return `CAMERA_UNAVAILABLE`.

4. **SMS / notification permission** — `SEND_SMS` and (API 33+) `POST_NOTIFICATIONS` are requested at startup in `MainScreen`; denial degrades event SMS and foreground-service visibility without crashing.

5. **Cleartext Traffic** — `android:usesCleartextTraffic="true"` in manifest for HTTP VLM endpoints (e.g., local llama.cpp server).

6. **WebSocket URL + auth** — `EdgeWebSocketClient` preserves the configured scheme (ws/wss). If the base URL already contains `/ws/v1`, it appends `/{deviceId}` directly; otherwise it appends `/ws/v1/devices/{deviceId}`. Use a plain host URL (or one ending in `/ws/v1/devices`) to avoid a malformed path. Upgrade sends `Authorization: Bearer <device_token>`.

7. **Two retry models** — `report`/`event` are persisted in `PendingQueue` (`filesDir/pending_messages.json`), flushed on `hello_ack`, and dropped by `ack.payload.ack_message_id`. `sms_result` uses `SmsLedger` and retransmits while `sms_v1` is enabled. `photo_result` has no ACK or retransmit queue.

8. **VLM Image Scaling** — `getVlmInputBitmap()` downscales to max 1024px dimension (never upscales), then JPEG 85% base64.

9. **No static analysis** — `kotlin.code.style=official` only; ktlint/detekt are not configured, so match surrounding style manually.

10. **No Dependency Injection** — Dependencies are constructed in `MainViewModel.initWebSocket()`; ViewModel is `by viewModels()`.

11. **SMS 계약** — `sms_v1` 승인 전에는 명령/결과를 주고받지 않는다. `to`는 E.164, `text`는 1–500 코드포인트, `expires_at`은 발송 시작 기한이며 `timestamp`보다 최대 120초 뒤여야 한다. 동일 `request_id`+동일 내용은 `duplicate` ACK(재발송 없음), 내용이 다르면 `INVALID_PAYLOAD`. 결과는 서버 ACK 전까지 5/10/20/30초 백오프로 재전송한다. 재시작 복구는 재발송하지 않는다: `EXECUTING` → `UNKNOWN`, `ACCEPTED` → `EXPIRED`.

12. **photo_v1 은 초안** — `docs/edge_vlm_photo_protocol_v1.0.md` 는 설계 초안(E-23 채택 대기)이다. 현장 사진 공유는 기본 OFF이며, `photo_capture` 처리 순서는 (중복 → 공유 설정 → 만료 → 장치 사용중 → accepted ACK → 카메라 권한)이다. JPEG ≤2 MiB/`max_long_edge`(기본 1280), APP1–APP15/COM 제거, `Authorization`/`X-Photo-Capture-Timestamp`/`X-Photo-SHA256` PUT, 네트워크/5xx만 0/2/5초 재시도. 중복 제거는 메모리(최근 100건)라 프로세스 종료 시 초기화된다.

13. **Foreground Service 필수** — auto report/event가 켜져 있거나 WS가 연결/연결 중일 때 시작된다. `CAMERA` 권한이 있으면 `camera|dataSync`, 없으면 `dataSync`로 폴백하며 `POST_NOTIFICATIONS`가 필요하다. 배터리 최적화 제외는 헤더 칩/`MainActivity.onResume`에서 확인·요청한다.

14. **설정 영속화** — SharedPreferences `connect_vlm_prefs` 를 쓴다. 새 설정은 `mutableStateOf` 속성 + setter + `loadSettings()`/`saveSettings()` 양쪽 등록이 필요하다. 기본값은 `loadSettings()` 에 하드코딩되어 있다(기본 device token 포함).

15. **이벤트 규칙** — VLM 응답에 `[yes]`(대소문자 무시)가 있을 때만 발생한다. `sanitizeEventCode()` 가 전송·규칙 생성·pending queue 로드 시 소문자 `^[a-z][a-z0-9_]{0,63}$` 로 정규화한다.

---

## Common Tasks

### Add or change an event rule
- Defaults: `eventRules` initializer in `MainViewModel`; runtime: "규칙 추가" dialog → `event_rules_json` in SharedPreferences.
- `eventCode` is sanitized to lowercase `snake_case` (`^[a-z][a-z0-9_]{0,63}$`); prompts must instruct the VLM to answer `[yes]`/`[no]`.

### Change VLM endpoint/model
- Settings dialog (gear) → `endpointUrl` / `modelName`; persisted. Default `http://localhost:8000/v1` + `Qwen2-VL-2B` (OpenAI-compatible).

### Add a persisted setting
- Add a `mutableStateOf` property + setter, then register it in both `loadSettings()` and `saveSettings()`; otherwise it resets on restart.

### Debug protocol
- In-app log terminal (`wsLogs`, last 150 entries; "로그 지우기").
- Logcat (user runs): `adb logcat -s EdgeWebSocketClient PhotoUploader SmsDispatcher SmsLedger CameraHelper`.

### Enable auto features
- **Auto report:** toggle + 1/5/10/30 min + non-empty prompt.
- **Auto event:** toggle + interval + ≥1 enabled rule with non-empty `conditionPrompt`; fires on `[yes]`.
- **SMS alerts:** toggle + phone + `SEND_SMS`; local event alerts use `SmsHelper`, server `sms_send` uses the ledger/dispatcher.
- **Photo sharing:** separate toggle (default off) + negotiated `photo_v1`; not tied to auto timers.

---

## File Reference Quick Links

| Area | Files |
|------|-------|
| Build config | `build.gradle.kts`, `app/build.gradle.kts`, `gradle/libs.versions.toml`, `gradle.properties` |
| Manifest/Permissions | `app/src/main/AndroidManifest.xml` |
| Entry point | `MainActivity.kt`, `ui/SplashScreen.kt` |
| ViewModel (all logic) | `MainViewModel.kt` |
| UI (all screens) | `ui/MainScreen.kt` |
| WebSocket protocol | `data/EdgeWebSocketClient.kt` |
| VLM HTTP client | `data/LlmApiClient.kt` |
| Camera capture | `data/CameraHelper.kt` |
| Offline queue | `data/PendingQueue.kt` |
| SMS (server-command) | `data/sms/{SmsDispatcher,SmsLedger,SmsRecord}.kt` |
| SMS (local alert) | `data/SmsHelper.kt` |
| Photo sharing | `data/photo/{PhotoData,PhotoUploader}.kt` |
| Foreground service | `service/VlmForegroundService.kt` |
| Protocol specs | `docs/edge_vlm_{websocket,sms,photo}_protocol_v1.0.md` |
| JVM unit tests | `app/src/test/java/com/example/connectvlm/data/{sms,photo}/*Test.kt` |
| Theme | `ui/theme/{Theme,Color,Type}.kt` |

---

## Verification Guide (사용자용 체크리스트)

변경 후 에이전트가 안내할 기본 검증 절차:

1. **컴파일 확인:** Android Studio `Build > Make Project` (또는 사용자가 `./gradlew assembleDebug` 실행)
2. **단위 테스트:** Android Studio에서 테스트 클래스 우클릭 `Run`, 또는 `./gradlew testDebugUnitTest`
3. **실행:** `Run > Run 'app'` → 스플래시 3초 후 메인 화면 진입 확인
4. **WebSocket:** 헤더의 "서버 연결" 탭 → 상태가 `온라인 (READY)` 인지, 로그 터미널에 `hello_ack` 수신 로그 확인
5. **기능별 확인:** 변경한 영역(자동 보고/이벤트, SMS, 사진 요청, 질의응답)의 UI 동작과 로그 문구 확인
6. **Logcat 필터:** `tag:EdgeWebSocketClient`, `tag:SmsDispatcher`, `tag:CameraHelper` 등으로 확인

---

## Known Limitations
- No CI/CD workflow (no `.github/workflows/`)
- No ktlint/detekt/static analysis configured
- No Hilt/Koin DI; ViewModel instantiated via `by viewModels()`
- Single-module app (`:app` only)
- `MainViewModel` and `MainScreen` are too large for maintainability
- 서버 측 `sms_v1` / `photo_v1` 미구현: Android는 선행 구현 상태이며 E2E 연동은 서버 승인 후 가능
