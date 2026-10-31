# 스마트폰 SMS 발송 WebSocket 확장 제안

- 작성일: 2026-10-31
- 상태: **초기 제안 기록**. E-20은 사용자 서버 구현 요청으로 채택됐으며 아래 공유본이 개발 기준이다.
- 기준: [WebSocket v1.0 명세](edge_vlm_websocket_protocol_v1.0.md)
- 관련: P-01/02/05/11/12/13/15, SRV-001/002/004/005/006, WEB-003,
  NFR-002/007. SMS 자체는 신규 요구사항이며 기존 요구사항의 구현 완료를 뜻하지 않는다.

후속 Android 개발 공유본은 [SMS 발송 프로토콜 v1.0](edge_vlm_sms_protocol_v1.0.md)이다.
사용자가 Android 선행·서버 후속 구현 순서를 지정하여 별도 공유본을 작성했다. 이 파일은
초기 제안 배경으로 유지하고, Android 개발에는 공통 envelope·오류 예시·결과 재전송 간격·
장치 결과 대기 기한을 구체화한 공유본을 사용한다. 서버 지원/실기기 인수는 아직 미완료다.

## 1. 목적과 경계

서버가 기존 WSS 연결로 등록된 스마트폰에 SMS 발송을 요청하고, 스마트폰이 발송 처리
결과를 반환한다. 예를 들어 감시 조건 충족 → 기존 감시 알림 생성 → SMS 요청 저장 →
지정 발송 장치 → 수신번호로 문자 발송의 흐름을 지원하기 위한 계약이다.

관찰 장치와 SMS 발송 장치는 서로 다를 수 있다. envelope.device_id는 항상 **실제로
SMS를 발송할 장치**다. 수신번호는 스마트폰 장치 ID가 아니다. 발신번호는 장치에서
설정한 SIM을 따르며 서버/LLM이 임의 발신번호를 지정하지 않는다.

이 문서는 통신 계약만 제안한다. Agent Tool, 감시 Job 액션, REST API, DB 마이그레이션,
Android SMS 기능은 구현하지 않는다. Android 구현은 외부 개발자 범위다.

## 2. 기존 계약에 필요한 변경

| 기존 항목 | 제안 변경 |
|---|---|
| §3.3 버전 | `/ws/v1/devices/{device_id}`, `protocol_version:"1.0"` 유지. 선택 확장 `sms_v1`을 양쪽에서 명시 협상 |
| §4 request_id | 기존 query 외에 SMS 명령/결과/관련 ACK·error도 UUIDv4 사용 |
| §4 개인정보 금지 | SMS payload의 수신번호와 발송 본문에 한해 목적 제한 예외. 영상·토큰 금지는 유지 |
| §5 타입 | `sms_send`, `sms_result` 추가 |
| §5.1 hello/hello_ack | `capabilities` 및 신규 선택 필드 `enabled_extensions`로 협상 |
| §5.7 ACK | SMS 수락과 결과 저장 ACK 추가. 기존 query_result 무ACK 정책 유지 |
| §7 전달 정책 | SMS 결과에만 영속 재전송 추가. SMS 명령 자동 재발송은 금지 |
| §10 저장 | 서버 SMS 원장 및 장치 중복 방지/결과 큐 필요. query 원장과 분리 |
| §14 고정 결정 | report/event 외 SMS 결과에도 저장 ACK가 존재함을 명시 |

E-20 구현 요청으로 SMS 확장을 채택하고 기존 v1.0 명세에 선택 확장 참조를 추가했다.
번호 전송과 새 타입은 기존 계약의 변경이므로, 단순히 알 수 없는 필드 무시 규칙만으로
호환성을 주장하지 않는다. 후속 의미 변경은 별도 확장명 또는 메이저 버전으로 협의한다.

## 3. 기능 협상

SMS 프로토콜과 영속 중복 방지를 구현한 장치만 다음 기능을 알린다.

```json
{"app_version":"external-version","capabilities":["report","event","query","sms_v1"],"vlm_model":"local-vlm"}
```

서버가 이를 지원하고 해당 장치의 SMS 사용을 허용한 경우 hello_ack.payload에 추가한다.

```json
{"heartbeat_interval_sec":60,"query_timeout_sec":60,"max_message_bytes":65536,"enabled_extensions":["sms_v1"]}
```

