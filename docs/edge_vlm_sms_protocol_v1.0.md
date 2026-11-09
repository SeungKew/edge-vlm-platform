# Edge VLM SMS 발송 프로토콜 — Android 개발 공유용

- 문서 ID: EDGE-VLM-SMS-001
- 문서 버전: 1.0.0 / 확장 식별자: `sms_v1`
- 작성일: 2026-10-31
- 상태: **E-20 채택. Android 개발 완료(사용자 확인) → 서버 SMS/Agent 도구 구현 → 외부 연동 인수 대기**
- 서버 지원 상태: `sms_v1`, `send_sms`, `get_sms_status` 및 감시 Job의 조건부 SMS 액션 지원. 실제 Android/SIM 연동은 미검증.
- 관련 결정: E-20, E-26(서버 감시 연계, wire 변경 없음). 기존 계약: `edge_vlm_websocket_protocol_v1.0.md`
- 관련 요구사항: SRV-001/002/004/005/006, WEB-003, NFR-002/007의 확장.
  SMS는 신규 기능이며 기존 P-01~P-15는 계속 만족해야 한다.

이 파일은 Android 개발자에게 단독으로 전달할 수 있도록 SMS에 필요한 공통 규칙을
포함한다. 기존 report/event/query 규칙은 변경하지 않는다. SMS에 한해 아래 선택 확장이
양쪽에서 협상된 경우 새 타입·request_id·결과 ACK/재전송·수신번호 전송 예외를 적용한다.
원래 v1.0 명세 본문은 이 문서 작성으로 변경되지 않는다.

## 1. 역할과 구현 순서

서버가 조건을 판정하고 스마트폰에 SMS 발송 명령을 보낸다. 스마트폰은 명령을 영속
저장한 뒤 지정 SIM으로 발송하고 결과를 서버에 반환한다. 조건 판정/Agent/감시 예약은
서버 책임이며 Android에서 재구현하지 않는다.

1. Android 개발자는 이 계약에 따라 SMS 기능·영속 중복 방지·결과 큐를 먼저 구현한다.
2. SMS 확장을 승인하고 명령/결과 ACK를 교환하는 테스트 서버로 Android를 검증한다.
3. 서버 개발자는 같은 계약으로 서버 SMS 원장·WS 처리·후속 Agent/감시 연계를 구현한다.
4. 실제 서버↔Android↔SIM/통신망 인수를 진행한다. 양쪽 구현 완료와 인수 통과를 구분한다.

서버 변경 배포·재시작 후 `sms_v1`을 광고한 장치에 확장을 승인한다. 재접속의
hello_ack.enabled_extensions를 확인해야 한다. 변경 전 서버 또는 확장 미승인 연결에서는
기존 기능만 동작한다. 서버 구현과 실제 SMS E2E 인수 완료를 구분한다.

관찰 장치와 SMS 발송 장치는 달라도 된다. `device_id`는 SMS를 실제 발송할 스마트폰을
뜻한다. 수신번호는 별도 `payload.to`다. 발신 SIM은 Android 설정으로 고정하며 명령에
발신번호/SIM을 지정하는 필드는 없다. 선택 불가 시 임의 SIM으로 대체하지 않는다.

## 2. 연결·인증·공통 envelope

- 기존 단일 지속 연결 `wss://{host}/ws/v1/devices/{device_id}` 사용. SMS용 연결은 추가하지 않는다.
- WS Upgrade에 `Authorization: Bearer <device_token>` 사용. URL에 토큰을 넣지 않는다.
- 실기기 네트워크는 WSS 사용. `ws://`는 localhost 개발에만 사용한다.
- JSON Object 하나를 Text Frame으로 전달. UTF-8 최대65536바이트. 바이너리/이미지/첨부 금지.
- 알 수 없는 필드는 무시하고 필수 누락/잘못된 타입은 거절한다. 문자열을 숫자/불리언으로 변환하지 않는다.
- 동일 device_id의 신규 연결이 성립하면 기존 연결 종료 정책을 유지한다.

| envelope 필드 | 필수 규칙 |
|---|---|
| protocol_version | 문자열 `"1.0"` 고정. SMS 문서 버전과 구분 |
| type | hello / hello_ack / ack / error 및 신규 sms_send / sms_result |
| message_id | UUIDv4. 같은 메시지 재전송에는 같은 ID 사용 |
| device_id | `^[A-Za-z0-9_-]{1,64}$`, URL 및 인증 장치와 일치 |
| timestamp | 타임존 있는 RFC3339 문자열. UTC 권장 |
| request_id | SMS 명령/결과/관련 ack·error는 동일 논리 발송의 UUIDv4. hello/hello_ack는 null |
| payload | JSON Object |

