# Edge VLM WebSocket 통신 프로토콜 명세서

- 문서 ID: EDGE-VLM-WS-001
- 버전: 1.0.0 (MVP)
- 작성일: 2026-10-14
- 상태: MVP 구현 기준안
- 대상: Android(Kotlin) 엣지 앱, FastAPI(Python) 서버, 웹 사용자 인터페이스

## 1. 목적 및 범위

2026-10-31 E-23 확장: [현장 사진 프로토콜 v1.0](edge_vlm_photo_protocol_v1.0.md)의
`photo_v1` 양방향 협상에 성공한 연결은 `photo_capture`/`photo_result`와 관련request_id/수락ACK를
지원한다. 장치 상세 버튼으로 요청하고 단말의 로컬 체크박스가 허용한 단일JPEG에 한해
요청별 HTTPS PUT 전송·5분 임시 보존·관리자 GET을 허용한다. 이는 아래 WS전용/이미지금지
조항의 제한적 예외다. WS는 여전히JSON 텍스트/64KiB이며 사진/base64를 넣지 않는다.
권한 상태는 서버로 통지하지 않고 요청 시OFF를 거절한다. 기존query/report/event/SMS는 유지한다.

2026-10-31 E-20 확장: SMS 기능은 별도 [SMS 발송 프로토콜 v1.0](edge_vlm_sms_protocol_v1.0.md)의
`sms_v1` 양방향 협상에 성공한 연결에만 적용한다. SMS에 한해 신규 sms_send/sms_result,
관련 request_id, 수신번호·본문 전송 및 결과 저장 ACK/재전송 예외를 허용한다.
기존 query/report/event의 계약은 유지한다. SMS 상태·복구 의미는 해당 확장 명세를 따른다.

Android 스마트폰이 카메라 영상 프레임을 로컬 VLM으로 분석하고, 분석 결과 텍스트를 중앙 FastAPI 서버에 전송한다. 서버는 사용자 요청에 따라 특정 장치에 실시간 질의를 보내고 해당 장치의 분석 응답을 수신한다.

**통신 원칙**

1. **장치 ↔ 서버:** 단일 지속 WebSocket 연결(`wss://`)에서 모든 장치 메시지를 주고받는다.
2. **브라우저 ↔ 서버:** HTTPS REST API로 장치 상태 조회, 보고서 조회 및 질의를 수행한다. 서버는 REST 질의 요청을 WebSocket 명령으로 변환한다.
3. **영상은 전송하지 않는다.** WebSocket Payload는 UTF-8 JSON 텍스트만 허용한다.
4. **서버는 단일 FastAPI/Uvicorn 프로세스**, 저장소는 SQLite를 MVP 기준으로 한다. 별도의 MQTT/Redis/Broker는 사용하지 않는다.
5. 스마트폰이 먼저 서버에 아웃바운드 WebSocket 연결을 생성한다. 서버는 휴대전화의 직접 접속 가능한 IP를 요구하지 않는다.
6. 본 문서는 **통신 계약**을 정의한다. VLM 모델 선택, 화면 디자인, 프레임 획득 주기 및 이벤트 판별 알고리즘은 별도 요구사항으로 관리한다.

## 2. 논리 구성

```text
Browser ──HTTPS REST──> FastAPI ──WSS (JSON)──> Android Phone
                          │                       │
                       SQLite               CameraX + VLM
```

서버는 단일 프로세스 메모리에 `device_id -> active WebSocket`을 관리한다. 한 장치에 하나의 활성 연결을 허용한다.

## 3. 주소, 버전 및 인증

### 3.1 엔드포인트

| 용도 | 방식 | 경로 |
|---|---|---|
| 장치 연결 | WebSocket | `/ws/v1/devices/{device_id}` |
| 장치 목록/상태 | GET | `/api/v1/devices` |
| 분석 보고 조회 | GET | `/api/v1/reports?device_id={device_id}&limit=50` |
| 사용자 질의 | POST | `/api/v1/devices/{device_id}/queries` |
| 사용자 질의 결과 조회 | GET | `/api/v1/queries/{request_id}` |
| 헬스체크 | GET | `/health` |

예: `wss://edge.example.com/ws/v1/devices/phone001`

로컬 개발에 한해 `ws://127.0.0.1:8000` / `http://127.0.0.1:8000` 허용. 실기기 테스트 시 서버의 LAN IP 또는 DNS 주소를 이용한다.

