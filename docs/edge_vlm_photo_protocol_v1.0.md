# Edge VLM 현장 사진 조회 프로토콜 — Android 개발 공유용

- 문서 ID: EDGE-VLM-PHOTO-001
- 문서 버전: 1.0.1 / 선택 확장: `photo_v1` (draft.2 채택, 오류 원인 구분)
- 작성일: 2026-10-31
- 상태: **E-23 사용자 구현 요청으로 채택. 서버·웹 구현, 외부 Android/실기기 연동 인수 미검증.**
- 기존 계약: [WebSocket v1.0](edge_vlm_websocket_protocol_v1.0.md), [SMS 확장](edge_vlm_sms_protocol_v1.0.md)
- 관련 요구사항: SRV-001/003/004/005/006, WEB-001/002, AND-001/003 및 NFR-001/002/007/008의 확장. 기존 P-01~15 회귀 유지.

이 문서는 Android 개발 측에 단독 전달할 수 있는 채택 계약이다. 기존 텍스트 전용·이미지
전송 금지 정책에 **사용자가 명시 요청하고 단말에서 공유를 허용한 단일 사진**의 예외를
적용한다. 기존 규범 문서 전체를 대체하지 않으며 NFR-001/A-16·wire 문서·구현 계획·AGENTS에
해당 예외를 반영했다. 서버 배포/재시작·장치 photo_v1 재협상·웹 새로고침이 필요하다.
외부 Android 구현 완료와 실제 통합 인수는 서버 구현과 별개다.

## 1. 사용자 동작과 역할

1. Android 설정에 **현장 사진 공유** 체크박스를 둔다. 최초 설치 기본값은 꺼짐이며,
   로컬 저장한다. 재접속으로 자동 활성화하지 않는다. Android 카메라 권한과 별개다.
   체크박스 ON/OFF는 서버에 통지하지 않고 사진 요청 때 단말 내부에서 검사한다.
2. 웹의 장치 현황 → 장치 상세 → **현장 사진 보기** 버튼은 해당 장치의 새 사진 1장을 요청한다.
3. 서버는 관리자 인증 후 요청을 저장하고 기존 WS로 `photo_capture`를 전송한다.
4. Android는 공유 허용/카메라 사용 가능/만료 여부를 확인하고 새 프레임을 촬영한다.
5. 사진은 기존 FastAPI 프로세스의 신규 HTTPS PUT 경로로 **raw JPEG body**를 전송한다.
   base64·JSON 이미지·multipart를 사용하지 않는다. WS에는 명령과 상태/메타데이터만 보낸다.
6. 서버는 업로드 검증·저장을 마친 뒤 완료 처리한다. 웹은 REST 폴링 후 인증된 GET으로
   사진을 읽어 별도의 큰 이미지 전용 팝업에 표시한다. 촬영 시각과 만료는 장치 상세에 표시한다.

VLM 추론·Agent 도구·감시 자동 촬영·동영상/연속 스트리밍·갤러리/과거 사진 조회는 포함하지
않는다. Android 구현은 외부 저장소 담당이다. 별도 이미지 서버·브로커·클라우드는 필요 없다.

## 2. 공통 envelope·연결·협상

- 기존 `wss://{host}/ws/v1/devices/{device_id}` 한 연결 사용. Upgrade 인증은
  `Authorization: Bearer <device_token>`. 토큰은 URL/JSON에 넣지 않는다.
- JSON Text Frame 하나, 최대 65536 UTF-8 바이트. 이미지·바이너리 프레임 금지 유지.
- 모든 envelope에 `protocol_version:"1.0"`, `type`, `message_id`(UUIDv4),
  `device_id`(`^[A-Za-z0-9_-]{1,64}$`, 인증/URL 장치 일치), `timestamp`(타임존 포함
  RFC3339), `request_id`, `payload`(object)가 필수다. 재전송 메시지는 같은 ID/내용을 쓴다.
- `photo_capture`, `photo_result` 및 관련 ack/error의 request_id는 사진 요청 UUIDv4다.
  hello/hello_ack의 request_id는 null이다.
- 필수 필드 누락/타입 오류는 거절한다. 정수에 boolean을 허용하지 않으며 문자열을
  숫자/boolean으로 바꾸지 않는다. 미지원 추가 필드는 무시한다.