## 3. 기능 협상

연결 후5초 내 기존 hello를 보낸다. Android는 SMS 계약과 영속 중복 방지를 구현한
경우 capabilities에 `sms_v1`을 추가한다. 다음 두 예시는 **payload만** 표시한다.

장치 → 서버 hello.payload:

```json
{"app_version":"1.0.0","capabilities":["report","event","query","sms_v1"],"vlm_model":"local-vlm"}
```

서버 → 장치 hello_ack.payload:

```json
{"heartbeat_interval_sec":60,"query_timeout_sec":60,"max_message_bytes":65536,"enabled_extensions":["sms_v1"]}
```

장치 광고와 서버 승인이 **둘 다** 있어야 이번 연결에서 SMS를 사용할 수 있다.
enabled_extensions 누락/빈 배열/미포함은 미지원 또는 미승인이다. 재접속마다 다시 협상한다.
hello_ack 전에는 SMS 명령·결과를 전송하지 않는다. 미승인 연결에는 저장된 SMS 결과도
보내지 않고 영속 보관한다. SMS 미승인은 기존 report/event/query 지원에 영향을 주지 않는다.
capability는 현재 권한/SIM/통신망 정상 여부를 보장하지 않는다.

## 4. 발송 명령 sms_send (서버 → Android)

```json
{
  "protocol_version":"1.0",
  "type":"sms_send",
  "message_id":"a128e142-8d42-4c17-b522-eec2533bfe31",
  "device_id":"phone001",
  "timestamp":"2026-10-31T01:00:00Z",
  "request_id":"b551f282-3c4a-45f5-a88a-85104fc14a81",
  "payload":{
    "to":"+821023773999",
    "text":"[현장눈] 1번 현장: 연기로 의심되는 현상이 관찰되었습니다. 관찰 10:00 KST. 현장 확인이 필요합니다.",
    "expires_at":"2026-10-31T01:01:00Z"
  }
}
```

| payload 필드 | 필수 | 규칙 |
|---|---|---|
| to | Y | 단일 번호. E.164 형태 `^\+[1-9][0-9]{1,14}$`. 공백/하이픈/번호 목록 불허 |
| text | Y | Unicode 코드포인트 기준1~500자. 공백만인 본문 금지. 자동 절단 금지 |
| expires_at | Y | 타임존 있는 RFC3339. timestamp보다 이후이고 차이는 최대120초. 서버 기본60초 |

서버는 즉시/감시 SMS 전송 시 본문 앞에 `[AI 현장눈 알림] `을 붙인다.
이미 같은 태그로 시작하면 중복 추가하지 않는다. 위 500자 제한은 태그 포함이며,
초과하면 본문을 자르지 않고 전송을 거절한다. 저장된 사용자 본문은 보존한다.

서버가 한국 번호임을 확인한 `010-2377-3999`는 `+821023773999`로 정규화한다.
Android는 수신번호/본문을 재해석하거나 변경하지 않는다. UTF-16 코드 유닛 수와
Unicode 코드포인트 수를 혼동하지 않는다. 빈 문자열·형식 오류는 INVALID_PAYLOAD다.

expires_at은 **발송 시작 기한**이다. 수신 시 및 SMS 기능 호출 직전에 검사하고,
현재 시각이 expires_at 이상이면 발송하지 않는다. 시계가 신뢰 불가하면 안전한 미발송
실패로 처리한다. 시각 동기화 확인 방법은 Android 구현 시 기록하고 인수 때 검증한다.

한 요청은 한 수신자 대상이다. 긴 본문이 여러 SMS 부분으로 나뉘면 한 논리 요청으로
묶고 모든 부분의 결과를 집계한다. MMS 전환·자동 절단·실패 부분 재발송은 하지 않는다.

## 5. 수락 ACK (Android → 서버)

Android는 형식/기한/정책/권한/SIM/저장 여유를 확인하고 명령을 영속 저장한 뒤,
수신 후5초 내 다음 ACK를 보낸다. ACK는 발송 성공이 아니다.

```json
{
  "protocol_version":"1.0","type":"ack",
  "message_id":"c612b059-e1e0-4147-a6f9-c52b37e2e079",
  "device_id":"phone001","timestamp":"2026-10-31T01:00:01Z",
  "request_id":"b551f282-3c4a-45f5-a88a-85104fc14a81",
  "payload":{"ack_message_id":"a128e142-8d42-4c17-b522-eec2533bfe31","status":"accepted"}
}
```