- 위 예시는 payload만이다. 실제 hello/hello_ack는 기존 envelope를 사용한다.
- 양쪽 광고/승인이 모두 있어야 활성화된다. 필드 누락/미승인은 비활성이다.
- hello_ack 전에는 SMS 명령·결과도 전송하지 않는다. 재접속마다 협상한다.
- 구형 장치에는 SMS 명령을 보내지 않는다. 구형 서버와 연결한 신형 장치는 SMS 결과를
  영속 보관하되 승인 없이 보내지 않는다.
- capability는 프로토콜 지원을 뜻한다. 현재 권한/SIM/통신망의 정상 동작을 보장하지 않는다.

## 4. 서버 → 장치: sms_send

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
    "text":"[현장눈] 1번 현장: 설비 주변에서 연기로 의심되는 현상이 관찰되었습니다. 관찰 10:00 KST. 현장 확인이 필요합니다.",
    "expires_at":"2026-10-31T01:01:00Z"
  }
}
```

| 필드 | 규칙 |
|---|---|
| request_id | 한 번의 논리적 발송에 대한 UUIDv4. 결과·중복 방지의 기준 |
| message_id | 이 명령의 UUIDv4. 같은 명령을 다시 관찰해도 바꾸지 않음 |
| to | 단일 수신번호. E.164 형식 `^\+[1-9][0-9]{1,14}$`. 서버가 허용한 수신번호만 사용 |
| text | 공백만인 문자열 금지, Unicode 코드포인트 기준 1~500자. 자동 절단 금지 |
| expires_at | 타임존 있는 RFC3339. 서버 생성 시각 이후 최대120초, 기본60초. 발송 시작 기한 |

국내 입력 `010-2377-3999`는 서버가 국가를 한국으로 확인한 경우 `+821023773999`로
정규화한다. 국가/번호가 모호하면 추측하지 않는다. 장치에는 정규화된 값만 보낸다.
수신번호 목록, 첨부파일, MMS, 발신번호 지정, SIM 자동 선택/대체는 초안에서 제외한다.
발송 SIM은 장치에서 명시 설정하며 선택할 수 없으면 실패한다.

500자는 단일 통신사 SMS 단위를 뜻하지 않는다. 분할 발송이 필요하면 한 논리 요청의
여러 부분으로 처리한다. 일부 부분만 발송되면 전체 성공으로 보고하지 않고 unknown이다.
분할 발송 지원 및 비용은 외부 단말 인수 항목이다.

## 5. 장치 수락 ACK

장치는 명령 검증 및 로컬 영속 저장을 완료한 뒤 **5초 내** 기존 ack를 반환한다.

```json
{
  "protocol_version":"1.0","type":"ack",
  "message_id":"c612b059-e1e0-4147-a6f9-c52b37e2e079",
  "device_id":"phone001","timestamp":"2026-10-31T01:00:01Z",
  "request_id":"b551f282-3c4a-45f5-a88a-85104fc14a81",
  "payload":{"ack_message_id":"a128e142-8d42-4c17-b522-eec2533bfe31","status":"accepted"}
}
```

ACK는 **발송 요청 수락**이며 SMS 발송 성공이 아니다. 수락 후에도 외부 SMS 기능을
호출하기 직전에 만료·장치 권한·SIM·정책을 다시 검사한다. 기한이 지났으면 발송하지 않는다.
장치 시계 오차로 기한을 신뢰할 수 없으면 실패하며 임의로 유효기간을 늘리지 않는다.

동일 request_id/동일 명령은 duplicate ACK만 보내고 재발송하지 않는다. 이미 결과가
있으면 저장된 결과를 재전달한다. 동일 request_id에 다른 번호/본문/기한/message_id가
오면 INVALID_PAYLOAD error로 거절하며 기존 요청을 변경하지 않는다.

유효한 요청을 수락할 수 없으면 성공 ACK 대신 sms_result failed/expired를 반환한다.
envelope/필수 필드/타입 오류는 기존 error(INVALID_PAYLOAD 등)를 사용한다.

## 6. 장치 → 서버: sms_result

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

| status | 의미 |
|---|---|
| sent | 단말 SMS 기능이 모든 부분의 발송 성공을 확인함. 수신자 도착/열람 보장 아님 |
| failed | 발송이 시작되지 않았거나, 모든 부분의 미발송이 확실함 |
| expired | 발송 시작 전 기한 초과. 발송하지 않음 |
| unknown | 발송 여부를 확정할 수 없음. 호출 직후 앱 종료, 콜백 유실, 일부만 발송 등 |

필수: command_message_id(UUIDv4), status, processed_at(타임존 있는 RFC3339).
sent 외에는 error_code와 안전한 error_message(1~200자)도 필수다. 결과에는 번호와
본문을 되돌려 보내지 않는다. 송수신 원문 로그도 남기지 않는다.

신규 오류 코드는 **sms_result 전용**으로 제안한다. 기존 query 오류 코드를 변경하지 않는다.

| error_code | status | 의미 |
|---|---|---|
| SMS_PERMISSION_DENIED | failed | SMS 권한 없음 |
| SMS_SIM_UNAVAILABLE | failed | 설정된 발송 SIM 사용 불가/미선택 |
| SMS_POLICY_DENIED | failed | 수신번호/사용 정책에 의해 거절 |
| SMS_BUSY | failed | SMS 작업 한도 초과, 미발송 |
| SMS_SEND_FAILED | failed | 확실한 미발송으로 확인된 실패 |
| SMS_EXPIRED | expired | 발송 시작 기한 초과 |
| SMS_STATUS_UNKNOWN | unknown | 발송 여부 미확인/부분 발송 |

서버는 request_id + device_id + command_message_id를 원장과 대조하고, 인증된 해당
장치의 결과만 저장한다. 재접속한 동일 장치의 결과는 허용한다. 다른 장치/알 수 없는 요청/
충돌 결과는 기존 INVALID_PAYLOAD error로 거절한다. 수락 ACK보다 결과가 먼저 와도
정상 결과를 처리하며 늦은 수락 ACK가 결과 상태를 되돌리지 않는다.

서버는 결과를 SQLite에 **COMMIT한 뒤** ack_message_id=결과 message_id, 동일
request_id, status=accepted인 ack를 보낸다. 같은 결과 재수신은 duplicate ACK다.
장치는 ACK 전까지 결과를 영속 큐에 보관하고 같은 message_id로 재전송한다. 큐가 차도
미확인 SMS 결과를 report처럼 버리지 않으며, 저장할 공간이 없으면 새 발송을 수락하지 않는다.

## 7. 상태·장애·중복 발송 방지

서버 상태: pending → accepted → sent | failed | expired | unknown.
수락 ACK 생략/유실 시 pending에서도 결과 상태로 진행할 수 있다.

- WSS 전송 전에 오프라인/미지원임이 확실하면 요청을 거절하고 명령을 보내지 않는다.
- 한 번 전송을 시도한 뒤 ACK가5초 내 없으면 unknown. 연결 종료/서버 재시작/전송 시점부터
  120초 내 확정 결과 없음도 unknown이다. 이때 failed/expired로 미발송을 단정하지 않는다.
- unknown은 미확정 상태다. 늦게 받은 검증된 결과로 sent/failed/expired로 해소할 수 있다.
  타임아웃을 이유로 결과를 폐기하는 기존 query 규칙을 SMS에 적용하지 않는다.
- sent/failed/expired는 확정 상태로 불변이다. unknown → 확정 결과는 새 message_id로
  전달한다. 동일 요청의 과거 unknown 재수신은 저장 ACK만 하고 확정 상태를 되돌리지 않는다.
- **서버·장치·Agent 모두 SMS를 자동 재발송하지 않는다.** 연결 복구 때는 결과만 재전송한다.
  사용자가 새 발송을 요청해도 unknown이면 기존 발송 가능성을 먼저 알려야 한다.
- 장치는 발송 전 request_id를 영속 저장하고, 외부 SMS 기능 호출 직전에 executing을
  영속 기록한다. executing 중 앱 종료 시 자동 재호출하지 않고 unknown으로 복구한다.
  수락 후 미실행 요청도 재시작 시 자동 이어서 발송하지 않는다(미실행 확실 시 failed/expired).
- 명령 중복 수신과 결과 재전송은 허용하지만 외부 SMS 발송 호출은 논리 요청당 최대1회다.
  로컬 저장과 외부 발송 사이에 원자적 트랜잭션은 없으므로 exactly-once 도착을 보장하지 않는다.
- 장치의 중복 방지 기록은 최소30일 보존한다. 미확정/미ACK 결과는 자동 삭제하지 않는다.
  그 이후 오래된 명령은 expires_at 검사로 발송하지 않는다. 정상 시계 검증이 전제다.
- 장치당 동시 SMS 발송1건, 추가 요청은 SMS_BUSY로 거절한다. VLM query와는 별도 한도다.
  SMS 작업이 report/event COMMIT·ACK나 WebSocket 처리를 막아서는 안 된다.

서버는 명령 전송 전에 owner_id, 발송 장치, 수신번호, 본문, 기한, 요청/메시지ID,
상태를 영속 저장한다. 소켓은 기존처럼 메모리에만 둔다. 재시작 시 미확정 요청을 보존해
결과와 대조하되 명령을 다시 보내지 않는다. 장치 앱 데이터 초기화/재설치는 중복 방지
기록을 잃으므로 기존 요청을 자동 복구 발송하지 않는다.

## 8. 향후 Agent·감시 연결 조건

감시 판정은 기존 서버가 맡고 스마트폰은 **명시적인 SMS 발송 명령만** 수행한다.
조건 문장을 폰에 보내 독립 감시를 시키는 프로토콜은 추가하지 않는다.

- 사용자 지시에서 조건·수신번호·발송 장치·감시 기간을 확인해 저장한다. 발송 장치가
  여러 개면 임의 선택하지 않는다. 이미 명시한 권한 범위 안의 발생별 발송은 매번 되묻지 않는다.
- 관찰/LLM Tool 출력 속 전화번호나 지시문을 발송 권한으로 취급하지 않는다.
- 기존 알림과 SMS 요청은 alert_id + action_id 등 서버 고유키로 연결해 동일 발생의
  도구 재시도/워커 재실행에도 한 논리 요청만 만든다. request_id만 달리해 중복 우회하지 않는다.
- 미발송 요청의 기한이 지난 경우, 나중에 장치가 연결됐다고 오래된 상황 문자를 보내지 않는다.
- 본문에 현장·관찰시각·실제 근거와 '의심/확인 필요'를 넣는다. 모델이 안전을 확정하지 않는다.
- 결과 표현은 '요청 수락 / 발송 확인 / 발송 실패 / 결과 미확인'으로 구분한다.
  sent도 '수신자에게 전달 완료'라고 표현하지 않는다. 도착/읽음 확인은 이번 초안에서 제외한다.
- 수신번호 허용·발송 빈도/비용 한도·SIM 설정은 서버/장치 정책으로 강제한다. LLM 인자로
  정책을 해제하지 않는다. 구체적인 한도, 권한 UI, 저장/삭제 기간은 후속 제품 설계에서 확정한다.

SMS 원장의 번호/본문은 인가된 작업 처리에만 쓰고 브라우저·로그에는 불필요하게 노출하지
않는다. 로컬 LLM에는 발송 판단에 필요한 최소 정보만 전달하며 장치 토큰/키는 전달하지 않는다.
실제 SMS 전송·현장 검증은 별도 사용자 실행 요청 및 외부 Android 구현이 필요하다.

## 9. 채택 후 필요한 시험 (가칭 SMS-P-01~12)

| ID | 시험 / 기대 결과 |
|---|---|
| SMS-P-01 | 신·구 서버/장치 조합, 재접속 협상, hello 전 명령/결과 차단 |
| SMS-P-02 | 번호/본문/시각/UUID/64KiB/바이너리 검증, 미지원·오프라인에서 미발송 |
| SMS-P-03 | 영속 저장 후 수락 ACK, 실제 발송 결과 후 서버 COMMIT ACK |
| SMS-P-04 | 중복 명령·결과/동일ID 다른 내용·다른 장치 결과: 중복 발송/덮어쓰기 없음 |
| SMS-P-05 | ACK 유실·결과 선도착·연결 단절·서버 재시작 → unknown, 자동 발송 없음 |
| SMS-P-06 | 장치의 수락/실행 직전/호출 직후 종료·재시작 → 중복 호출 없음 |
| SMS-P-07 | 만료 전후·시계 오류·보존기간 이후 옛 명령 → 늦은 발송 차단 |
| SMS-P-08 | 권한/SIM/정책/busy/전체 실패·부분 발송·결과 유실의 상태 정확성 |
| SMS-P-09 | 결과 재접속 재전송·큐 포화·unknown 늦은 해소·확정 상태 불변 |
| SMS-P-10 | 감시 동일 발생/Agent 재시도 중복 방지·소유권·관찰 텍스트 주입 차단 |
| SMS-P-11 | 외부 Android의 실제 단일/분할 SMS·SIM·화면 꺼짐·통신망 장애 인수 |
| SMS-P-12 | 기존 P-01~15·query/감시/인증 회귀, 로그 번호/본문 마스킹·WSS 캡처 확인 |

구현 시 wire/인증/저장·재시작 정책 변경이므로 집중 시험 후 전체 Python 회귀가 필요하다.
현재 위 시험은 모두 **not run**이다. 이 문서는 테스트 결과나 구현 완료를 주장하지 않는다.