### 3.2 장치 인증(MVP)

- 서버는 장치별 고유 랜덤 토큰을 사전 발급하고, 서버에는 **토큰 원문이 아닌 검증 가능한 해시**를 저장한다.
- Android 앱은 WebSocket HTTP Upgrade 요청에 `Authorization: Bearer <device_token>` 헤더를 첨부한다.
- 서버는 토큰과 URL의 `device_id` 소유권을 검증한 뒤 연결을 수락한다. 실패 시 WebSocket Upgrade를 거절한다(HTTP 401 또는 403).
- 장치 토큰과 브라우저 사용자 인증은 분리한다. REST API는 별도 사용자 로그인/인증 정책을 따른다. 개발용 인증 생략 플래그를 두더라도 **기본값은 비활성**으로 설정한다.
- 토큰을 URL 쿼리스트링에 싣지 않는다. 로그에는 Authorization 헤더 및 민감 정보가 노출되지 않도록 한다.

### 3.3 버전 관리

- 경로의 `/v1/`은 메이저 프로토콜 버전이다. JSON `protocol_version`은 `"1.0"`으로 고정한다.
- 알 수 없는 필드는 무시하여 향후 선택 필드를 추가할 수 있게 한다. 필수 필드 누락, 필수 필드의 타입 오류, 지원하지 않는 버전은 오류로 처리한다.

## 4. 공통 메시지 봉투(Envelope)

모든 **애플리케이션 메시지**는 WebSocket Text Frame에 실린 단일 UTF-8 JSON Object이다. 이진 프레임은 지원하지 않는다. WebSocket Ping/Pong은 프로토콜의 제어 프레임으로 JSON 봉투를 사용하지 않는다.

```json
{
  "protocol_version": "1.0",
  "type": "report",
  "message_id": "d6a2caaa-1774-4e14-b61c-6d5f78a0ea44",
  "device_id": "phone001",
  "timestamp": "2026-10-14T08:00:00+09:00",
  "request_id": null,
  "payload": {}
}
```

| 필드 | 유형 | 필수 | 규칙 |
|---|---|---|---|
| `protocol_version` | string | Y | 정확히 `1.0` |
| `type` | string | Y | §5 정의 메시지 종류 중 하나 |
| `message_id` | string | Y | UUID v4. **전송을 재시도할 때도 원래 ID 유지** |
| `device_id` | string | Y | URL에 포함된 device_id와 일치. 형식 `^[A-Za-z0-9_-]{1,64}$` |
| `timestamp` | string | Y | ISO 8601/RFC 3339, 타임존 포함; UTC 권장 |
| `request_id` | string/null | Y | 질의 관련 메시지는 UUID v4; 나머지는 `null` |
| `payload` | object | Y | 타입별 데이터; 빈 객체 허용 여부는 개별 타입 참조 |

최대 JSON 메시지 크기는 **64 KiB (UTF-8 인코딩 바이트 기준)**. 초과하면 연결 종료 코드 **1009**(Message Too Big)를 사용할 수 있다. 민감한 영상 원본, 사진, 개인식별정보, 토큰은 `payload`에 넣지 않는다.

서버 수신 시점 `received_at`은 서버가 DB에 별도 기록하며, 단말 `timestamp`를 무조건 신뢰하지 않는다.

## 5. 메시지 타입

| 타입 | 방향 | 용도 | `request_id` |
|---|---|---|---|
| `hello` | 장치 → 서버 | 연결 후 장치 기능/앱 버전 알림 | null |
| `hello_ack` | 서버 → 장치 | 등록/핸드셰이크 승인 | null |
| `report` | 장치 → 서버 | 주기적 VLM 분석 텍스트 | null |
| `event` | 장치 → 서버 | 이벤트 발생 알림 | null |
| `ack` | 양방향 | 메시지 처리/접수 확인 | 원 메시지 값 또는 null |
| `query` | 서버 → 장치 | 사용자 실시간 질의 명령 | UUID |
| `query_result` | 장치 → 서버 | VLM 분석 결과/실패 | 동일 UUID |
| `status` | 장치 → 서버 | 기기/추론기 상태 보고 | null |
| `error` | 양방향 | 유효성/처리 오류 알림 | 관련 시 UUID, 아니면 null |

### 5.1 초기 핸드셰이크: `hello`, `hello_ack`