- 영속 저장 전에 accepted ACK를 보내지 않는다.
- 동일 request_id·동일 명령의 재수신은 status=duplicate ACK, SMS 재발송 금지.
  저장된 결과가 있으면 같은 결과 message_id로 결과도 재전송한다.
- 같은 request_id에 다른 command message_id/번호/본문/기한은 INVALID_PAYLOAD error다.
- 유효한 명령의 권한/SIM/busy/만료 거절은 성공 ACK 대신 sms_result failed/expired로 보고한다.
  거절 결과도 영속 저장한다. 저장 자체가 불가능하면 미발송을 유지하고 INTERNAL_ERROR를
  반환한다. 결과를 안전하게 저장할 공간이 없는데 발송을 시작해서는 안 된다.

## 6. 발송 결과 sms_result (Android → 서버)

성공 예시:

```json
{
  "protocol_version":"1.0","type":"sms_result",
  "message_id":"d3d9bf89-cf37-4924-a64d-bb231cbdfd90",
  "device_id":"phone001","timestamp":"2026-10-31T01:00:04Z",
  "request_id":"b551f282-3c4a-45f5-a88a-85104fc14a81",
  "payload":{
    "command_message_id":"a128e142-8d42-4c17-b522-eec2533bfe31",
    "status":"sent",
    "processed_at":"2026-10-31T01:00:04Z"
  }
}
```

실패 예시:

```json
{
  "protocol_version":"1.0","type":"sms_result",
  "message_id":"e1ce1c19-7932-47f4-9dcb-efb39346f956",
  "device_id":"phone001","timestamp":"2026-10-31T01:00:02Z",
  "request_id":"b551f282-3c4a-45f5-a88a-85104fc14a81",
  "payload":{
    "command_message_id":"a128e142-8d42-4c17-b522-eec2533bfe31",
    "status":"failed",
    "processed_at":"2026-10-31T01:00:02Z",
    "error_code":"SMS_PERMISSION_DENIED",
    "error_message":"SMS 발송 권한이 없습니다."
  }
}
```

두 예시는 같은 명령의 **서로 다른 실행 시나리오**다. 한 실행에서 sent와 failed를 둘 다 보내지 않는다.

command_message_id, status, processed_at은 항상 필수다. status는 다음 값만 사용한다.
processed_at은 결과를 판단한 시각이며 타임존을 포함한다. sent 외에는 error_code와
error_message(1~200 코드포인트)가 필수다. 번호/본문/SIM 식별정보는 결과에 포함하지 않는다.

| status | 의미 |
|---|---|
| sent | 단말 발송 결과로 모든 부분의 성공 확인. 수신자 도착/열람 확인을 뜻하지 않음 |
| failed | 모든 부분이 미발송임을 확정할 수 있음 |
| expired | SMS 기능 호출 전 기한 초과, 미발송 |
| unknown | 호출 여부/결과 미확인, 일부 부분만 발송, 콜백 유실 등 |

| error_code | status | 용도 |
|---|---|---|
| SMS_PERMISSION_DENIED | failed | 권한 없음 |
| SMS_SIM_UNAVAILABLE | failed | 설정된 SIM 사용 불가/미선택 |
| SMS_POLICY_DENIED | failed | 수신번호/발송 정책 거절 |
| SMS_BUSY | failed | 장치당 동시 SMS1건 한도 초과 |
| SMS_SEND_FAILED | failed | 그 밖의 확실한 미발송. 시계 신뢰 불가 등은 안전한 메시지로 설명 |
| SMS_EXPIRED | expired | 발송 시작 기한 초과 |
| SMS_STATUS_UNKNOWN | unknown | 미확인/부분 발송 |

SMS 기능 호출이 반환됐다는 이유만으로 sent로 판단하지 않는다. 분할 중 일부 성공 또는
확정 실패와 미확정이 섞이면 unknown이다. 발송 재호출로 이를 해결하지 않는다.

## 7. 결과 저장 ACK (서버 → Android)

```json
{
  "protocol_version":"1.0","type":"ack",
  "message_id":"f739f865-b567-4264-9908-fc9ecf6cfa61",
  "device_id":"phone001","timestamp":"2026-10-31T01:00:05Z",
  "request_id":"b551f282-3c4a-45f5-a88a-85104fc14a81",
  "payload":{"ack_message_id":"d3d9bf89-cf37-4924-a64d-bb231cbdfd90","status":"accepted"}
}
```

