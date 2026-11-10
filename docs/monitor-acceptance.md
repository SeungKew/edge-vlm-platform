# 감시 Job J7 검증·운영 인수 기록

기준일: 2026-10-30. 대상은 J1~J6 서버·웹이며 Android/카메라/VLM 구현은 외부 구성요소다.
관련 요구사항: SRV-001~006, WEB-001~003, NFR-001~009, P-01~15.
계약은 [WebSocket 명세](edge_vlm_websocket_protocol_v1.0.md), 세부 API·정책은
[감시 Job 문서](monitor-jobs.md), 변경·재현 기록은 [PROGRESS](../PROGRESS.md)를 따른다.

## 결과와 범위

서버·웹 자동 회귀와 합성 장치를 이용한 실제 로컬 Qwen 연동을 구분한다.
PASS는 표의 검증 범위에만 적용한다. 운영 DB·실제 스마트폰·외부 HTTPS/WSS의 현장 인수는 별도다.
저장소 범위의 검증은 통과했으며 외부 현장 인수 게이트는 열려 있다.

| J7 시나리오 | 상태 | 근거 및 범위 |
|---|---|---|
| 1 채팅→Job DB→보고→판정→알림 DB→웹 표시 | PASS | `live_monitor_agent --browser-only --acceptance --trace` exit0; 실제 Chromium/HTTP/SSE/Qwen, 합성 WS. 새 SSE refresh 수신과 DOM 알림 표시 확인 |
| 2 첫 true/false→true/독립2회/cooldown/재발생/중복 | PASS | `test_monitor_evaluator.py`의 first_true, unknown_breaks, same_capture, restart, concurrent; 합성 관찰·가상 시계 |
| 3 event/periodic 및 WS 회귀 | PASS | J7 전체 pytest의 protocol/events/periodic; 직전 실제 Qwen 검증에서 보고2건 알림1건 및 실제60초 주기 fresh_frame 질의2회 알림1건 |
| 4 offline/busy/timeout/모델 오류 | PASS | periodic failures_are_unknown/model_error, evaluator llm_failures, events model_failures; 오류 주입은 Mock이며 실제 장애 주입은 NOT RUN |
| 5 같은 장치3개 Job 부하·스킵 | PASS | periodic same_device_many_jobs_skip_without_backlog; 한 장치1건·다른2건 DEVICE_BUSY/unknown, backlog 없음. global_cap은 전체4건 검증 |
| 6 재시작·만료·누락 몰아실행 금지·중복 시작 | PASS | jobs restart_expires, events fastapi_restart, periodic restart_gap/reopened_database 및 bounded lifecycle. 임시 DB·lifespan 범위 |
| 7 pause/cancel 뒤 늦은 응답 | PASS | periodic late_result/state_change_during_condition_judge, events late_evaluation; 합성 지연 결과에서 알림0 |
| 8 권한·소유권 격리 | PASS | jobs auth_and_owner/service_auth, alerts permissions/stream_revocation, Agent context 격리. 단일 관리자 정책 범위 |
| 9 웹 재개방·누적 알림·읽음·중복 | PASS | 실제 Chromium 종료/재시작·닫힌 동안 합성 보고→DB 알림. 재개방 후 알림2건/미확인1건/서로 다른ID2개 및 기존 읽음1건 보존 |
| 10 기존 Agent/기간 분석/현장 질의/장치/저장 | PASS | 전체 **447 passed, 1 warning (30.84s)**; Agent UI 1280/390 각45건, 감시 UI 각39건. Python LLM은 Mock |
| 11 실행·설정·SQLite·백업 | PASS | 아래 운영 절차 및 임시 DELETE/WAL DB 각각 backup→integrity_check=ok, Job/장치 각1건 보존 |
| 12 ngrok HTTPS/WSS·인증·외부 로그 | NOT RUN | ngrok 설치는 확인했으나 `127.0.0.1:4040/api/tunnels` 연결 불가. 유효 외부 URL/실기기 시험 환경 미확보. 로컬 인증·비밀 로그 방어는 자동 회귀 PASS |
| 13 감지·닫힌 웹 한계 | PASS | 아래 한계·인수 절차에 명시 |