- 5초 내 hello, hello_ack 후 확장 사용, 기존 heartbeat/Ping/Pong/동일 장치 연결 교체 유지.

아래 두 예시는 **payload만**이다. 기존 기능을 함께 광고할 수 있다.

Android → 서버 hello.payload:

```json
{"app_version":"1.1.0","capabilities":["report","event","query","sms_v1","photo_v1"],"vlm_model":"local-vlm"}
```

서버 → Android hello_ack.payload:

```json
{"heartbeat_interval_sec":60,"query_timeout_sec":60,"max_message_bytes":65536,"enabled_extensions":["sms_v1","photo_v1"]}
```

Android 광고와 서버 enabled_extensions에 모두 photo_v1이 있어야 사용한다. 누락이면
미지원이다. E-23 구현 전 서버는 photo_v1을 승인하지 않으므로 신규 타입을 보내지 않는다.
구현 서버 배포 후에도 재접속마다 재협상한다. 기능 지원과 사용자 공유 허용은 별개다.

## 3. 단말 내부 권한과 요청 시 거절

공유 체크박스는 **단말 내부 설정만**이다. 연결/재접속/ON/OFF 변경 때 권한 상태 메시지를
보내지 않으며 hello/status에도 공유 허용 값을 넣지 않는다. 서버는 기능 지원 여부만 알고
현재 체크박스 값을 저장·추정하지 않는다. 별도 권한 조회 명령이나 상태 ACK도 없다.

- `photo_capture` 수신 시 Android가 로컬 설정을 확인한다. OFF이면 촬영/업로드/accepted ACK
  없이5초 내 `photo_result(status:error, error_code:PHOTO_SHARING_DISABLED)`를 보낸다(§7).
  서버는 **그 요청만** failed로 끝내고 웹에 “현장 사진 공유가 허용되지 않았습니다.”를 표시한다.
- ON이면5초 내 수락 ACK 후 촬영한다. 촬영 직전 및 각 업로드 시도 직전에도 다시 검사한다.
- 이미 진행 중인 요청이 있을 때 OFF로 바꾸면 해당 작업의 촬영/전송을 취소하고 임시 JPEG를
  지운다. 아직 처리 중인 요청에 한해 같은 request_id의 거절 결과를 반환한다. 이는 요청에 대한
  실패 응답이며, 체크박스 변경을 알리는 독립 상태 메시지가 아니다. 진행 요청이 없으면 아무것도 보내지 않는다.
- OFF→ON으로 바뀌어도 취소된 요청을 자동 재개하지 않는다. 새로운 사용자 요청으로 확인한다.
  이전의 거절/성공 응답은 그 요청의 결과일 뿐, 서버가 이후 요청을 차단/허용할 근거가 아니다.

서버는 단말의 현재 권한을 직접 검사할 수 없다. 업로드는 요청/인증/연결/기한/상태로 검증하고
단말이 로컬 권한 검사를 수행하는 것을 전제로 한다. 이미 서버에 저장 완료된 사진은 이후
체크박스 OFF만으로 삭제/조회 차단되지 않으며 기존5분 보존 기한을 따른다. 이미 전송된 바이트도
소급 회수하지 않는다. WS단절 시 진행 요청 실패·사진 삭제 정책은 별도로 유지한다.

## 4. 웹 REST 요청과 표시

아래는 E-23에서 추가한 경로다. 기존 FastAPI 프로세스가 제공하며 별도 이미지 서버는 없다.
관리자 Bearer 인증·기존 장치 접근 인가를 적용하고 생성자만 해당 요청/이미지를 조회한다.
다른 관리자의 요청 ID는 404로 처리한다. device token으로 웹 조회를 허용하지 않는다.

| 메서드/경로 | 계약 |
|---|---|
| GET `/api/v1/devices` | 선택 필드 `photo_supported` boolean. 현재 활성 연결에서 photo_v1 협상 완료 여부만 표시하며 로컬 공유 허용 값은 반환하지 않음 |
| POST `/api/v1/devices/{device_id}/photos` | body `{}`, 필수 `Idempotency-Key: <UUIDv4>`. 동일 관리자+장치+키는 같은 요청 반환. 새 촬영은 새 키 |
| GET `/api/v1/photos/{request_id}` | 상태 JSON, 1초 폴링. terminal이면 중지 |
| GET `/api/v1/photos/{request_id}/content` | 관리자 인증 후 JPEG binary. completed·보존 중·발행 연결 유효일 때만 200 |