서버는 인증 장치 + request_id + command_message_id를 원장과 대조한 뒤 결과를
SQLite에 COMMIT하고 ACK한다. 중복 결과는 duplicate ACK한다. ACK는 현재 활성 연결에서
request_id와 ack_message_id가 모두 일치하는 경우에만 해당 결과의 재전송 대기를 해제한다.
중복 방지용 요청 기록까지 삭제하지 않는다.

수락 ACK보다 결과가 먼저 도착해도 서버는 처리한다. 미등록 요청/다른 장치/충돌 결과는
INVALID_PAYLOAD error다. 재접속한 동일 장치의 적법한 결과는 허용한다.

## 8. 재전송·복구·상태 규칙

서버 상태는 pending → accepted → sent / failed / expired / unknown이며 pending에서도
결과 상태로 진행할 수 있다. sent/failed/expired는 확정 상태로 변경하지 않는다.

1. **SMS 명령/실제 발송은 자동 재시도하지 않는다.** 연결 복구 때는 결과만 재전송한다.
2. 장치는 request_id 기준 명령과 결과를 영속 저장한다. SMS 기능 호출 직전에 executing을
   영속 기록하고 논리 요청당 발송 호출 최대1회를 지킨다. 분할은 한 번의 논리 발송으로 취급한다.
3. executing 상태에서 앱이 종료되면 재호출 없이 unknown으로 복구한다. 수락 후 미실행인
   요청도 앱 재시작 후 발송을 이어가지 않는다. 미실행 확실 시 failed/expired로 보고한다.
4. 서버는 명령 전송 시도 후5초 내 ACK가 없거나, 연결 단절/서버 재시작/전송 시점부터
   120초 내 확정 결과 없음이면 unknown으로 관리한다. failed라고 추정하지 않는다.
5. Android도 전송된 명령 timestamp부터120초까지 확정 결과가 없으면 unknown 결과를
   영속 생성한다. 이후 실제 확정 결과를 얻으면 새 message_id로 결과를 생성할 수 있다.
6. unknown은 미확정이다. 서버/장치 모두 검증된 늦은 결과로 sent/failed/expired에 도달할 수 있다.
   과거 unknown 재수신은 ACK만 하고 확정 상태를 되돌리지 않는다. 기존 query의 늦은 결과
   폐기 규칙을 SMS에는 적용하지 않는다. 동일 결과의 ID/내용은 재전송 중 변경하지 않는다.
7. 결과는 ACK 전까지 보관한다. 동일 연결에서 ACK가5초 없으면 같은 결과를 재전송한다.
   반복 대기는5→10→20→30초 상한으로 늘린다. 재접속하면 SMS 협상 후 대기 결과를 재전송한다.
   error는 ACK가 아니다. 영구 검증 오류 결과는 삭제/변조/무한 반복하지 않고 격리해 점검한다.
8. 결과 큐 포화 시 미ACK SMS 결과를 삭제하지 않고 새 발송을 거절한다. 기존 report/event의
   보존 정책과 충돌하지 않게 별도 보호한다. 중복 방지 기록은 최소30일, 미확정/미ACK는
   자동 삭제하지 않는다. 보존기간 이후 옛 명령도 expires_at 검사로 실행하지 않는다.
9. Android 앱 데이터 초기화/재설치는 중복 방지 기록을 잃는 작업이다. 서버/장치 모두
   옛 요청의 복구 발송을 시도하지 않는다. unknown 수동 재발송 전에는 중복 가능성을 안내한다.

서버 원장은 명령 전송 전에 영속 저장하며 재시작해도 결과 대조용으로 유지한다.
로컬 저장과 외부 SMS 발송은 하나의 원자적 트랜잭션이 아니므로 exactly-once 도착은 보장하지 않는다.

## 9. error 형식과 보안

```json
{
  "protocol_version":"1.0","type":"error",
  "message_id":"019db69a-60a1-4e56-af23-f18fabfce654",
  "device_id":"phone001","timestamp":"2026-10-31T01:00:01Z",
  "request_id":"b551f282-3c4a-45f5-a88a-85104fc14a81",
  "payload":{
    "error_code":"INVALID_PAYLOAD",
    "error_message":"payload.to 형식이 올바르지 않습니다.",
    "related_message_id":"a128e142-8d42-4c17-b522-eec2533bfe31"
  }
}
```