WebSocket이 연결되면 장치는 **5초 내** `hello`를 전송하고, 서버가 `hello_ack`를 보낼 때까지 `report`, `event`, `query_result`를 전송하지 않는다.

장치 → 서버:

```json
{
  "protocol_version":"1.0", "type":"hello",
  "message_id":"d90c077a-0c50-4f2e-8228-2eec3527b58c",
  "device_id":"phone001", "timestamp":"2026-10-14T00:00:00Z",
  "request_id":null,
  "payload":{"app_version":"0.1.0","capabilities":["report","event","query"],"vlm_model":"local-vlm"}
}
```

서버 → 장치:

```json
{
  "protocol_version":"1.0", "type":"hello_ack",
  "message_id":"e6d2fa67-ed58-484a-b6e6-96ca128f7e0e",
  "device_id":"phone001", "timestamp":"2026-10-14T00:00:01Z",
  "request_id":null,
  "payload":{"heartbeat_interval_sec":30,"query_timeout_sec":60,"max_message_bytes":65536}
}
```

핸드셰이크 실패 또는 제한 시간 초과 시 서버는 연결을 종료한다(정책 위반 1008 사용 가능).

### 5.2 주기적 보고: `report`

```json
{
  "protocol_version":"1.0", "type":"report",
  "message_id":"47026c5a-ef74-4d6f-9021-6722d3bde83b",
  "device_id":"phone001", "timestamp":"2026-10-14T00:05:00Z",
  "request_id":null,
  "payload":{
    "text":"작업자 2명이 관찰되며 특이사항은 없습니다.",
    "analysis_kind":"periodic",
    "capture_timestamp":"2026-10-14T00:04:58Z",
    "inference_ms":1850
  }
}
```

`text`: 1~4000자 UTF-8 문자열. `analysis_kind`: MVP에서는 `periodic` 고정. `capture_timestamp`: 타임존 포함 일시. `inference_ms`: 0 이상의 정수. 서버는 `message_id`를 기준으로 중복 저장하지 않는다.

### 5.3 이벤트 알림: `event`

```json
{
  "protocol_version":"1.0", "type":"event",
  "message_id":"1ad52efa-603f-4051-98f2-fb7457d1f209",
  "device_id":"phone001", "timestamp":"2026-10-14T00:10:00Z",
  "request_id":null,
  "payload":{
    "event_code":"smoke_suspected",
    "severity":"warning",
    "text":"우측 설비 부근에서 연기로 의심되는 현상이 관찰됩니다.",
    "capture_timestamp":"2026-10-14T00:09:58Z"
  }
}
```

`event_code`: `^[a-z][a-z0-9_]{0,63}$`, `severity`: `info | warning | critical`, `text`: 1~4000자. VLM 탐지 결과는 **판단/추정**이며 안전 확정 판정으로 간주하지 않는다. 확률처럼 보이는 신뢰도 수치는 검증 없이 생성하지 않는다.

### 5.4 서버 질의: `query`

```json
{
  "protocol_version":"1.0", "type":"query",
  "message_id":"c5bcf7b0-664f-4386-b3e5-6e12916b5c84",
  "device_id":"phone001", "timestamp":"2026-10-14T00:11:00Z",
  "request_id":"720753db-b0c2-4468-8a52-7800e21dcf3a",
  "payload":{
    "prompt":"현재 화면에 사람이 몇 명 있습니까?",
    "capture_mode":"fresh_frame",
    "timeout_sec":60,
    "expires_at":"2026-10-14T00:12:00Z"
  }
}
```

`prompt`: 1~2000자. MVP `capture_mode`는 `fresh_frame`만 지원. `timeout_sec`: 1~120, 기본 60. `expires_at`: 서버에서 계산한 만료시각. 장치는 만료되었거나 이미 처리한 `request_id`에 대하여 새 VLM 추론을 시작하지 않는다.

### 5.5 질의 결과: `query_result`

성공:

```json
{
  "protocol_version":"1.0", "type":"query_result",
  "message_id":"0b0c8e89-0a9e-43f9-b64b-ddbd24707d39",
  "device_id":"phone001", "timestamp":"2026-10-14T00:11:04Z",
  "request_id":"720753db-b0c2-4468-8a52-7800e21dcf3a",
  "payload":{
    "status":"success",
    "answer":"현재 화면에 작업자 2명이 있습니다.",
    "capture_timestamp":"2026-10-14T00:11:02Z",
    "inference_ms":1850
  }
}
```