POST는 202로 즉시 반환한다. 동일 키 재요청은 원래 202/요청 ID를 반환하고 새 촬영을
하지 않는다. 키 보존은 요청 메타데이터와 같이 24시간이다. 장치당 진행 요청 1개,
서버 전체 4개 한도이며 초과는 429/PHOTO_RATE_LIMITED. 같은 장치의 새로운 키도 중복
촬영으로 합치지 않고 429를 반환한다. 제한은 업로드 중에도 유지한다.

```json
{
  "request_id":"720753db-b0c2-4468-8a52-7800e21dcf3a","device_id":"phone001",
  "status":"pending","created_at":"2026-10-31T05:00:01Z",
  "expires_at":"2026-10-31T05:01:01Z"
}
```

GET 상태의 성공 예:

```json
{
  "request_id":"720753db-b0c2-4468-8a52-7800e21dcf3a","device_id":"phone001",
  "status":"completed","error_code":null,"created_at":"2026-10-31T05:00:01Z",
  "expires_at":"2026-10-31T05:01:01Z","completed_at":"2026-10-31T05:00:04Z",
  "capture_timestamp":"2026-10-31T05:00:02Z","content_type":"image/jpeg",
  "byte_length":184320,"width":1280,"height":720,
  "content_path":"/api/v1/photos/720753db-b0c2-4468-8a52-7800e21dcf3a/content",
  "content_expires_at":"2026-10-31T05:05:04Z","availability":"available"
}
```

모든 상태에 request_id/device_id/status/created_at/expires_at/error_code를 반환한다.
성공 전 사진 메타데이터·content_path는 null이며 completed_at은 모든 최종 상태의 종료 시각이다. availability는
`pending | available | unavailable`이다. 삭제/만료 후에도 status=completed 이력은 유지하고
availability=unavailable, content_path=null로 바꾼다. 사진 GET은410/PHOTO_CONTENT_GONE이다.
실패 시 안전한 message도 반환한다.
availability는 진행 중pending, 보존 중인 성공available, 실패/시간초과/삭제된 성공unavailable이다.

미지원·오프라인·처리 중에는 이유와 함께 버튼을 비활성화한다. 공유 허용 여부는 서버가
모르므로 사전 비활성화하지 않는다. 거절 후에도 재요청할 수 있어야 하며 이전 거절을 장치 권한
상태로 캐시하지 않는다. 새 요청이 거절되면 팝업의 이전 사진을 지우고 해당 오류를 표시한다.
사진 GET은 기존 Bearer 헤더를 붙인
fetch→Blob→object URL을 사용한다. 토큰을 URL에 넣거나 인증 없는 static으로 제공하지 않는다.
팝업 닫기·로그아웃·만료/요청 거절 시 object URL을 revoke하고 표시를 지운다.
완료 뒤 요청 폴링은 중지하되 기존5초 장치 갱신으로 단절을 반영한다. 팝업 표시 중에는
보존 만료 타이머로 사진을 지우고, 재조회 실패401/403/404/410에서도 즉시 지운다.
새 사진은 다시 클릭해 새 요청으로 촬영한다. 만료된 사진을 현재 현장처럼 표시하지 않는다.

## 5. WS 촬영 명령·수락 ACK

```json
{
  "protocol_version":"1.0","type":"photo_capture",
  "message_id":"a128e142-8d42-4c17-b522-eec2533bfe31",
  "device_id":"phone001","timestamp":"2026-10-31T05:00:01Z",
  "request_id":"720753db-b0c2-4468-8a52-7800e21dcf3a",
  "payload":{
    "capture_mode":"fresh_frame","timeout_sec":60,"expires_at":"2026-10-31T05:01:01Z",
    "content_type":"image/jpeg","max_bytes":2097152,
    "max_long_edge":1280,
    "upload_path":"/api/v1/devices/phone001/photos/720753db-b0c2-4468-8a52-7800e21dcf3a/content"
  }
}
```