JSON 파싱 오류는 INVALID_JSON, envelope/필드 오류는 INVALID_PAYLOAD, 지원하지 않는
protocol_version은 UNSUPPORTED_VERSION을 사용한다. 요청 ID를 해석할 수 없으면
error.request_id는 null이다. 크기 초과는 기존1009 정책을 따른다. 미협상 SMS는
INVALID_PAYLOAD로 거절하고 발송하지 않는다. SMS 전용 코드는 sms_result에서만 사용한다.

번호와 본문 전송은 SMS 처리 목적의 제한적 예외다. 원문 WS 프레임/전화번호/본문/토큰/
인증 헤더를 로그에 남기지 않는다. 오류 메시지에 원문 번호·본문·스택트레이스를 넣지 않는다.
서버가 사용자 권한·수신번호 허용·발송 빈도/비용 한도를 검사하고 Android도 설정된 정책을
준수한다. 관찰 텍스트/모델 응답을 발송 권한으로 취급하지 않는다.

SMS는 VLM query와 별도 동시 작업이다. 장치당 SMS1건을 처리하며 report/event/status 및
WS 수신을 막지 않는다. 실제 권한 설정·SIM 선택·백그라운드 동작·플랫폼 배포 제약은
외부 Android 개발자가 대상 환경에서 검증하고 결과를 인계한다. 이 문서는 SDK 구현법을 지정하지 않는다.

## 10. 정상 시퀀스

```text
Server                         Android                    SMS 기능
  |<-------- hello sms_v1 --------|
  |--------- hello_ack 승인 ----->|
  | [명령 원장 COMMIT]             |
  |--------- sms_send ----------->|
  |                              | [명령 영속 저장]
  |<-------- ack accepted --------|
  |                              | [executing 영속 기록·기한 재검사]
  |                              |--------- 발송 ----------->|
  |                              |<-------- 결과 ------------|
  |                              | [결과 영속 저장]
  |<-------- sms_result ----------|
  | [결과 COMMIT]                 |
  |--------- ack accepted ------->| [결과 재전송 대기 해제]
```

## 11. 인수 시험과 Android 인계 항목

| ID | 시험 | 기대 결과 |
|---|---|---|
| SMS-P-01 | 구형/신형 서버·장치 조합, 재접속, hello 전 메시지 | 승인된 연결에서만 SMS 동작 |
| SMS-P-02 | 번호/본문/UUID/시각/크기·타입 오류 | 미발송, 규정 오류 반환 |
| SMS-P-03 | 정상 발송 및 수락/결과 ACK | 영속 저장 순서 준수, 실제 결과와 상태 일치 |
| SMS-P-04 | 중복 명령·충돌 내용·다른 장치 결과 | 발송1회, 충돌/위조 거절 |
| SMS-P-05 | ACK 유실·결과 선도착·단절·서버 재시작 | unknown 또는 실제 결과, 자동 재발송 없음 |
| SMS-P-06 | 앱 수락/실행 전후 강제 종료 | 재실행 시 중복 발송 없음 |
| SMS-P-07 | 만료·시계 오류·옛 명령 | 발송 시작 차단 |
| SMS-P-08 | 권한/SIM/정책/busy·전체 실패/부분 발송 | failed와 unknown 정확히 구분 |
| SMS-P-09 | 결과 ACK 유실·큐 포화·늦은 결과·역순 수신 | 결과 보존, 확정 상태 역행 없음 |
| SMS-P-10 | 감시 같은 발생/Agent 재시도·권한·본문 주입 | 후속 서버 시험에서 중복/무단 발송 차단 |
| SMS-P-11 | 실제 SIM 단일/분할·통신망 장애·화면 꺼짐 | 외부 Android 실제 발송 인수 기록 |
| SMS-P-12 | 기존 P-01~15 및 텍스트 전용·로그 점검 | 기존 기능 회귀 없음, 민감 원문 미노출 |

Android 인계 시 앱 버전/OS·기종/발송 SIM 선택 방식/권한 안내/시계 확인 방식/분할 결과 집계/
영속 저장·중복 방지/시험별 PASS·FAIL·NOT RUN 및 재현 절차를 제공한다. 미지원 환경과
알려진 한계도 기록한다. 실제 전화번호·본문·토큰은 공유 로그에서 제거한다.

서버 구현 뒤 wire/인증/영속 저장·복구 집중 시험과 전체 Python 회귀를 수행한다.
서버 집중/회귀 및 합성 장치 검증 결과는 저장소 PROGRESS.md의 E-20 구현 기록을 따른다.
실제 Android/SIM·통신망·단말 강제종료 시험은 **NOT RUN**이며 서버 합성 시험과 구분한다.