현재 FAIL을 숨기거나 skip 처리한 테스트는 없다. 실제 모델 도구 선택 실패와 수정 이력은
PROGRESS의 J6 후속 기록을 유지한다. 정식 외부 현장 인수/M5 완료를 의미하지 않는다.

J7 변경은 `server/tests/live_monitor_agent.py`의 실제 SSE/DOM·읽음·닫힌 웹 시나리오와
재시작 가능한 테스트 브라우저 정리, 이 보고서 및 monitor-jobs/README/TASKS/PROGRESS 문서다.
서버·웹 제품 코드, 프로토콜, DB 스키마, 의존성은 J7에서 변경하지 않았다.

## 재현 명령

저장소 루트에서 기존 `.venv`를 사용한다. 실제 모델 서버는 별도로 이미 실행되어 있어야 한다.
모델을 새로 기동하거나 공용 OpenAI 엔드포인트를 사용하지 않는다.

```bash
.venv/bin/python -m pytest server/tests/test_monitor_jobs.py server/tests/test_monitor_evaluator.py server/tests/test_monitor_events.py server/tests/test_monitor_periodic.py server/tests/test_monitor_alerts.py server/tests/test_agent_monitor.py -q --tb=short
.venv/bin/python -m pytest server/tests/ -q --tb=short
.venv/bin/python server/tests/agent_ui_browser.py
.venv/bin/python server/tests/agent_ui_browser.py --monitor
.venv/bin/python -m server.tests.live_monitor_agent --browser-only --acceptance --trace
node --check web/app.js
git diff --check
```

마지막 실제 연동 명령은 키를 숨김 입력으로 받아 프로세스 메모리에만 둔다. 운영 DB·장치를 사용하지
않고 임시 서버/DB·합성 WS·실제 Chromium을 종료·삭제한다. trace는 도구 이름/필드명/안전한 오류 코드와
tool_choice만 출력한다. 주기 연동과 의미 판정3상태의 별도 재현은 옵션 없는 같은 모듈을 실행한다.
기본 pytest는 실제 로컬 모델의 정확성을 증명하지 않는다.

## 주요 API와 Tool

| 목적 | API / Tool |
|---|---|
| 관리자 로그인 | `POST /api/v1/auth/login` → Bearer 토큰 |
| 생성·목록·상세 | `POST/GET /api/v1/monitor-jobs`, `GET /api/v1/monitor-jobs/{job_id}`; `create_monitor_job`, `list_monitor_jobs`, `get_monitor_job` |
| 상태 변경 | `POST /api/v1/monitor-jobs/{job_id}/pause`, `/resume`, `/cancel`; pause/resume/cancel_monitor_job |
| 알림 이력·읽음 | `GET /api/v1/monitor-alerts`, `POST /api/v1/monitor-alerts/{alert_id}/read`; `list_monitor_alerts` |
| 실시간 알림 갱신 | `GET /api/v1/monitor-alerts/stream`; Bearer 헤더, DB 재조회 유도 SSE |
| Agent | `POST /api/v1/agent`; 선택적 conversation_id/turn_id(UUID) |
| 기존 현장 질의 | `POST /api/v1/devices/{device_id}/queries`, `GET /api/v1/queries/{request_id}`; `request_visual_analysis` |

생성 REST에는 `Idempotency-Key`가 필수다. Agent가 생성할 때는 검증한 turn_id를 서버가 키로 사용한다.
실시간 목록 갱신은 DB를 다시 읽는다. SSE 자체를 알림의 영속 저장소로 사용하지 않는다.
기존 get_devices/get_observation_history/get_recent_events와 장치 WebSocket 계약은 유지한다.

## 설정과 배포

서버를 멈추고 아래 백업을 완료한 뒤 기존 가상환경의 고정 의존성을 설치한다.
설치가 이미 끝난 검증 환경에서는 반복 설치할 필요가 없다.

```bash
.venv/bin/python -m pip install -r server/requirements.txt
read -r -s -p 'Admin password: ' EDGE_VLM_ADMIN_PASSWORD; echo
read -r -s -p 'Local LLM key: ' LOCAL_LLM_API_KEY; echo
export EDGE_VLM_ADMIN_PASSWORD LOCAL_LLM_API_KEY
export EDGE_VLM_ADMIN_USERNAME=admin
export EDGE_VLM_REQUIRE_ADMIN_AUTH=true
export EDGE_VLM_DB_PATH=./data/edge_vlm.db
export EDGE_VLM_CONFIG_PATH=./config.json
.venv/bin/uvicorn server.app.main:app --host 127.0.0.1 --port 8000 --workers 1 --no-access-log
```