payload 필드는 모두 필수다. v1은 timeout60초, JPEG만 지원, 최대2MiB(2097152바이트),
긴 변1280px로 고정한다. Android는 종횡비를 유지하고 확대하지 않으며 회전 방향을 픽셀에
적용한 뒤 EXIF 위치/기종/썸네일 등을 제거한다. 품질을 낮춰도 상한을 맞추지 못하면 실패다.
로컬 공유 설정이 OFF이면 PHOTO_SHARING_DISABLED로 거절한다.
수신·촬영 전·각 전송 전에 만료를 검사하고, 시계 차이로 유효성을 판단할 수 없어도 보내지 않는다.

upload_path는 위 템플릿 및 device/request와 완전히 일치하는 **상대 경로만** 허용한다.
WSS 연결과 같은 host/port의 HTTPS로 전송한다. 외부 URL/리다이렉트에 인증정보나 사진을
보내지 않는다. localhost 개발만 ws/http를 허용한다.

수락 시5초 내 다음 ACK를 반환한다. 촬영/저장 성공을 뜻하지 않는다.

```json
{
  "protocol_version":"1.0","type":"ack",
  "message_id":"10bacba0-2a0d-4412-9028-17c92fe9373c",
  "device_id":"phone001","timestamp":"2026-10-31T05:00:01Z",
  "request_id":"720753db-b0c2-4468-8a52-7800e21dcf3a",
  "payload":{"ack_message_id":"a128e142-8d42-4c17-b522-eec2533bfe31","status":"accepted"}
}
```

공유금지/카메라불가/busy/만료는 accepted 대신 photo_result(error)를 반환한다.
같은 연결의 동일 request_id/동일 명령은 재촬영하지 않는다. 처리 중/성공한 요청은duplicate ACK,
이미 거절/취소한 요청은 보관한 동일 photo_result(error)를 재전송한다. 같은 ID에
다른 내용이면 INVALID_PAYLOAD다. 처리한 ID는 최소한 현재 연결 수명 동안 기억한다.
기존 CameraX와 카메라 획득을 조정하고 안전한 병행이 불가능하면 DEVICE_BUSY로 끝낸다.
VLM을 추가 실행/중단하지 않고 갤러리나 명령 수신 전 프레임으로 대체하지 않는다.

## 6. Android → FastAPI: JPEG 업로드

```http
PUT /api/v1/devices/phone001/photos/720753db-b0c2-4468-8a52-7800e21dcf3a/content HTTP/1.1
Authorization: Bearer <device_token>
Content-Type: image/jpeg
Content-Length: 184320
X-Photo-Capture-Timestamp: 2026-10-31T05:00:02Z
X-Photo-SHA256: <JPEG 전체 바이트의 SHA256·소문자 64자리 hex>

<JPEG 바이너리 자체>
```

헤더는 모두 필수다. 업로드에 한해 device token의 HTTPS 사용을 추가한다. 인증된
device_id·URL·요청 대상 장치·발행 당시 활성 소켓이 일치할 때만 수락한다.
요청과 소켓 연결 관계는 서버 요청 기록에 보관하며 새 연결에서 옛 요청을 사용할 수 없다.
임의 사진 업로드 API로 열지 않는다. 관리자 token으로 이 PUT을 호출할 수 없다.

- body를 읽기 전 인증/요청/권한/만료/Content-Length를 검사한다. 길이 누락411, 초과413.
  읽는 동안에도 누적2MiB 및 요청 기한을 적용하고 미완성 파일을 공개하지 않는다.
- MIME, JPEG 실제 형식·디코딩 가능 여부·가로세로 각각1~1280px·긴 변 상한·실제 바이트 수·
  SHA256을 확인한다. 손상/다중 이미지/EXIF·GPS·XMP·IPTC·COM 메타데이터가 있는 JPEG는
  거절한다. JPEG 디코딩에 필요한 표준 구조와 JFIF APP0는 허용한다.
  촬영 시각은 타임존 필수다. 단말 시각은 표시용이며 기한/보존 만료는 서버 시각 기준이다.