실패:

```json
{
  "protocol_version":"1.0", "type":"query_result",
  "message_id":"6bb71e0b-9779-4cc9-88ce-3692b4473c70",
  "device_id":"phone001", "timestamp":"2026-10-14T00:11:02Z",
  "request_id":"720753db-b0c2-4468-8a52-7800e21dcf3a",
  "payload":{"status":"error","error_code":"CAMERA_UNAVAILABLE","error_message":"카메라 프레임을 취득할 수 없습니다."}
}
```

`status`: `success | error`. 성공 시 `answer`(1~4000자), `capture_timestamp`, `inference_ms` 필수. 실패 시 `error_code`, `error_message` 필수. 동일 `request_id`에는 **최종 결과 한 건**만 저장하며, 늦게 도착한 결과는 결과 상태를 덮어쓰지 않는다.

### 5.6 상태 보고: `status`

```json
{
  "protocol_version":"1.0", "type":"status",
  "message_id":"8a413aa6-5108-45d1-b269-79cb1165f73f",
  "device_id":"phone001", "timestamp":"2026-10-14T00:11:30Z",
  "request_id":null,
  "payload":{"battery_percent":85,"charging":true,"camera_state":"ready","vlm_state":"idle"}
}
```

`battery_percent`: 0~100 또는 null(정보 접근 불가), `charging`: boolean 또는 null, `camera_state`: `ready | unavailable`, `vlm_state`: `idle | busy | error`. 기본 전송 주기 30초. WebSocket Ping/Pong과 별개로 표시용 상태 메시지다.

서버가 `hello_ack.payload.heartbeat_interval_sec`로 상태 전송 주기를 안내하면 장치는 해당 양의 정수(초)를 사용한다(E-08). 설정이 없을 때의 기본값은 30초이며, 현재 서버 설정은 `config.json`의 `server.heartbeat_interval_sec=60`이다. 변경값은 재접속 핸드셰이크에서 전달하며 연결 중 별도 갱신 메시지는 없다.

### 5.7 접수 확인: `ack`

`report` 및 `event`를 DB에 **성공적으로 커밋한 경우** 서버가 ACK를 전송한다. 질의(`query`)를 수신한 장치는 **5초 내** `ack`를 전송하되, 이는 **작업 수락**만 의미하고 추론 완료는 뜻하지 않는다.

```json
{
  "protocol_version":"1.0", "type":"ack",
  "message_id":"10bacba0-2a0d-4412-9028-17c92fe9373c",
  "device_id":"phone001", "timestamp":"2026-10-14T00:11:00Z",
  "request_id":"720753db-b0c2-4468-8a52-7800e21dcf3a",
  "payload":{"ack_message_id":"c5bcf7b0-664f-4386-b3e5-6e12916b5c84","status":"accepted"}
}
```

`ack_message_id`: 확인 대상 메시지의 `message_id`. `status`: `accepted | duplicate`. 서버는 `query_result`가 정상 처리되면 별도 ACK를 보내지 않는다(MVP). 장치가 재전송할 `report`/`event`는 서버 ACK가 올 때까지 로컬 큐에 유지한다.

### 5.8 오류: `error`

```json
{
  "protocol_version":"1.0", "type":"error",
  "message_id":"b4aef811-d34e-4551-a623-3c35ce7479bd",
  "device_id":"phone001", "timestamp":"2026-10-14T00:11:01Z",
  "request_id":null,
  "payload":{"error_code":"INVALID_PAYLOAD","error_message":"payload.text 필드가 누락되었습니다.","related_message_id":"47026c5a-ef74-4d6f-9021-6722d3bde83b"}
}
```

사용자에게 노출할 수 있는 안전한 메시지만 반환하며 스택트레이스, 토큰, 내부 경로를 반환하지 않는다.

## 6. 표준 오류 코드