위 비밀 입력은 셸 이력에 값을 넣지 않는다. 실제 운영에서는 기존 비밀 관리 방식을 사용한다.
`.env`는 자동 로딩되지 않는다. JSON/env는 import 시 읽으므로 변경 뒤 재시작한다.
관리자 이름을 변경하면 owner_id가 달라 기존 감시가 새 이름의 목록에 보이지 않는다.

`config.json`의 현재 로컬 모델은 Qwen3.5-122B, base_url은 `http://127.0.0.1:9000/v1`,
키 참조는 `LOCAL_LLM_API_KEY`다. 키는 JSON/URL/브라우저에 넣지 않는다.
`LOCAL_LLM_BASE_URL`/`LOCAL_LLM_TIMEOUT_SEC`가 명시되어 있으면 기존 JSON 값보다 우선한다.
감시 최소/최대 간격은 `EDGE_VLM_MONITOR_MIN_INTERVAL_SEC=30`,
`EDGE_VLM_MONITOR_MAX_INTERVAL_SEC=3600`, 최대 기간은 `EDGE_VLM_MONITOR_MAX_DURATION_SEC=86400`이다.
confirmations 기본2, cooldown 기본300초이며 Job 생성 시 정한다.

프로세스는 반드시 **단일 worker**다. 동일 DB를 여러 Uvicorn 프로세스가 동시에 서비스하도록
실행하지 않는다. 메모리 소켓·질의·LLM 슬롯·Scheduler가 프로세스별이므로 중복 실행 방지가 깨진다.
SQLite가 일정의 원본이며 APScheduler는 0.5초 dispatcher만 가진다(max_instances=1/coalesce).
periodic은 장치당1건/전체4건, busy는 unknown으로 스킵하고 몰아 실행하지 않는다.
공유 LLM 슬롯은 Agent/기간 분석/감시가 함께 사용한다. 주기 다음 시각은 처리 완료 후 간격이다.

재시작하면 장치는 offline, 미완료 기존 질의는 실패로 정리한다. 활성 Job은 보존하고 만료는 정리한다.
보고 기반 pending은 재처리하되 완료 관찰의 알림은 중복 생성하지 않는다. periodic 중단/놓친 실행은
SERVER_RESTART_GAP/unknown으로 남기고 미래 시각을 잡는다. 옛 스마트폰 query는 재전송하지 않는다.
관리자 로그인 토큰/대화 참조는 메모리이므로 재로그인·명시 Job ID 지정이 필요하다.

## SQLite 잠금·WAL·백업/복원

현재 Database는 `sqlite3.connect(..., check_same_thread=False)`와 공유 `threading.Lock` 및 짧은
트랜잭션을 사용한다. 모델/네트워크 대기 중 DB 잠금을 잡지 않는다. 보고 원본·대기 COMMIT 후 ACK,
판정/정책/알림/소비 완료는 함께 COMMIT한다. Python 기본 busy timeout은5000ms다.

**WAL을 자동 설정하지 않는다.** 새 파일 DB는 기본 `delete` journal이며, 기존 WAL DB는 그 모드를
유지한다. 이번 작업에서 운영 PRAGMA를 바꾸지 않았다. 임시 DELETE/WAL 두 모드에서 SQLite backup API의
스냅샷과 복원 데이터 무결성을 확인했다. 실행 중 DB 파일 하나만 복사하면 WAL의 커밋 자료를 놓칠 수 있다.

아래는 실제 DB 경로를 확인한 후 실행하는 백업 명령이다. 적용 전에는 서비스를 정상 종료하고 실행한다.
SQLite backup API는 열린 WAL 자료도 포함한다. 저장 위치를 gitignored `data/` 안으로 제한하고 권한을 줄인다.