- 비공개 임시 파일→검증→최종 파일 확정→메타데이터 COMMIT 순으로 처리한다.
  마지막에 연결/기한/요청 상태를 다시 검사하고 경합으로 무효화됐으면 폐기한다.
  단말의 공유 거절 결과가 먼저 처리됐다면 해당 요청의 후속 업로드도 거절한다.
  파일과 SQLite 사이 실패에서는 미참조 파일을 지우고, 파일 존재 확인 없이 completed로 만들지 않는다.
- 성공HTTP201. 같은 요청·SHA/바이트 수/촬영 시각의 재PUT은HTTP200이며 사진은1건이다.
  다른 내용의 재PUT은409/PHOTO_UPLOAD_CONFLICT다.

```json
{
  "request_id":"720753db-b0c2-4468-8a52-7800e21dcf3a","status":"completed",
  "duplicate":false,"sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "byte_length":184320,"received_at":"2026-10-31T05:00:04Z",
  "content_expires_at":"2026-10-31T05:05:04Z"
}
```

위 SHA는 형식 예시로 실제 이미지와 대응하지 않는다. 실제 응답에는 수신 실체의 SHA를 넣는다.
중복은duplicate=true다. 이미 성공한 재PUT은 촬영 요청 기한이 지나도 동일 연결과
사진 보존 기한이 유효하면 메타데이터와 실제body 해시를 대조해200을 반환한다.
이 중복 확인은 최대15초 및 사진 보존 잔여시간 이내로 제한하고 보존 기한을 연장하지 않는다.

Android의 HTTP 응답 대기는 회당 최대15초 및 요청 잔여시간 이내다. timeout/연결실패/HTTP5xx만
2초 후, 추가5초 후 최대2회 **같은 JPEG/요청/메타데이터로** 재전송할 수 있다.
재촬영하지 않는다. 만료·OFF·WS단절이면 즉시 중지하고4xx는 재전송하지 않는다.
201/200 확인 또는 중지 시 단말 임시 사진을 지우고 재접속/재시작으로 넘기지 않는다.
일반 로그/갤러리에도 저장하지 않는다.

## 7. WS 결과·완료 판정

HTTP 성공 후 Android는 photo_result(success)를 같은 연결에서1회 보낸다. SHA/길이/촬영시각은
PUT과 같다. 서버 완료 조건은 **검증된 HTTP 저장**이며 WS 성공만으로 completed로 바꾸지 않는다.
HTTP 성공 뒤 WS 결과가 없어도 웹 표시가 가능하다. 늦은ACK/실패 결과로 완료를 덮어쓰지 않는다.

```json
{
  "protocol_version":"1.0","type":"photo_result",
  "message_id":"34a40c11-41b8-40a2-895c-32ec73c80fe3",
  "device_id":"phone001","timestamp":"2026-10-31T05:00:04Z",
  "request_id":"720753db-b0c2-4468-8a52-7800e21dcf3a",
  "payload":{"status":"success","capture_timestamp":"2026-10-31T05:00:02Z",
    "byte_length":184320,"sha256":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"}
}
```

```json
{
  "protocol_version":"1.0","type":"photo_result",
  "message_id":"44a40c11-41b8-40a2-895c-32ec73c80fe4",
  "device_id":"phone001","timestamp":"2026-10-31T05:00:02Z",
  "request_id":"720753db-b0c2-4468-8a52-7800e21dcf3a",
  "payload":{"status":"error","error_code":"PHOTO_SHARING_DISABLED",
    "error_message":"현장 사진 공유가 허용되지 않았습니다."}
}
```

success는 위 필드 모두 필수, error는status/error_code/error_message(1~500자) 필수다.
안전한 오류 문구를 사용한다. photo_result에 서버ACK나 재전송 큐는 없다.
HTTP 오류 응답을 받으면 그 응답의 error_code를 photo_result(error)에 그대로 전달한다.
해당 코드를 지원하지 않는 구형 단말은 기존 PHOTO_UPLOAD_FAILED로 응답해도 된다. 서버는
인증/요청/연결을 검증한 PUT의 마지막 거절 코드를 저장하고, 일반 실패가 오면 저장된 구체적
원인으로 요청을 종료한다. 성공한 재업로드는 진단값을 지우며, PUT 거절만으로 요청을 종료하지 않는다.
서버까지 도달하지 않은 실패나 과거 기록은 구체적 원인을 추측하지 않는다. 기존 서버와 연동하는
단말은 새 오류 코드를 사용하기 전에1.0.1 서버 배포를 확인한다(확장 식별자는photo_v1 유지).