| 코드 | 의미 | 기본 대응 |
|---|---|---|
| `INVALID_JSON` | JSON 파싱 오류 | 메시지 수정, 재전송 금지 |
| `INVALID_PAYLOAD` | 필수값/형식 오류 | 메시지 수정, 재전송 금지 |
| `UNSUPPORTED_VERSION` | 프로토콜 버전 불일치 | 앱/서버 버전 확인 |
| `DEVICE_BUSY` | 장치에서 추론 작업 실행 중 | 해당 질의 실패 처리 |
| `CAMERA_UNAVAILABLE` | 카메라 접근 불가 | 앱 상태 확인 |
| `VLM_FAILURE` | 모델 추론 실패 | 앱 로그 확인 |
| `QUERY_EXPIRED` | 질의 유효기간 경과 | 새 질의 생성 |
| `QUERY_TIMEOUT` | 지정 시간 내 응답 없음 | 서버가 실패 처리 |
| `DEVICE_OFFLINE` | 장치 연결 없음 | 사용자가 재시도 |
| `INTERNAL_ERROR` | 서버 내부 오류 | 서버 로그 확인 |

## 7. 연결 관리 및 재전송 정책

### 7.1 연결 상태

`DISCONNECTED → CONNECTING → CONNECTED(hello 대기) → READY → DISCONNECTED`

- 클라이언트가 끊어졌을 때 **지수 백오프 + 지터**로 재접속한다(예: 1, 2, 4, 8, 16, 30초 상한).
- 서버와 클라이언트는 WebSocket Ping/Pong을 이용해 연결 생존을 확인한다. 구현 기본값: 서버 Ping 20초, Pong 타임아웃 20초(서버 설정으로 변경 가능).
- 장치 연결이 끊어지면 서버는 즉시 `offline`으로 표시하고 진행 중인 질의는 `DEVICE_OFFLINE` 실패 처리한다.
- 동일 `device_id`로 인증된 신규 연결이 들어오면 이전 연결은 코드 **1008**로 종료한 뒤 신규 연결을 활성화한다.
- `hello`를 완료하지 않은 장치에 `query`를 전송하지 않는다.

### 7.2 전달 의미

- `report`, `event`는 **애플리케이션 수준 at-least-once**: ACK 미수신 시 로컬 큐에 보존하고 재접속 뒤 동일한 `message_id`로 다시 전송한다. 서버는 `(device_id, message_id)` 유니크 제약으로 중복 저장을 방지한다.
- 로컬 큐는 SQLite 등 영속 저장을 권장한다. MVP 제한 예: 최대 1000건 또는 10 MiB; 초과 시 오래된 `report`부터 삭제하고 **`event`는 우선 보존**한다. 보존 한계에 도달하면 유실을 로그로 기록한다.
- `query`는 **재연결 후 자동 재전송하지 않는다**. 끊긴 질의는 실패 처리하고 사용자가 다시 요청해야 한다.
- `query_result`는 같은 연결에서 한 번 전송한다. 서버와 장치 간 완료 ACK를 통한 재전송 보장은 MVP 범위에서 제외한다. 결과 저장 직전 연결이 끊길 수 있으므로 질의는 `DEVICE_OFFLINE` 또는 `QUERY_TIMEOUT`으로 종료될 수 있다.
- `status`는 최선형(best-effort) 전송이며 재전송하지 않는다.

### 7.3 동시 처리

- 한 장치는 동시에 **하나의 `query` 추론만** 수행한다(MVP).
- 장치가 이미 질의 추론 중이면 후속 질의를 `DEVICE_BUSY`가 포함된 `query_result(status=error)`로 즉시 종료한다.
- 주기 보고 추론과 질의 추론이 겹치면 **질의 우선**. 주기 보고는 생략하거나 다음 주기로 미룬다.
- 서버는 `request_id -> (device_id, future, deadline)`을 관리한다. 다수 장치 질의는 서로 독립적으로 처리한다.

## 8. 질의 상태와 REST API 계약

### 8.1 질의 상태

`pending → accepted → completed | failed | timed_out`

- POST 접수 시 `pending` 레코드를 DB에 생성한다.
- 장치의 `ack(query)`를 받으면 `accepted`.
- 성공 `query_result` 수신 시 `completed`, 오류 `query_result` 수신 시 `failed`.
- 60초 경과 시 `timed_out`, 연결 종료 시 `failed` + `DEVICE_OFFLINE`.
- 상태는 최종 단계에서 다시 변경하지 않는다.

### 8.2 사용자 질의 생성

`POST /api/v1/devices/phone001/queries`

```json
{"prompt":"현재 사람이 몇 명인가요?","timeout_sec":60}
```

응답: **HTTP 202 Accepted** (즉시 반환, VLM 답변을 기다리지 않음)