```bash
umask 077
.venv/bin/python - <<'PY'
import os, sqlite3
from datetime import datetime, timezone
from pathlib import Path
source = Path(os.environ.get('EDGE_VLM_DB_PATH', './data/edge_vlm.db')).resolve()
target = source.with_name(source.name + '.backup-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
with sqlite3.connect(source.as_uri() + '?mode=ro', uri=True) as src:
    with sqlite3.connect(target) as dst:
        src.backup(dst)
        assert dst.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        print('Backup integrity: ok')
PY
```

복원은 서비스를 멈춘 상태에서 백업을 **새 경로**로 복사하고 `EDGE_VLM_DB_PATH`를 그 경로로 바꿔
단일 worker로 시작한다. 기존 DB와 `-wal/-shm`은 롤백 자료로 보존하며 서로 다른 스냅샷을 섞지 않는다.
먼저 별도 환경에서 integrity_check, 장치/Job/알림 건수, 만료/재시작 처리 및 재로그인을 확인한다.
옛 버전은 새 스키마를 검증한 것으로 간주하지 말고, 코드와 DB 백업을 함께 롤백한다.
DB에는 보고 원문·감시 조건·알림 근거가 있으므로 백업도 같은 접근 제한과 보존 정책을 적용한다.

## 장애 대응과 외부 접속 인수

| 증상 | 확인·대응 |
|---|---|
| 알림이 없음 | active/시작·만료/장치/관찰 시각, confirmations/cooldown, 보고 수신 여부부터 확인. unknown을 false로 바꾸지 않음 |
| DEVICE_BUSY/MONITOR_BUSY | 같은 장치 또는 전체 동시 한도. 기존 현장 질의 완료를 기다리고 간격/Job 수 조정; 누락 회차를 자동 몰아 처리하지 않음 |
| DEVICE_OFFLINE/QUERY_TIMEOUT | 연결·토큰·hello와 기한 확인. 재접속 후 다음 회차를 사용하며 옛 질의 재전송 금지 |
| LLM_* unknown | 기존 모델의 /models·설정 모델·키·한도 확인. 민감한 상위 오류/관찰 원문을 로그에 남기지 않음 |
| 웹 연결 끊김 | 관리자 재로그인, SSE 재접속과 DB 재조회. 닫힌 동안의 알림은 이력에 남으며 외부 푸시는 없음 |
| database is locked | 중복 서버/수동 DB writer·디스크 확인. 단일 worker를 지키고 작업/백업 시점 조정; DB 삭제로 해결하지 않음 |

외부 배포는 HTTPS/WSS가 필수다. 운영 주소가 준비되면 다음을 별도 기록한다.

1. 인증을 켠 로컬8000 서버를 시작하고 ngrok 기존 계정 설정으로 `ngrok http 8000 --inspect=false --log=false`를 실행한다.
   요청 검사 UI에 Authorization/관찰/질문이 저장되지 않도록 inspect를 끄고 SDK/프록시 debug 로그도 끈다.
2. 공개 HTTPS 인증서 검증을 켠 브라우저에서 로그인한다. 익명/잘못된 Bearer로 Job·알림·SSE가401/403인지 확인한다.
3. 시험 장치를 `wss://<호스트>/ws/v1/devices/<등록ID>`로 연결한다. 토큰은 upgrade Authorization 헤더에만 둔다.
   누락/잘못된 토큰은 거절되고, 올바른 토큰은 hello/hello_ack·COMMIT 뒤 ACK까지 확인한다.
4. 실제 report→감시 알림→열린 웹 표시 및 fresh_frame query ACK/결과를 확인하고 재접속 중복·늦은 결과를 점검한다.
5. 접근/앱/프록시 로그·캡처에서 토큰·키·원문 질문·영상이 없는지 확인한다. 시험 결과에는 값이나 전체 헤더를 첨부하지 않는다.

이번 환경에서는 기존 터널이 확인되지 않아 위 외부 절차를 실행하지 않았다. Android event_code 불일치와
미확인 큐 항목은 외부 개발자가 명세에 맞게 수정·재전송 ACK 증거를 확보해야 한다. 운영 큐는 삭제하지 않는다.

## 한계와 후속 인수