HTTP 응답 유실과 재전송 실패 시 PHOTO_UPLOAD_FAILED를 보낼 수 있으나 서버에서는 이미
완료됐을 수 있다. 서버는 저장된 상태를 우선하고 Android는 성공을 추측하지 않는다.

## 8. 상태·만료·오류

`pending → accepted → completed | failed | timed_out`. HTTP 저장이 ACK보다 먼저
확정되면pending→completed도 허용한다. 최종 상태는 불변이며 사진availability의 삭제/만료는
별도 관리한다. ACK5초 초과는timed_out/PHOTO_ACK_TIMEOUT, 전체60초 초과는timed_out/PHOTO_TIMEOUT.
거절 결과는 즉시failed, 진행 중 WS단절/교체는failed/DEVICE_OFFLINE이다.
서버 재시작은 진행 요청failed/SERVER_RESTARTED, 확장 협상 초기화, 저장 사진 삭제다.
재접속 후 명령을 자동 재전송/재촬영하지 않으며 사용자 새 요청이 필요하다.

| 코드 | HTTP 사용 위치/의미 |
|---|---|
| PHOTO_NOT_SUPPORTED | 생성409, 확장 협상 안 됨 |
| PHOTO_SHARING_DISABLED | 단말 WS 실패 결과, 해당 요청의 로컬 공유 허용 안 됨. 생성POST의 사전 권한 판정에는 사용하지 않음 |
| DEVICE_OFFLINE | 생성/업로드409, 연결 없음/발행 연결 무효. 미등록device는404 |
| DEVICE_BUSY | 단말 카메라 획득 경합, WS 실패 결과 |
| CAMERA_UNAVAILABLE | 카메라 권한 없음/촬영 불가, WS 실패 결과 |
| PHOTO_RATE_LIMITED | 생성429, 진행 수/저장 한도 |
| PHOTO_ACK_TIMEOUT / PHOTO_TIMEOUT | 서버 대기 기한 초과 |
| PHOTO_EXPIRED | 업로드410, 미완료 요청 만료 |
| PHOTO_REQUEST_CLOSED | 업로드409, 이미failed/timed_out |
| PHOTO_TOO_LARGE | 업로드413, 2MiB 초과/단말 축소 불가 |
| PHOTO_CONTENT_TYPE_INVALID | 업로드415, Content-Type이 image/jpeg가 아님 |
| PHOTO_FORMAT_UNSUPPORTED | 업로드415, 실제 파일이 JPEG 형식이 아님 |
| PHOTO_INVALID_IMAGE | 업로드422, JPEG 구조 손상/디코딩 실패 |
| PHOTO_RESOLUTION_EXCEEDED | 업로드422, 긴 변1280px 초과 |
| PHOTO_METADATA_FORBIDDEN | 업로드422, 금지된 메타데이터 또는 내장 썸네일 |
| PHOTO_TRAILING_DATA | 업로드422, JPEG 종료 뒤 추가 데이터 |
| PHOTO_EMPTY_IMAGE | 업로드422, 빈 파일 |
| PHOTO_LENGTH_REQUIRED | 업로드411, Content-Length 누락 |
| PHOTO_LENGTH_INVALID | 업로드422, Content-Length 형식 오류 |
| PHOTO_LENGTH_MISMATCH | 업로드422, 실제 수신 바이트와 Content-Length 불일치. 실제2MiB 초과이면413/PHOTO_TOO_LARGE 우선 |
| PHOTO_CAPTURE_TIME_INVALID | 업로드422, 촬영 시각 헤더 누락/형식 오류 |
| PHOTO_HASH_INVALID | 업로드422, SHA256 헤더 누락/형식 오류 |
| PHOTO_UPLOAD_TIMEOUT | 업로드408, 요청 기한은 남았으나 본문 수신15초 초과 |
| PHOTO_HASH_MISMATCH | 업로드422, 해시 불일치 |
| PHOTO_UPLOAD_CONFLICT | 업로드409, 동일 요청에 다른 사진/메타데이터 |
| PHOTO_UPLOAD_FAILED | 단말 업로드 실패 보고. 알려진 PUT 거절 원인이 있으면 그 코드가 요청의 최종 오류가 됨 |
| PHOTO_CONTENT_GONE | 사진GET/저장된 재PUT410, 만료/삭제됨 |
| PHOTO_NOT_READY | 사진GET409, 미완료 |
| SERVER_RESTARTED / INTERNAL_ERROR | 복구/내부 장애. 업로드 내부 장애는500/503 |
| INVALID_PAYLOAD | HTTP422, 헤더/시각/형식 오류 또는WS error |

