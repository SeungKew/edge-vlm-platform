# ConnectVLM - Agent Instructions

## Project Overview
Android app (Kotlin + Jetpack Compose) that connects to a VLM (Vision Language Model) endpoint and an IoT Edge WebSocket server. Captures camera images, runs VLM inference, and sends reports/events to server. Supports auto periodic reports, multi-rule event detection, SMS alerts, and server-initiated queries.

**Package:** `com.example.connectvlm`  
**Min SDK:** 24 | **Target SDK:** 37 | **Compile SDK:** 37  
**Kotlin:** 2.2.10 | **AGP:** 9.4.1 | **Compose BOM:** 2026.02.01

---

## Key Architecture

### Core Components
| File | Responsibility |
|------|----------------|
| `MainViewModel.kt` | Single massive ViewModel (~879 lines) holding all state, business logic, WebSocket lifecycle, timers, VLM calls |
| `MainScreen.kt` | Single large Compose screen (~1050 lines) with all UI cards, dialogs, log terminal |
| `EdgeWebSocketClient.kt` | WebSocket protocol: hello handshake, heartbeat, ack/pending queue, query handling, report/event send |
| `LlmApiClient.kt` | HTTP client for OpenAI-compatible `/v1/chat/completions`; auto-retries `localhost` → `10.0.2.2` for emulator |
| `CameraHelper.kt` | Camera2 API silent rear-camera capture (1920x1080 max), rotation correction |
| `PendingQueue.kt` | File-backed JSON queue for offline message persistence |
| `SmsHelper.kt` | SMS sending via `SmsManager` |

### Protocol (WebSocket)
- **Envelope:** `protocol_version`, `type`, `message_id`, `device_id`, `timestamp`, `request_id`, `payload`
- **Types:** `hello`/`hello_ack`, `query` (server→device), `ack`, `query_result`, `report`, `event`, `status`, `error`
- **Heartbeat:** Battery + camera/VLM status every N seconds (server configures interval via `hello_ack`)
- **Pending Queue:** `report`/`event` enqueued locally; flushed on `hello_ack`; `ack` from server drops by `message_id`

### Data Flow
1. **Manual Query:** User enters prompt + optional image → `sendQuery()` → `LlmApiClient` → VLM → `sendReport()` to server
2. **Auto Report:** Timer → camera capture → VLM with `reportPromptText` → `sendReport()`
3. **Auto Event:** Timer → camera capture → VLM per enabled rule (prompt = `conditionPrompt`) → if response contains "[yes]" → `sendEvent()` + optional SMS
4. **Server Query:** `query` received → ACK immediately → camera capture → VLM → `query_result` success/error

---

## Developer Commands

```bash
# Build debug APK
./gradlew assembleDebug

# Run unit tests (host JVM)
./gradlew testDebugUnitTest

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
- Only template tests exist (`ExampleUnitTest`, `ExampleInstrumentedTest`). No real test coverage.
- Instrumented tests require a physical device or emulator with camera + SMS permissions.
- No test fixtures, mocks, or integration test infrastructure.

---

## Important Constraints & Gotchas

1. **Single ViewModel God Class** — All state and logic in `MainViewModel`. Adding features means modifying this 879-line file. Consider extracting use cases if expanding.

2. **Emulator Localhost Mapping** — `LlmApiClient` automatically retries `localhost` → `10.0.2.2` for emulator. For physical device, use actual LAN IP.

3. **Camera Permission** — Required for all capture flows. App requests at runtime; auto-timers skip silently if permission missing (updates status text only).

4. **SMS Permission** — Required for event SMS alerts. Separate runtime request via `smsPermissionLauncher` in UI.

5. **Cleartext Traffic** — `android:usesCleartextTraffic="true"` in manifest for HTTP VLM endpoints (e.g., local llama.cpp server).

6. **WebSocket URL Construction** — `EdgeWebSocketClient` normalizes server URL to `wss://host/ws/v1/devices/{deviceId}`. Ensure server matches this path pattern.

7. **Pending Queue Persistence** — Survives app restarts. Messages sent on next `hello_ack`. Clear via `PendingQueue.clear()` if needed.

8. **VLM Image Scaling** — `getVlmInputBitmap()` downscales to max 1024px dimension before base64 encode (JPEG 85%).

9. **Kotlin Code Style** — Enforced as `official` via `gradle.properties`. Run `./gradlew ktlintCheck` if ktlint added (not currently configured).

10. **No Dependency Injection** — All dependencies created directly in ViewModel. Testing requires manual mocking or refactoring.

---

## Common Tasks

### Add a New Event Rule Type
1. Add default `EventRule` to `eventRules` initializer in `MainViewModel`
2. Or use UI: "규칙 추가" dialog → persists to SharedPreferences as JSON

### Change VLM Endpoint/Model
- UI: Settings dialog (gear icon) → updates `endpointUrl` / `modelName` → persisted
- Default: `http://localhost:8000/v1` + `Qwen2-VL-2B` (expects OpenAI-compatible API)

### Debug WebSocket Protocol
- Real-time log terminal in UI (green text on dark background)
- `wsLogs` holds last 150 entries; "로그 지우기" clears

### Enable Auto Features
- **Auto Report:** Toggle + interval (1/5/10/30 min) + non-empty prompt
- **Auto Event:** Toggle + interval + at least one enabled rule with non-empty `conditionPrompt`
- **SMS Alerts:** Toggle + phone number + `SEND_SMS` permission

---

## File Reference Quick Links

| Area | Files |
|------|-------|
| Build config | `build.gradle.kts`, `app/build.gradle.kts`, `gradle/libs.versions.toml` |
| Manifest/Permissions | `app/src/main/AndroidManifest.xml` |
| Entry point | `MainActivity.kt` |
| ViewModel (all logic) | `MainViewModel.kt` |
| UI (all screens) | `MainScreen.kt` |
| WebSocket protocol | `data/EdgeWebSocketClient.kt` |
| VLM HTTP client | `data/LlmApiClient.kt` |
| Camera capture | `data/CameraHelper.kt` |
| Offline queue | `data/PendingQueue.kt` |
| SMS | `data/SmsHelper.kt` |
| Theme | `ui/theme/{Theme,Color,Type}.kt` |

---

## Known Limitations
- No CI/CD workflow (no `.github/workflows/`)
- No ktlint/detekt/static analysis configured
- No Hilt/Koin DI; ViewModel instantiated via `by viewModels()`
- Single-module app (`:app` only)
- `MainViewModel` and `MainScreen` are too large for maintainability