보고/주기 사이의 사건, 카메라 시야 사각, 가림·조도·VLM 오탐/미탐이 있다. 서로 다른 관찰 시각도
프레임 독립성을 보장하지 않는다. 조건 결과는 의심 텍스트이며 현장 안전 보증이 아니다.
웹을 닫으면 실시간 화면 표시는 불가능하다. E-26의 조건부 SMS를 함께 등록한 감시는 웹을 닫아도 서버에서 발송을 요청하며, 실제 Android/SIM 인수는 별도다. OS Push/메일은 제공하지 않는다. 서버도 멈췄다면 미수신
사건을 복원할 수 없다. event_driven은 보고가 있어야 실행된다. 짧은 주기라고 상시 관찰이 되지 않는다.

현재 인증은 단일 관리자이며 그 관리자에게 등록 장치 전체를 허용한다. 소유자 경계는 검사하지만 별도
다중 관리자 계정/장치별 ACL 제품을 구현한 것은 아니다. 원문 대화 참조는 재시작·TTL·대화 초기화로 사라진다.
느린 모델은 공유 슬롯을 지연하며 DB 이력/대기/백업의 자동 보존 기간·용량 정리는 아직 없다.

후속 인수는 실제 Android/카메라/VLM, 외부 HTTPS/WSS, 운영 백업·복원/재시작, 이동통신 단절·장시간 부하,
실제 알림음과 현장 오탐/미탐 평가다. 이 증거가 확보될 때까지 M5와 외부 현장 인수를 완료로 표시하지 않는다.

## 2026-11-10 외부 인수 이슈: 화면 꺼짐 후 실시간 질의의 카메라 실패

상태: **외부 단말 검증 NOT RUN / 미해결**. 사용자는 화면이 꺼진 상태의 첫 질의가
CAMERA_UNAVAILABLE이고 화면을 켠 뒤에는 성공한다고 보고했다. 서버는 해당 실패를
단말 최종 결과로 보존한다. 이 기록만으로 화면/잠금/카메라 권한/서비스 원인을 확정하지 않는다.

저장소 Android 사본의 정적 확인(외부 구현 코드 수정 없음):

- MainViewModel.handleServerQuery는 captureSilentRearPhoto 실패 및 카메라 권한 부재 시
  이전 selectedImageBitmap이 없으면 CAMERA_UNAVAILABLE을 보낸다.
- 이전 bitmap이 있으면 같은 경로가 이를 대신 분석한다. captureTimestamp도 카메라 콜백보다
  먼저 설정하므로, 성공 상태/답변/시각만으로 이번 질의의 새 프레임 획득을 입증할 수 없다.
  이는 fresh_frame 계약의 외부 인수 점검 항목이며 서버가 이미지 내용을 받아 검증하는 방식으로 바꾸지 않는다.
- VlmForegroundService는 camera 타입 시작에 실패하면 dataSync 타입으로 대체하는 경로가 있다.
  실제 기기에서 어느 경로를 통과했는지는 미확인이다. 서버의 online은 카메라 가용성을 보장하지 않는다.

외부 개발자 재현/검증 항목:

1. 앱 화면 표시/화면 꺼짐/잠금 상태 각각에서 같은 fresh_frame 질의를 실행한다.
2. 비밀정보와 질문/영상 원문을 제외한 request_id·카메라 예외 유형/원인·카메라 권한·서비스 타입·앱 생명주기 상태를 대조한다.
3. 카메라 실패에 기존 bitmap을 성공한 새 촬영으로 반환하지 않는지, capture_timestamp가 실제 새 프레임 시각인지 검증한다.
4. 화면을 켠 뒤 같은 대화에서 `다시 해봐`로 재실행해 새로운 request_id·fresh_frame·실제 새 촬영을 확인한다.
   이전 실패 request_id의 상태는 그대로 failed여야 한다. 성공은 별도 새 요청에 기록한다.

서버 회귀는 합성 소켓으로 첫 CAMERA_UNAVAILABLE→명시 반복→새 fresh_frame 성공 및
이전 실패 상태 불변만 확인한다. 실제 화면 제어/카메라 복구·Android/APK 수정·실기기 인수는 E-04 외부 범위다.

사용자가 Android 앱의 기상 후 준비 대기를 별도 처리했다고 통보했다. 이 저장소의 추가 대기 변경은 제외했으며, 실제 앱 적용/실기기 검증은 여기서 수행하지 않았다.