HTTP 오류 공통body는 `{"error_code":"PHOTO_EXPIRED","message":"사진 요청이 만료됐습니다."}`다.
인증실패401, 다른 장치 요청PUT403, 미존재/다른 관리자 조회404다. 한 응답은 검증 순서상
먼저 확인한 한 가지 오류만 반환하며, 가능한 원인을 나열하지 않는다.
WS 구조 오류는 기존error envelope의INVALID_JSON/INVALID_PAYLOAD/UNSUPPORTED_VERSION을
사용하고related_message_id를 붙인다. 새PHOTO_*는 이 확장에만 적용하며 기존query 등에 추가하지 않는다.
거절된PUT만으로 재시도 가능한 요청을 끝내지 않는다. 단말error 또는 기한에 따라 종료한다.

## 9. 보존·인증·운영

- JPEG는 공개web/static 밖에 저장하고 서버가 생성한request UUID로 이름을 정한다.
  단말 지정 파일명/경로는 받지 않는다. 요청자·장치·발행 연결·SHA·크기·시각·상태만
  SQLite에 기록하며 사진을DB/base64로 저장하지 않는다.
  upload_error_code는 검증된 PUT의 안전한 코드만 저장한다. 원본 헤더/이미지/단말 오류 원문은 기록하지 않는다.
  실제 저장 폴더는 DB 파일 옆 `<DB파일명>.photos/`다(예: data/edge_vlm.db.photos/).
  폴더권한0700/파일0600이며 gitignore·일반 백업 제외 대상이다. JPEG 검증은 Pillow13을 사용한다.
- 사진 보존은HTTP 성공부터 **5분**이다. 매GET에서 만료를 검사하고 만료 후 최대60초 이내
  물리 삭제한다. 단절/재시작은 앞의 조기 삭제를 따른다. 완료 후 로컬OFF만으로 삭제하지 않는다.
  기한 연장/장기 이력/통상 백업에서 제외한다.
  메타데이터·Idempotency-Key는 생성24시간 후 삭제한다. 시작 시 임시/고아 파일도 정리한다.
- 최대4진행+최대64보존 사진, 보존 파일 합계128MiB다. 생성 시 완료용 저장 공간을 예약하고
  가득 차면429/PHOTO_RATE_LIMITED다. 만료/실패 시 반환하며 다른 유효 사진을 임의 삭제하지 않는다.
- 사진·상태 응답은 `Cache-Control: no-store`, 사진은 `Content-Type: image/jpeg` 및
  `X-Content-Type-Options: nosniff`다. 매GET에서 관리자/소유권/발행 연결/보존 기한을 검사한다.
  단절에서는 기존 사진도 볼 수 없다. 단말의 현재 체크박스는 조회 조건으로 사용하지 않는다.
- TLS, 업로드/조회 접근 제어, 로그의Authorization/이미지body 제외는 필수다.
  사진을LLM/외부 서비스로 넘기지 않는다. 프록시에도2MiB body 제한과 본문 비기록을 설정한다.
  기존 FastAPI 단일worker를 사용하며 파일I/O/디코딩으로WS heartbeat를 막지 않는다.

## 10. 정상·공유 거절 시퀀스