```json
{
  "request_id":"720753db-b0c2-4468-8a52-7800e21dcf3a",
  "device_id":"phone001",
  "status":"pending",
  "created_at":"2026-10-14T00:11:00Z"
}
```

장치가 오프라인이면 `409 Conflict` + `{"error_code":"DEVICE_OFFLINE","message":"장치가 오프라인입니다."}`. 인증 실패는 `401`, 접근 권한 없음은 `403`, 입력 오류는 `422`. 사용자는 반환받은 `request_id`로 결과를 조회한다.

### 8.3 질의 결과 조회

`GET /api/v1/queries/720753db-b0c2-4468-8a52-7800e21dcf3a`

```json
{
  "request_id":"720753db-b0c2-4468-8a52-7800e21dcf3a",
  "device_id":"phone001",
  "status":"completed",
  "answer":"현재 화면에 작업자 2명이 있습니다.",
  "error_code":null,
  "created_at":"2026-10-14T00:11:00Z",
  "completed_at":"2026-10-14T00:11:04Z"
}
```

브라우저는 MVP에서 **1초 간격 폴링**하고 최종 상태(`completed`, `failed`, `timed_out`)가 되면 중지한다. 장치 목록 및 보고 조회는 페이지/한도 등을 서버에서 검증한다.

## 9. 주요 시퀀스

### 9.1 등록 및 주기 보고

```text
Android              FastAPI              SQLite
   |-- WSS Upgrade ---->|                   |
   |<-- 101 Switch -----|                   |
   |-- hello ---------->|                   |
   |<-- hello_ack ------|                   |
   |-- report --------->|-- INSERT/COMMIT -->|
   |<-- ack ------------|                   |
   |-- status --------->|                   |
```

### 9.2 사용자 실시간 질의

```text
Browser               FastAPI                Android
   |-- POST /queries --->|                       |
   |<-- 202 request_id --|                       |
   |                      |---- WS query ------->|
   |                      |<--- WS ack ----------|
   |                      |         [Camera/VLM] |
   |                      |<--- WS query_result -|
   |-- GET /queries/{id}->|                       |
   |<-- completed/answer -|                       |
```

### 9.3 오프라인 및 타임아웃

- 질의 요청 직전 장치가 오프라인이면 REST `409 DEVICE_OFFLINE`.
- 명령 전송 후 연결이 끊어지면 질의 상태 `failed/DEVICE_OFFLINE`.
- 연결은 유지되나 60초 내 결과가 없으면 `timed_out/QUERY_TIMEOUT`.
- 모바일은 만료된 명령을 무시하며 늦은 응답으로 서버 최종 상태를 변경하지 않는다.

## 10. 데이터 저장 최소 요구사항

- `devices`: `device_id`(PK), `name`, `token_hash`, `last_seen_at`, `connection_state`, `app_version`.
- `messages`: `id`, `device_id`, `message_id`, `type`, `payload_json`, `device_timestamp`, `received_at`, **UNIQUE(device_id, message_id)**.
- `queries`: `request_id`(PK), `device_id`, `prompt`, `status`, `answer`, `error_code`, `created_at`, `completed_at`, `expires_at`.
- 장치 연결 정보(WebSocket 객체)는 DB에 저장하지 않고 단일 서버 프로세스 메모리에 보관한다.
- `connection_state`는 프로세스 재시작 후 초기값 `offline`으로 초기화한다.

## 11. 보안 및 운영 기준

1. 실제 LTE/5G/인터넷 운영은 **HTTPS/WSS 필수**(유효한 TLS 인증서 사용). 역방향 프록시 사용 가능.
2. 장치 토큰과 REST 사용자 인증을 분리하고, 모든 장치 접근을 장치별/사용자별 인가로 검증한다.
3. 서버는 길이/타입/정규식/범위를 검증하고 메시지 크기와 질의 호출 빈도에 제한을 둔다.
4. 로그에는 영상, 사용자 토큰, 인증 헤더 및 민감한 원본 프롬프트를 기본적으로 남기지 않는다.
5. 웹브라우저의 REST API에는 사용자 인증 및 CSRF/세션 정책을 적용한다(선택한 인증 방식에 맞춤).
6. SQLite와 서버 상태는 단일 프로세스 기준이다. 워커 여러 개로 확장하려면 공유 연결 상태 및 작업 큐 설계를 별도로 변경해야 한다.
7. 휴대전화에서 카메라를 계속 사용하려면 Android 권한/Foreground Service/화면 꺼짐 상태의 제약을 별도 검증해야 한다. WebSocket 연결만으로 백그라운드 카메라 사용이 보장되지는 않는다.