```text
Android                 FastAPI                   Browser
  -- hello(photo_v1) ------> |
  <--- hello_ack(enabled) -- |
                            | <--- POST /devices/{id}/photos
                            | ---- 202 request_id -------->
  <--- photo_capture ------ |
  -- ack(accepted) -------->|
  [허용 재확인→새 촬영→JPEG변환/EXIF제거]
  -- HTTPS PUT JPEG ------->| -- 검증/저장/COMMIT
  <--- HTTP201 completed -- |
  -- photo_result(success)>|
                            | <--- GET /photos/{id}
                            | ---- completed ------------->
                            | <--- GET /photos/{id}/content
                            | ---- JPEG ------------------>
  [체크OFF: 로컬 저장만, 상태 전송 없음]
                            | <--- POST /devices/{id}/photos (새 요청)
                            | ---- 202 새 request_id ----->
  <--- photo_capture ------ |
  [로컬OFF 확인: 촬영/업로드하지 않음]
  -- photo_result(error) -->| -- 해당 요청 failed/PHOTO_SHARING_DISABLED
                            | <--- GET /photos/{새id}
                            | ---- 공유 허용 안 됨 -------->
```

## 11. 개발 인계·인수 시험

Android 측은app_version, photo_v1 지원, 초기OFF/영속 설정, CameraX 획득 정책, JPEG변환,
EXIF제거, 동일JPEG 재PUT, 취소, 실단말/화면OFF 제약과 아래 결과를 전달한다.
기밀 없는 테스트 사진을 사용하며 token·실제 사진을 공유 로그에 붙이지 않는다.

| ID | 시험·기대 결과 |
|---|---|
| PHOTO-P-01 | 구장치/구서버/미승인에 새 타입을 보내지 않고 기존query/report/event/SMS 동작 |
| PHOTO-P-02 | 초기OFF·ON/OFF·재접속에 권한 상태 전송 없음. 요청 시OFF는5초 내 거절, ON만 촬영 |
| PHOTO-P-03 | web→WS명령/ACK→새 프레임→raw PUT→HTTP201→인증GET표시, 촬영 시각 확인 |
| PHOTO-P-04 | 카메라불가/busy/공유거절의 안전한 실패. VLM/주기보고 기존 동작 유지 |
| PHOTO-P-05 | 생성키/WS명령/PUT 중복에도 사진1장. 다른JPEG 재PUT은409 |
| PHOTO-P-06 | HTTP성공 응답 유실 뒤 동일JPEG 재PUT200. WS성공 누락에도 저장 사진 표시 |
| PHOTO-P-07 | ACK누락5초/전체60초/늦은upload·결과가 최종 상태를 복구하지 않음 |
| PHOTO-P-08 | 촬영 전/전송 전/전송 중OFF는 작업 취소/요청 오류. 저장 경합은 먼저 확정된 결과 우선, 완료 사진은TTL 보존 |
| PHOTO-P-09 | OFF거절 뒤ON 새 요청 성공, ON성공 뒤OFF 새 요청 거절. 이전 응답으로 버튼 차단/허용 고정 없음, 옛소켓 거절 |
| PHOTO-P-10 | WS단절/교체/앱종료/서버재시작에 자동재촬영/옛upload/고아파일 없음 |
| PHOTO-P-11 | 잘못된token/다른device/다른관리자/추측ID/외부upload URL/redirect/만료GET 거절 |
| PHOTO-P-12 | 2MiB경계/초과·길이누락/느린body/비JPEG/손상/큰치수/EXIF/잘못된SHA 거절 |
| PHOTO-P-13 | 다장치/4진행/64보존/128MiB한도·파일실패/DB실패 경합에 공간누수/공개누출 없음 |
| PHOTO-P-14 | 완료5분 후 만료·물리삭제/캐시없음/로그아웃삭제/desktop·mobile표시 |
| PHOTO-P-15 | 실Android＋HTTPS/WSS＋이동통신/화면OFF 확인. WS이미지/base64 없이PUT에만JPEG |

구현 시 인증·새wire·DB/복구 영향이 있으므로 집중 시험 후 전체Python 회귀를 수행한다.
웹 변경에는JS구문/관련API와desktop/mobile 브라우저 검증을 포함한다. 실제Android/실제망은
별도 외부 인수이며 모의 시험으로 대체하지 않는다. 실제 시험 결과는 PROGRESS.md를 따른다.