## 12. 구현 순서와 수락 시험

### 12.1 개발 순서

1. FastAPI 서버에 장치 인증 및 WebSocket 연결 관리자 구현.
2. Android 대신 **Python 가상 장치 클라이언트**로 `hello`, `report`, `event`, `query_result` 구현.
3. SQLite 저장 및 ACK/중복 제거 구현.
4. REST `POST /queries`, `GET /queries/{id}`, 장치 목록, 보고 조회 구현.
5. 웹 UI에서 장치 선택/질의/결과 폴링 구현.
6. 실제 Android Kotlin WebSocket 클라이언트 연결.
7. CameraX 및 로컬 VLM 연결, 실제 단말/모바일 네트워크 테스트.

### 12.2 필수 수락 시험

| ID | 시험 | 기대 결과 |
|---|---|---|
| P-01 | 정상 토큰으로 연결 후 `hello` | `hello_ack`, 장치 online |
| P-02 | 잘못된 장치 토큰 | Upgrade 거절, 연결 미등록 |
| P-03 | `report` 저장 후 ACK | DB 1건 및 `ack` 수신 |
| P-04 | 동일 `message_id`의 `report` 2회 | DB 1건, 두 번째 `ack.status=duplicate` |
| P-05 | `event` 발생 | 이벤트 저장 및 조회 가능 |
| P-06 | 브라우저 질의 발행 | 서버에서 해당 장치로 `query` 전송 |
| P-07 | 장치 `query_result` 정상 수신 | 질의 `completed`, 답변 조회 가능 |
| P-08 | 질의 중 카메라 실패 | `failed`, `CAMERA_UNAVAILABLE` |
| P-09 | 오프라인 장치에 질의 | HTTP 409 `DEVICE_OFFLINE` |
| P-10 | 질의 응답 지연 | 제한 시간 이후 `timed_out` |
| P-11 | 재접속 후 미확인 `report` 재전송 | 중복 없이 저장 및 ACK |
| P-12 | 64 KiB 초과 메시지 | 거절/1009, 서버 안정성 유지 |
| P-13 | 동일 device_id 이중 연결 | 기존 연결 종료, 신규 연결만 유지 |
| P-14 | 모델 busy 상태에서 추가 질의 | `DEVICE_BUSY` 최종 실패 |
| P-15 | 서버 재시작 | 기존 장치 offline 초기화, 자동 재접속 가능 |

## 13. MVP 비범위

- 영상 스트리밍/이미지 파일 전송, WebRTC, MQTT/Redis 등 별도 Broker
- 서버 다중 인스턴스/로드밸런싱/분산 큐
- 서버 기동 시 미완료 질의의 자동 이어받기(재시작 시 실패로 정리)
- FCM을 통한 앱 강제 기동, 백그라운드 카메라 우회
- 원격 모델 다운로드 및 OTA 업데이트
- 사내 SSO, 정교한 RBAC 및 장기 감사로그 정책(확장 단계에서 설계)

## 14. 구현 시 고정할 결정사항

- 장치 메시지 전송 수단은 **WebSocket 단일 연결**, 브라우저는 **REST**.
- 질문은 **비동기 202 + GET 폴링**, 서버 HTTP 요청을 VLM 완료 시까지 열어두지 않음.
- 메시지는 `protocol_version/type/message_id/device_id/timestamp/request_id/payload` 공통 포맷.
- `report`/`event`만 저장 ACK 및 재전송, `query`는 재접속 뒤 자동 재수행하지 않음.
- **단일 프로세스** FastAPI/Uvicorn + SQLite, 장치별 **활성 WebSocket 하나**.
- **WSS/TLS + 장치 토큰**이 기본 운영 정책.

---

### 개발 에이전트 지시용 한 줄

> 이 문서를 단일 진실 공급원(source of truth)으로 사용하여 FastAPI 서버, Python 가상 장치, Kotlin Android 앱을 구현하고, 메시지 형식과 오류 코드 및 시퀀스는 임의 변경하지 말 것. Android VLM을 붙이기 전에 수락 시험 P-01~P-15를 자동화할 것.
