# 감시 Job 관리·보고/주기 기반 조건 평가·알림 UI·Agent Tool — J1~J6

근거: [단계별 실행 지시서 J1](codex_monitoring_jobs_stepwise_ready.md#j1--job-저장소-및-관리-api-구축),
[E-14](decisions.md#e-14-감시-job-j1-저장관리-api-2026-10-30-사용자-j1-실행-요청으로-채택).
요구사항 매핑: SRV-004/005/006, NFR-002/007. 기존 장치 P-01~P-15 통신 계약은 유지한다.

J1은 저장·관리 API, J2는 조건 평가, J3는 새 report/event의 평가·알림 DB 저장,
J4는 주기 fresh_frame 질의와 동일한 평가·저장을 구현한다.
`active`인 event_driven Job도 보고가 도착해야 평가할 수 있다. 상시 감시를 보장하지 않는다.
periodic_query도 촬영 시점 사이의 사건을 놓칠 수 있다. J5는 열린 관리자 웹의 알림 표시·읽음·상태 관리를 제공한다.
J6는 기존 Agent에 감시 Job 관리 Tool을 추가한다. 후속 E-26에서 조건부 SMS 액션을 지원한다. OS Push/메일은 제공하지 않는다.
J7의 [통합 결과·설정/배포·SQLite 백업·장애 대응·외부 인수 절차](monitor-acceptance.md)를 참고한다.

## API

기존 `/api/v1/auth/login`으로 받은 관리자 Bearer 토큰을 사용한다.
단일 관리자에게 모든 등록 장치 접근을 허용하는 기존 정책을 재사용한다.
별도 다중 사용자/장치 ACL을 구현한 것으로 간주하지 않는다.

| 방식 | 경로 | 응답 |
|---|---|---|
| POST | `/api/v1/monitor-jobs` | 새 등록 201, 동일 요청 재시도 200, Job 객체 |
| GET | `/api/v1/monitor-jobs` | `{"jobs":[...]}`; 기본 전체 상태, 최신 생성순 |
| GET | `/api/v1/monitor-jobs/{job_id}` | Job 객체 |
| POST | `/api/v1/monitor-jobs/{job_id}/pause` | paused Job 객체 |
| POST | `/api/v1/monitor-jobs/{job_id}/resume` | active Job 객체 |
| POST | `/api/v1/monitor-jobs/{job_id}/cancel` | cancelled Job 객체 |

목록 필터: `device_id`, `status=active|paused|expired|cancelled`, `limit=1..200`(기본50),
`offset>=0`(기본0). 직접 삭제 REST API는 없다. E-24 Agent의 확인된 목록 삭제는 지원하며
삭제된 Job은 목록/상세/변경에서 제외한다. 내부 Job·요청키·기존 이력은 보존한다(아래 삭제 절).
소유자가 다른 Job은 목록에 없고 상세/변경은404다. 인증 누락401, 잘못된 토큰403,
미등록 장치404, 잘못된 입력422, 요청 키 충돌/잘못된 상태 전이409다.
서비스 오류는 기존 인증 방식처럼 `detail.error_code/message`로 응답한다.
Pydantic 요청 검증 오류는 FastAPI의 표준422 `detail` 목록이다. WS 오류 코드는 추가하지 않는다.

생성 요청에는 필수 `Idempotency-Key` 헤더(영문/숫자/밑줄/하이픈 1~128자)를 지정한다.
같은 소유자의 같은 키+검증된 동일 입력은 기존 Job을 반환하고 새로 만들지 않는다.
같은 키의 다른 입력은409다. 키는 Job과 함께 영속하며 만료·취소 후 재시도도 기존 상태를 반환한다.
기본 시작 시각/상대 기간은 최초 등록 때 한 번만 계산한다. 재시도 때 시계를 연장하지 않는다.
명시한 시간대는 UTC로 정규화해서 비교하지만 서로 다른 기간 표현의 의미까지 통합하지 않는다.

```json
{
  "device_id": "phone001",
  "condition_text": "사람이 나타나면",
  "mode": "event_driven",
  "duration_text": "앞으로 3시간 동안",
  "confirmations": 2,
  "cooldown_seconds": 300
}
```

`periodic_query`는 위 요청에 `"mode":"periodic_query", "interval_seconds":60`을 사용한다.
E-30의 선택적 `query_prompt`(공백 아닌1~2000자)는 단말 VLM에 물어볼 관찰 질문이다.
`condition_text`는 관찰 결과를 평가할 서버 알림 조건으로 별도 유지한다.
예를 들어 통로 물체를5분 주기로3시간 관찰하려면 다음처럼 지정한다.

```json
{
  "device_id": "phone001",
  "mode": "periodic_query",
  "interval_seconds": 300,
  "duration_seconds": 10800,
  "condition_text": "통로에 물체가 감지됨",
  "query_prompt": "현재 화면에서 통로에 어떤 물체가 있는지 종류와 위치를 설명해 주세요. 없거나 판별이 어려우면 알려 주세요."
}
```

`query_prompt`는 `event_driven`에 지정할 수 없고, SMS 액션의 번호·본문도 포함할 수 없다.
미지정/null이면 기존처럼 조건 전체를 단말에 전송한다. null/미지정은 기존 중복키와 호환되며
같은 키에 질문을 추가하거나 바꾸면409다. 질문은 Job 조회와 Agent 등록 영수증에서 확인할 수 있다.
기존 Job은 원래 설명 요청이 저장되지 않아 자동 변환하지 않는다. 새 코드/프롬프트 배포 후
서버를 재시작하고, 기존 감시를 취소한 뒤 질문을 포함해 새로 등록한다.
5분마다 관찰해도 알림은 기존 연속확인/false_to_true/cooldown 조건을 따르며 매 회차 발행되지 않는다.

J4의 periodic_query는 주기마다 기존 WebSocket 질의를 사용한다. 오프라인인 등록 장치도 등록 가능하나
해당 회차는 DEVICE_OFFLINE/unknown 이력으로 남는다. 조회 응답의 next_run_at은 다음 예정 시각이다.

## 검증 및 시간 정책

- `device_id`는 정확한 등록 ID만 허용한다. 현장 번호/이름을 추측해 선택하지 않는다.
- `condition_text`는 공백 제외1~2000자. `mode` 필수. 알 수 없는 필드와 요청 `owner_id/status`는 거부한다.
- `expires_at`, `duration_seconds`, `duration_text` 중 하나를 지정한다.
  기간을 모두 생략하면 서버 기본24시간(`monitoring.defaults.duration_seconds`)을 적용한다.
  여러 기간을 함께 지정하거나 장치가 없거나 모호하면422이며 DB에 생성하지 않는다.
- `starts_at` 생략은 최초 등록 시각. 명시 시 과거는 허용하지 않는다.
  `starts_at/expires_at`은 시간대가 있는 ISO8601 문자열만 받는다(숫자 epoch/시간대 없는 시각 거부).
  UTC ISO8601로 저장·응답한다.
- 한국어 상대 기간은 `3시간`, `앞으로 3시간 동안`, `30분`, `60초`처럼 양의 정수와
  초/분/시간 한 단위만 받는다. Asia/Seoul의 시작 시각 기준으로 계산한다.
  `내일까지`, `잠시`, 복합·선택적 기간은 해석하지 않는다. LLM은 호출하지 않는다.
- 종료는 시작보다 늦고, 최초 등록 시각부터 정책 최대 기간 이내여야 한다.
  미래 시작을 지정해도 종료 한도를 연장할 수 없다. 기본 최대86400초(24시간).
- `periodic_query` 간격 기본30~3600초. `event_driven`에는 간격을 지정할 수 없다.
  모든 숫자 입력은 정수만 받으며 문자열/불리언을 정수로 변환하지 않는다.
- `confirmations` 기본2, 범위1~100. `cooldown_seconds` 기본300, 범위0~86400.
  `trigger_policy`는 `false_to_true`만 저장한다. J2에서 독립 호출 시 이 정책을 평가한다.
  최초 `last_condition_state=unknown`, `last_evaluated_at=null`이다.

환경변수는 시작 시 한 번 읽으며 변경 후 서버 재시작이 필요하다. `.env` 자동 로딩은 없다.

| 환경변수 | 기본값 |
|---|---|
| `EDGE_VLM_MONITOR_MIN_INTERVAL_SEC` | 30 |
| `EDGE_VLM_MONITOR_MAX_INTERVAL_SEC` | 3600 |
| `EDGE_VLM_MONITOR_MAX_DURATION_SEC` | 86400 |

잘못된 정수 문자열은 기본값을 쓰고, 0/음수는1로 제한한다. 최대 간격이 최소보다 작으면
최소로 올린다. `EDGE_VLM_REQUIRE_ADMIN_AUTH=false`는 로컬 개발 전용이며 이 경우
소유자는 고정 `local-dev`다. 인증을 생략한 서버를 외부에 노출하지 않는다.
인증 모드의 소유자는 서버 설정의 `admin:<관리자 이름>`이며 클라이언트가 선택하지 않는다.
관리자 이름을 바꾸면 기존 이름의 Job은 새 소유자의 목록에 나타나지 않는다.

## 영속성 및 상태 전이

기존 `Database` 초기화에 `CREATE TABLE/INDEX IF NOT EXISTS`를 추가한다.
`monitor_jobs`는 정책·상태·소유자·요청 키/해시를 저장한다.
`monitor_runs`는 관찰별 평가 이력용 구조(동일 Job/관찰 유일), `monitor_alerts`는
실행별 알림 구조(동일 실행 유일)다. J1은 두 테이블에 행을 만들지 않고,
J2 독립 호출은 runs에 판정과 알림 대상 여부만 저장한다. J3 보고 기반 호출은
상태·runs·alerts·monitor_observations 완료를 같은 트랜잭션으로 저장한다.
기존 devices/messages/queries/device_status를 수정·삭제하지 않는다.
J4 의존성 APScheduler==3.11.0을 `.venv`에 설치한다. 별도 마이그레이션 서버는 없다.
기존 서버를 재시작할 때 해당 DB에 추가된다.
운영 적용 전 서버를 멈춘 상태에서 SQLite 파일을 백업한다.

`active ↔ paused`, `active|paused → cancelled`, 기간 종료 시 `active|paused → expired`.
같은 상태 요청은 성공으로 재응답한다. cancelled/expired는 재개·변경할 수 없다.
서버 시작·관리 API 접근·J3 작업 순회 때 만료를 정리한다. 종료 시각 즉시 상태가
바뀐다고 보장하지 않지만 모든 실행/알림 전에 기간을 재검사한다.
상세/목록/상태 변경 전에 만료를 확인하므로 만료된 Job을 재개할 수 없다.
등록·중복 검사·상태 변경은 기존 공유 DB 잠금과 SQLite 트랜잭션을 사용한다.
기존 single worker 배포와 장치 시작 복구 동작은 유지한다.
`DELETE /api/v1/messages`는 기존 보고/질의만 지우며 Job을 삭제하지 않는다.

## J2 독립 조건 평가

`server/app/monitor_evaluator.py`의 `ConditionEvaluator`에 DB와 기존
`AnalysisService.lock`을 전달한다. `await evaluate(job_id, observation, authorization)`는
기존 관리자 인증·소유권을 재검증하고 판정 및 상태를 저장한다. J3 백그라운드는 아래의
영속 대기 항목을 검증하는 내부 호출 경로를 재사용한다. 새로운 REST/WS 엔드포인트는 없다.

관찰은 `Observation(observation_id, device_id, observed_at, text, person_count?, event_code?)`다.
`Observation.from_record(row)`는 저장된 report/event의 `id`를 `message:<id>`로 연결하고,
관찰 시각은 capture_timestamp → device_timestamp → received_at 순으로 선택한다.
메타데이터/시각/숫자 타입이 잘못된 입력은 검증 오류다. 입력이 유효하나 판정에 필요한 자료가
없으면 unknown이다. 미래/Job 기간 밖/다른 장치의 관찰과 시작 전·중지·취소·만료 Job은
판정 대상에서 제외한다. 같은 시각의 서로 다른 관찰도 독립 확인으로 세지 않는다.

결과는 `match="true"|"false"|"unknown"`, `evidence`, `reason`, `evaluated_at`,
`job_id`, `observation_id`, `device_id`, `observed_at`, `run_id`, `applied`, `duplicate`,
`should_alert`를 제공한다. `should_alert=true`는 **영속한 알림 대상 결정**이며 알림 생성/전송
완료가 아니다. J2 직접 호출은 알림을 생성하지 않고 J3/J4의 유효 실행 소비만 alerts를 저장한다.
같은 관찰 ID를 다시 호출하면 기존
판정·시각을 반환하지만 `duplicate=true, applied=false, should_alert=false`로 재발생을 막는다.
관찰 ID가 같으면 본문을 바꿔도 새 자료로 취급하지 않는다.

Python으로 바로 평가하는 명시적 조건:

- `person_count >= 2` 등 `>=`, `<=`, `==`, `!=`, `>`, `<`와 0 이상의 정수 비교.
- `event_code == smoke_suspected` 등 이벤트 코드 일치. 필드가 없는 보고는 unknown이며,
  다른 이벤트 코드의 false는 현재 코드 비교 결과일 뿐 연기 등이 실제로 없다는 의미가 아니다.
- `사람이 나타나면`, `사람이 있으면`, `사람이 보이면`은 person_count가 있을 때 `> 0`으로 비교한다.
  구조화 수량은 관찰 시야 안의 값이며 현장 전체의 실제 존재 여부를 보장하지 않는다.

그 외 자유 텍스트는 기존 `analysis.validate_configuration/new_client`와 JSON의 로컬 모델,
키 참조·옵션·시간 한도를 재사용한다. 모델 조회를 먼저 수행하며 슬롯 대기+호출을 합친
기한을 적용한다. 공유 슬롯은 호출자가 반드시 기존 분석/Agent의 잠금을 전달해야 한다.
조건·관찰 시각·본문을 JSON의 별도 필드로 전달하고, 시스템 지시에는 이 자료를 명령으로
실행하지 않으며 '보이지 않음'을 실제 부재로 단정하지 않도록 명시한다. Tool을 제공하지 않고
예상 밖 tool_calls/function_call도 거부한다. 응답은 엄격한 JSON 스키마와 원문 인용을 검사한다.
형식 오류/필드 중복/잘린 응답/인용 없는 true·false/연결·인증·모델·시간 오류는 unknown으로
기록한다. 예외 원문·입력 원문·키를 로그에 남기지 않는다. 취소는 전파하고 미완료 판정을
저장하지 않는다. 모델의 의미 판단 정확성이나 프롬프트 주입에 대한 완전한 방어를 보장하지 않는다.

| 입력/상태 | 연속 true 횟수 | 발생 잠금 | 알림 대상 |
|---|---|---|---|
| 초기 unknown → true | 새로운 관찰마다 증가 | 확인 횟수 도달 시 잠금 | cooldown 충족 시 첫 true 발생도 가능 |
| true 지속 | 확인 횟수까지 증가 | 기존 잠금 유지 | 동일 발생은 다시 대상이 되지 않음 |
| false | 0으로 초기화 | 해제 | 이후 재진입 가능 |
| unknown | 0으로 초기화 | 유지 | false처럼 재진입을 허용하지 않음 |
| cooldown 중 재발생 | 확인 횟수 유지 가능 | 아직 잠그지 않음 | 시간이 지난 뒤 **새 true 관찰**이 필요 |
| 같은/과거 관찰 시각 | 변경 없음 | 변경 없음 | unknown 이력만 저장, 적용하지 않음 |
| 일시정지/재개 | 0으로 초기화 | 유지 | 이전에 시작한 평가 결과는 무효화 |

cooldown은 마지막 알림 대상 결정 시각부터 평가 시각까지의 경과로 계산한다. 단순히 시간이
지났다는 이유로 알림을 발생시키지 않는다. DB의 연속 횟수·잠금·마지막 대상/관찰 시각은
재시작에도 유지된다. 최종 저장 트랜잭션에서 최신 상태와 상태 변경 세대를 확인하므로
LLM을 기다리는 동안 pause→resume가 완료되어도 그 이전 평가를 적용하지 않는다.
실행 이력과 상태 갱신은 같은 트랜잭션이며 중간 실패 시 함께 롤백한다.

J1 파일에 대한 추가 마이그레이션은 기존 컬럼을 검사한 뒤 누락된 컬럼만 `ALTER TABLE ADD COLUMN`한다.
jobs에 consecutive_matches/condition_latched/last_triggered_at/last_observed_at/evaluation_generation,
runs에 observed_at/should_alert/applied를 추가한다. 기존 행·상태·요청 키를 보존하며 재실행 가능하다.
평가 내부 컬럼은 J1 관리 API 응답에서 숨겨 기존 응답 구조를 유지한다.

## J3 보고 수신 연결·알림 저장

`Database.insert_message`가 report/event 원본과 해당 장치의 활성 event_driven Job별
`monitor_observations` 대기 항목을 한 트랜잭션에 넣는다. 수신 시간이 시작 이상·만료 미만이어야
대기 대상이다. 대기 저장에 실패하면 원본도 롤백하고 ACK하지 않는다. 같은 device_id/message_id
재수신은 기존 duplicate ACK이며 큐에 추가하지 않는다. 원본·대기 COMMIT 후 기존 ACK를
전송하고 worker를 깨운다. LLM 대기는 수신/ACK 경로에 없다.

`EventMonitor`는 lifespan에서 한 번 시작하고 종료 때 취소·대기한다. 처리 중 취소한 관찰은
pending으로 남으므로 같은 DB로 시작하면 새 report 없이 다시 처리한다. 알림이 이미
저장된 항목은 다시 만들지 않는다. 깨어남 신호가 사라져도 0.5초 간격의 대기 확인으로 복구한다.
이 작업은 보고 큐 소비자이며 APScheduler/정기 스마트폰 질의를 구현한 것이 아니다.

대기 테이블은 Job/원본 행 유일 키, 원본 message_id, 수신 당시 상태 변경 세대,
pending/done/skipped, 생성/완료 시각과 안전한 실패 코드를 저장한다. 기존 J1/J2 DB에
CREATE TABLE/INDEX IF NOT EXISTS로 추가한다. **J3 도입 이전 보고는 소급 감시하지 않는다.**
등록 전·시작 전·일시정지 중 보고도 대상이 아니다. 이전에 만들어졌으나 처리 전 상태가
변경된 대기 항목은 세대 불일치로 skipped다. 재개 후 새 보고부터 확인 횟수를 쌓는다.

단일 worker가 최대16개 ID만 읽고 한 건씩 FIFO 처리한다. LLM도 기존 AnalysisService.lock을
공유하므로 무제한 병렬 호출이나 보고별 메모리 task를 만들지 않는다. 백로그는 SQLite에
보존된다. 느린 모델은 다른 감시 판정도 지연할 수 있으며, 만료 전 처리되지 못하면
알림을 만들지 않는다. DB 보존 기간/용량 자동 정리는 추가하지 않았다.

Job 소유자와 장치는 큐와 DB에서 가져오며 관리자 토큰을 생성·위조하지 않는다.
내부 evaluate_event는 실제 pending 항목·원본 ID/장치·소유자·상태 변경 세대를 검사한다.
공개 관리 API와 J2 직접 호출의 인증은 유지한다. 여러 소유자의 Job도 각각 별도로
실행하며 alerts→runs/jobs 조인으로 소유자·장치·관찰 시각·근거를 확인한다.

최종 트랜잭션에서 active·미만료·세대·원본 존재를 다시 검사한다. 판정 이력/상태/발생 잠금,
alerts(run_id 유일), 대기 완료를 함께 저장한다. J2가 먼저 같은 관찰의 대상 결정을 저장한
경우에도 동일한 유효 큐를 통해 알림을 한 번 생성할 수 있다. 중간 DB 실패 시 전체 롤백하고
pending을 유지한다. 원본 이력 삭제나 처리 중 pause/cancel/expire/pause→resume가 발생하면
새 알림을 생성하지 않는다. 모델 오류/부족·잘못된 선택 필드는 unknown 이력과 실패 코드로
기록하며 false로 바꾸거나 자동 재추론하지 않는다. 새 관찰은 계속 처리한다.

J3의 DB 알림은 J5 조회/읽음 API와 웹에서 확인한다. `DELETE /api/v1/messages`는 기존 원본/질의만
지우며 Job·완료된 알림/평가 이력은 보존한다. 삭제한 원본의 pending 항목은 skipped로 정리한다.
운영 적용은 기존 SQLite 백업 후 단일 worker 서버 재시작이 필요하다. 실제 장치·모델 검증은
자동 Mock/TestClient 검증과 별도로 수행한다.

## J4 APScheduler 주기 재관찰

`APScheduler==3.11.0`의 [AsyncIOScheduler 3.x](https://apscheduler.readthedocs.io/en/3.x/modules/schedulers/asyncio.html)를
사용한다. [공식 3.x 운영 안내](https://apscheduler.readthedocs.io/en/3.x/userguide.html)의
max_instances/coalesce 규칙을 사용하며 4.x API와 섞지 않는다. Scheduler에는 메모리 dispatcher
하나만 등록하고, Job·예정 시각은 기존 SQLite가 원장이다. 별도 SQLAlchemy/Redis/프로세스는 없다.

lifespan에서 Scheduler를 한 번 시작하고 종료 시 진행 중 task를 취소·정리한 뒤 Scheduler를
종료한다. 중복 start/stop은 안전하며, 시작 실패 시 기존 event worker와 query sweeper도 정리한다.
dispatcher는0.5초마다 최대32개의 예정 Job을 확인한다. max_instances=1, coalesce=true,
misfire_grace_time=1로 dispatcher 중첩과 밀린 tick 누적을 막는다.

`monitor_jobs.next_run_at`을 추가하고 `monitor_checks`에 실행 ID/Job/세대/request_id/예정·시작·완료 시각,
running/ready/done/skipped/interrupted, 결과 텍스트/촬영 시각/오류를 저장한다. 기존 DB에는
ADD COLUMN/CREATE TABLE IF NOT EXISTS로 추가하며 기존 Job·이력·토큰을 보존한다.
관찰 ID는 query:<request_id>다. 이력과 알림의 기존 유일 키를 재사용한다.

- 즉시 시작 Job의 첫 질의는 등록 후 interval_seconds 뒤다. 미래 starts_at은 그 시각부터 시작한다.
- 스케줄러의 tick은0.5초마다 실행 대상만 확인한다. 실제 단말 질의 간격과 다르다.
  반복 실행 시작/완료 INFO 로그는 숨기며 APScheduler 경고/오류와 서버 장치·질의 로그는 유지한다.
- 다음 회차는 이전 회차의 질의·조건 평가가 끝난 시각부터 interval_seconds 뒤다.
  처리에 시간이 걸려도 같은 Job 호출이 쌓이지 않는다. 실행 중 next_run_at은 null이다.
- 장치별1건, 전체4건까지만 진행한다. 같은 장치가 이미 다른 감시를 처리 중이면 그 회차는
  DEVICE_BUSY/unknown으로 건너뛴다. 전체 상한은 MONITOR_BUSY/unknown이며 무한 대기하지 않는다.
- 기존 QueryService의 track_result=True 검사로 직접 관리자/Agent 질의가 진행 중인 장치에도
  새 감시 질의를 보내지 않는다. 기존 직접 REST 중복 질의의 장치 DEVICE_BUSY 응답 계약은 유지한다.
- 질의는 query_prompt를 사용하고, 미지정인 기존 Job은 condition_text 전체로 대체한다(E-30).
  capture_mode=fresh_frame과 기존 WS 경로는 유지한다. 서버 조건 평가는 계속 condition_text를 사용한다.
  timeout은 기존 EDGE_VLM_QUERY_TIMEOUT_DEFAULT_SEC(기본60초), Job 남은 기간, wire 최대120초 이내다.
  QueryService의 request_id/결과 메타데이터/terminal 상태 검증을 재사용하고 pending 메모리는 정리한다.
- 연결 끊김/DEVICE_BUSY/기한/카메라·VLM 오류는 unknown 실행 이력이다. 성공 답변은 촬영 시각과
  함께 J2 평가기를 사용하며 로컬 LLM 공유 슬롯/기한·근거 검증을 유지한다.
  질의 결과가 텍스트뿐이면 person_count 같은 수량을 임의 생성하지 않는다. 자연어 의미 판정이나
  필요한 구조화 필드 부족에 따른 unknown으로 처리한다.
- 판정 이력·조건 상태·알림·실행 완료를 같은 트랜잭션에 저장한다. 알림 저장 실패는 함께
  롤백하며 ready 관찰을 제한된 task로 재평가한다. 기기에 같은 질의를 재전송하지 않는다.

일시정지/취소/만료는 다음 실행을 막고 next_run_at을 지운다. 재개는 새 간격부터 시작한다.
dispatch lock 대기 뒤 발송 직전에 상태를 검사하고, 결과/의미 판정 완료 시에도 기간·세대를
검증하므로 pause→resume 뒤 이전 결과로 알림을 생성하지 않는다. 이미 발송한 장치 추론은
프로토콜에 취소 명령이 없어 계속될 수 있다. 해당 진행 요청은 기한 내 정리하고 새 알림은 막는다.

재시작 시 만료 Job을 정리하고 running/ready 실행은 interrupted/SERVER_RESTART_GAP으로 남긴다.
놓친 예정 시각이나 중단 실행은 unknown 관찰 공백 이력을 남기고 연속 확인 횟수를 초기화한다.
과거 질의는 재전송하지 않고 미래 일정만 복원한다. 누락 회차를 몰아서 재수행하지 않는다.
중단하지 않은 미래 일정은 유지한다. 정상 종료 시 pending 메모리를 지우고 로컬 미완료 query를
종결하며, 강제 종료 후에는 기존 startup reset이 미완료 query를 실패 처리한다.

**단일 Uvicorn worker는 필수다.** 여러 프로세스에서는 각 Scheduler가 서로 다른 메모리 소켓을
보게 되어 중복 실행·오프라인 오판이 생기므로 지원하지 않는다. 기존 실행 환경변수를 export하고:

```bash
.venv/bin/pip install -r server/requirements.txt
# 기존 EDGE_VLM_DB_PATH/관리자 자격·로컬 LLM 키 환경변수를 유지한다(.env 자동 로딩 없음).
.venv/bin/uvicorn server.app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

실제 Android/카메라/VLM 및 장시간 간격 정확도·모바일 재연결은 별도 인수 대상이다.
자동 검증의 실제 APScheduler+TestClient WS와 모의 LLM 성공을 실기기 검증으로 간주하지 않는다.
J5 웹 알림 표시·읽음과 J6 자연어 Job Tool은 아래와 같다.

## J5 관리자 알림·Job 관리 화면

관리자 로그인 후 Agent 채팅 아래의 **실행 중 감시 / 최근 감시 알림**을 사용한다.
Agent·장치 현황·기존 알람·기간 분석·직접 질의는 유지한다. 화면에 더미 Job/알림을 넣지 않는다.
등록된 Job이 없으면 빈 상태다. J5에는 Job 생성 폼이나 Agent Tool이 없으므로 등록은 기존
J1 API 또는 J6 Agent 채팅을 사용한다. 화면에는 별도 생성 폼을 추가하지 않았다.

- 감시 목록은 상태 필터와50건 단위 이전/다음 페이지를 제공한다. 장치명/연결 상태,
  감시 조건·방식, 브라우저 로컬 기준 시작/만료·다음 확인·Job ID를 표시한다. 활성 Job은 일시정지·취소,
  일시정지는 재개·취소가 가능하며 종결 Job은 변경 버튼을 표시하지 않는다.
- 취소는 확인 후 요청하고, 모든 변경은 서버 성공 응답 후 새 목록으로 반영한다.
- 일시정지/재개/감시 취소는 각 카드 상단에서 조작한다. 긴 Job ID는 접힌 상세에 보관하므로
  버튼을 쓰는 데 ID 입력이 필요하지 않다. 만료/취소는 이미 종료된 상태로 변경 버튼이 없다.
  진행 중 중복 클릭을 막고 실패/권한 오류를 성공으로 표시하지 않는다.
- 알림은 기본 **미확인만** 표시하며 배지에는 페이지 밖을 포함한 미확인 총수가 나온다.
  필터를 끄면 읽은 이력도 확인할 수 있다. 이전/다음과 최근 알림 버튼으로 전체 이력에 접근한다.
  각 알림은 Job/장치·관찰 시각·조건·근거·읽음 상태를 표시한다.
- 읽음은 SQLite에 저장하므로 다른 브라우저/재로그인에도 유지된다. 반복 읽음은 같은 read_at을
  반환한다. 조건/근거는 DOM textContent로 표시하여 HTML/스크립트를 실행하지 않는다.
- 데스크톱은 두 열, 모바일은 세로 배치하며 목록별 스크롤을 제공한다.
  오프라인 상태가 보여도 이미 저장된 감시·알림은 계속 조회할 수 있다.

| 방식 | 경로 | 내용 |
|---|---|---|
| GET | `/api/v1/monitor-alerts` | 소유자의 알림 목록·미확인 총수 |
| POST | `/api/v1/monitor-alerts/{alert_id}/read` | 소유자의 읽음 표시(반복 안전) |
| GET | `/api/v1/monitor-alerts/stream` | 관리자 전용 SSE 갱신 신호 |

목록 옵션은 unread_only(기본false), limit1~200(기본50), before_id다. UI는 기본true를 보낸다.
응답은 alerts/unread_count/has_more/next_before_id다. created_at DESC, alert_id DESC의
keyset이므로 같은 생성 시각에도 페이지가 중복되지 않는다. 커서는 현재 사용자 소유자의
알림 ID만 허용하고 읽음으로 필터에서 빠진 커서도 페이지 기준으로 사용할 수 있다.
행에는 device_name/connection_state, condition_text/mode, observation_id/observed_at,
evaluated_at/evidence/reason을 함께 제공한다. 다른 소유자의 행/커서는404이며 인증 누락401,
잘못된 토큰403이다. 새 사용자/장치 ACL은 만들지 않고 기존 단일 관리자 정책을 따른다.

웹은 fetch SSE에 기존 Bearer Authorization 헤더를 사용한다. EventSource의 URL 토큰이나
스마트폰 WS 경로를 사용하지 않는다. SSE는 최대1초 간격으로 소유자의 알림/읽음 변경을
확인하고 `data: {"type":"monitor_refresh"}` 신호를 보낸다. 웹은 현재 필터·페이지의 DB 상태를
다시 조회한다. 변경 없는 연결에는 keepalive 주석만 보낸다. 중복 신호는 전체 페이지 교체와
ID 중복 제거로 처리하며, 재접속마다 최초 신호를 보내 미수신 알림을 DB에서 복원한다.
이 스트림은 알림 본문을 임시 메시지로만 보관하는 큐가 아니며 DB가 원장이다.

끊기면2초 후 재접속하고, 기존5초 대시보드 갱신에서도 목록을 확인한다. Job 상태/장치 연결은
해당 갱신 또는 직접 조작 시 반영한다. 스트림 도중에도 권한·소유자를 검사해 철회 시 error로
종결한다. 로그아웃은 요청/스트림/재접속 타이머와 화면을 정리한다. 이전 로그인 요청과
필터 변경 전 응답은 현재 세션/조회 버전 검사로 새 화면을 덮지 못한다. 목록은 브라우저 캐시를
사용하지 않으며 새 감시 원문을 localStorage/sessionStorage에 저장하지 않는다.

**웹을 닫아도 서버가 실행 중이면 감시 알림은 SQLite에 저장된다. 실시간 화면 표시는 웹이
열려 있을 때만 제공한다. OS Push/FCM/문자/메일은 제공하지 않는다.** 브라우저를 다시 열고
로그인하면 DB의 미확인 이력을 조회한다. 새 REST/SSE 적용과 CSS/JS 캐시 갱신을 위해 서버
재시작·페이지 새로고침이 필요하다. DB 스키마/의존성은 J5에서 추가 변경하지 않았다.

수동 확인: J1 API로 등록한 Job이 목록에 나타나는지 확인 → 장치의 보고 또는 주기 질의 결과로
DB 알림 생성 → 열린 웹에 표시 → 읽음 처리 → 페이지 재열기/재로그인 후 미확인 이력 확인 →
일시정지/재개/취소 및 오프라인/기간 종료 표시를 확인한다. 자동 검증은 임시 데이터이며
운영 장치·LLM의 실제 감지 정확도를 입증하지 않는다.

## J6 기존 Agent의 감시 Job Tool

기존 AgentService/Tool Registry/native tool_calls를 유지하고 server/app/agent_monitor.py의
서비스 어댑터만 추가했다. 별도 Agent Loop/LLM Client/스케줄러/SQL 실행 경로를 만들지 않았다.

| Tool | 인자·결과 |
|---|---|
| create_monitor_job | J1 생성 필드(기본 mode=event_driven), 서버 생성 중복 키; 실제 DB Job 영수증 |
| list_monitor_jobs | device_id/status/limit1~20/offset; jobs/count/truncated/next_offset |
| get_monitor_job | 선택적 job_id; 현재 권한의 실제 상세 |
| pause_monitor_job | 선택적 job_id; 실제 paused 결과 |
| resume_monitor_job | 선택적 job_id; 실제 active 결과, 종결 상태 거절 |
| cancel_monitor_job | 선택적 job_id; 실제 cancelled 결과 |
| delete_monitor_jobs | 인자 없음; 서버가 전체/만료 범위 미리보기·같은 대화 확인 후 목록 제거. operation/count/stopped_count 반환 |
| list_monitor_alerts | unread_only(기본true)/limit1~20/before_id; 실제 알림·미확인 총수 |

도구는 J1 MonitorService와 J5 MonitorAlerts만 호출한다. owner_id/authorization/idempotency_key를
모델 인자로 받지 않으며 인증은 서버에서 전달한다. JSON 스키마의 알 수 없는 인자도 거부한다.
읽기 결과는 기존 입력 바이트 한도 안에서 페이지를 줄이고 truncated/다음 커서를 제공한다.
상태 변경/등록은 같은 task의 짧은 DB 트랜잭션으로 처리하여 취소된 작업 스레드의 늦은 쓰기를
만들지 않는다. 기존 Agent 반복/도구 수/실행 기한/입력 한도/로그 정책은 유지한다.

예시:

- “앞으로 3시간 동안 1번 현장에서 사람이 나타나면 알려줘.” → event_driven 실제 등록.
- “1번 현장을 1분마다 확인해서 통로가 막히면 2시간 동안 알려줘.” → periodic_query, 간격60초.
- “현재 실행 중인 감시 목록을 보여줘.” → 소유 Job 조회.
- “등록된 모든 감시 목록을 지워줘.” → 현재 관리자의 모든 Job 목록 삭제를 확인 요청.
- “만료된 감시 목록을 지워.” → 만료된 Job만 확인 요청.
- 삭제 확인 뒤 “네, 삭제해줘.” → 확인 당시 대상만 목록에서 제거, 실행 중/일시정지는 종료.
- “방금 등록한 감시를 일시정지해 줘.” / “그 감시를 다시 시작해 줘.” → 같은 대화의 Job 참조.
- “1번 현장 감시를 취소해 줘.” → 변경 가능한 대상이 하나일 때만 취소. 여러 개면 임의 선택하지
  않으며 웹 감시 목록에서 조건을 확인해 해당 항목의 감시 취소 버튼을 사용할 수 있다.
- “사람이 나타나면 알려줘.” → 장치·종료 기간을 질문하고 생성하지 않음.

일반 감시 등록도 원문에서 유일한 등록 장치와 명시한 기간이 확인되면 create_monitor_job을
지정한다. 모델이 장치 목록을 먼저 조회해도 실제 생성 도구를 호출할 때까지 지정을 유지한다.
대상 device_id는 확인한 장치로 제한하고 실제 서비스가 기간/간격/권한을 다시 검증한다.
등록 도구가 실행되지 않으면 성공으로 표시하지 않는다. 이 처리는 조건부 SMS 없는 일반 등록에도
적용되며, 문자 지시가 없는 감시에 SMS 액션을 추가하지 않는다. 모델 응답 자체가 지연되는 경우에는
기존 실행 기한이 계속 적용된다.

명시한 생성 대상은 실제 등록 장치의 정확한 ID·고유 이름·기존 phoneNNN의 유일한 번호 대응으로
확인한다. 장치 생략은 E-19/E-26/E-27의 2026-11-09 사용자 지정에 따라 현재 연결된 모든 장치를
대상으로 각각 등록한다. 미등록·모호한 명시 대상을 자동 대체하거나 임의 기간을 만들지 않는다. 상대 기간은
현재 사용자 지시의 “앞으로 N시간/분/초”, “N시간/분/초 동안”, 간격은 “N단위마다/간격”을 검사한다.
명확한 시간대 포함 ISO 종료도 가능하다. 한국어 수사/복합·모호한 기간은 재입력을 요청한다.
Agent의 미래 시작 지정은 지원하지 않으며 필요하면 J1 API에 starts_at을 명시한다.
현재 요청의 기간·간격/장치와 모델 인자가 다르면 쓰지 않는다. 기존 J1 최대 기간/간격 정책도 적용한다.

변경할 Job ID는 사용자 명시 ID, 같은 대화의 검증된 최근 참조, 또는 지정 장치의 유일한 변경
대상으로 제한한다. 여러 Job 중 모델이 임의로 골라 전달한 ID는 허용하지 않는다. 부정/인용/예시
지시나 조회 자료 속 명령은 변경 권한이 아니다. 명령 해석은 제한된 한국어 지시 검증이며
모든 자연어 표현을 이해한다고 보장하지 않는다. 애매하면 명시적 장치/기간/Job ID를 요청한다.

모두/여러 대상 또는 명시한 다수 ID의 변경은 최대8개의 소유 Job 목록을 보여 확인을 요청한다.
이 한도는 기존 취소/일시정지/재개에 적용한다. E-24 목록 삭제는 아래 규칙을 따른다.
바로 다음 같은 인증·대화의 명시적 동의만 그 고정 목록을 허용한다. 다른 작업 동의/거절/중간
다른 질문/새 대화는 승인이 아니다. 확인 후 생성된 새 Job은 대상에 포함하지 않는다.
일부만 처리하면 실제 처리한 ID와 남은 ID를 표시한다. native 모델이 도구를 실행하지 않거나
검증/서비스가 실패하면 성공이라고 답하지 않는다. 생성·변경 영수증은 모델의 주장 대신 실제
DB 결과의 job_id/device/mode/condition/expires_at/status로 구성한다.

기존 POST /api/v1/agent에 선택적 conversation_id/turn_id(UUID)를 추가했다. UI는 대화마다
conversation_id, 질문마다 turn_id를 페이지 메모리에서 생성한다. 서버는 인증 주체+인증 토큰의
해시+대화 ID로 최근 Job ID/확인 대상만30분 TTL·최대128개 LRU로 보관하며 원문 대화는 저장하지
않는다. 서버 재시작/만료 시 “그 감시”는 다시 지정해야 한다. 같은 turn_id 생성 재호출은 J1
idempotency로 같은 Job을 반환한다. 다른 도구 인자에 같은 키를 쓰면 충돌로 거절한다.

새로고침·대화 지우기·로그아웃은 새 conversation_id를 사용한다. 서버에는 이전의 원문 대화나
권한 없는 사용자 참조를 넘기지 않는다. 이전 기록/현재 상황 질문은 독립 요청이다.
새 Tool 결과는 Agent 출처와 J5 목록 갱신에 표시한다. 실제 감시 실행은 J3/J4가 담당하며
Tool 내부에서 카메라/WS를 직접 호출하지 않는다. J6가 지원하는 “알려줘”도 DB 이력과 열린 웹
목록 표시다. 별도 등록한 조건부 SMS는 후속 E-26 정책을 따르며 OS Push/메일은 제공하지 않는다. 실제 Qwen의 선택·인자 정확성 및 프롬프트 주입 완전 방어는
보장하지 않는다. J7 종합 인수·실기기 검증은 별도다.

## 검증 명령

```bash
.venv/bin/python -m pytest server/tests/test_monitor_jobs.py -q --tb=short
.venv/bin/python -m pytest server/tests/test_monitor_evaluator.py -q --tb=short
.venv/bin/python -m pytest server/tests/test_monitor_events.py -q --tb=short
.venv/bin/python -m pytest server/tests/test_monitor_periodic.py -q --tb=short
.venv/bin/python -m pytest server/tests/test_monitor_alerts.py -q --tb=short
.venv/bin/python -m pytest server/tests/test_agent_monitor.py -q --tb=short
.venv/bin/python server/tests/agent_ui_browser.py --monitor
.venv/bin/python server/tests/agent_ui_browser.py
.venv/bin/python -m pytest server/tests/ -q --tb=short
git diff --check
```

테스트는 임시 DB와 MockTransport를 사용한다. 실제 Android/로컬 LLM/운영 서버 연동 결과와 구분한다.
실행 결과는 [PROGRESS.md](../PROGRESS.md)에 기록한다.

기존 로컬 LLM이 실행 중이고 Chromium이 설치된 환경에서는 다음 명령으로 실제 연동을 재현한다.
키는 숨김 입력으로 받아 테스트 프로세스 메모리에서만 사용한다. 임시 서버·DB·합성 WS 장치를
사용하며 운영 DB나 외부 Android는 사용하지 않는다. 기본 시나리오는 자연어 생성/조회/참조 변경,
보고 기반 의미 판정 알림, 실제 60초 주기 질의와 알림, true/false/unknown 및 실제 웹 채팅이다.

```bash
.venv/bin/python -m server.tests.live_monitor_agent
.venv/bin/python -m server.tests.live_monitor_agent --browser-only --acceptance --trace
```

`--references-only`는 생성/목록/참조 변경만 실행한다. `--browser-only`는 취소된 이력 2개가 있는
상태에서 실제 웹 변경 흐름을 재현한다. 함께 쓰는 `--acceptance`는 실제 SSE/DOM 알림·읽음과
브라우저 종료 중 알림 누적·재개방 시 보존/중복을 추가 검증한다. `--trace`는 도구 이름·인자 필드명·오류 코드·tool_choice만
출력한다. 서버가 단일 대상을 검증한 변경 명령은 native 호출에 해당 도구를 지정한다.
모델이 사전 조회를 반환하면 기존 호출/시간 한도 안에서 변경 도구가 호출될 때까지 지정을 유지한다.
실행 시 소유권과 대상·상태를 다시 검증한다. 모호한 대상이나 다른 대화의 참조는 강제하지 않는다.

## E-24: 감시 목록 삭제

“등록된 모든 감시 목록을 지워줘” 또는 “만료된 감시 목록을 지워”를 입력하면
delete_monitor_jobs가 서버에서 범위와 건수를 확인한다. 모델이 조회만 하고 종료하지 않도록
이 native 도구를 실제 호출하게 한다. 인자는 없으며 범위는 현재 사용자 요청에서만 정한다.
장치를 명시하면 해당 장치로 한정한다. 제외 조건/다른 상태 혼합/불명확한 대상은 변경하지 않는다.

확인 질문 후 같은 인증·대화에서120초 안에 “네, 삭제해줘”, “그래, 지워”, “응, 지워줘” 또는
“네”/“그래”라고 답하면 확인 당시
대상만 목록에서 제거한다. 전체 범위는 실행/시작대기/일시정지 감시를 종료하고, 만료 범위는
만료된 감시만 대상으로 한다. 확인 후 새로 등록되거나 만료된 항목은 추가하지 않는다.
다른 요청/거절/취소 확인/새 대화/로그아웃/서버 재시작으로 삭제 확인을 대신할 수 없다.
최대1000건이며 초과 시 범위 축소를 안내하고 부분 삭제하지 않는다. 없는 대상은0건으로 안내한다.

삭제는 deleted_at 표식이다. 목록·상세·상태변경에서 제외하고, 활성/일시정지는 cancelled,
next_run_at=null, evaluation_generation 증가로 실행과 늦은 판정 적용을 막는다.
종결 상태는 바꾸지 않는다. 기존 알림·보고·질의·평가 이력과 내부 Job/등록 중복키는 보존한다.
같은 등록 키를 재전송해도 삭제된 감시를 되살리지 않으며409를 반환한다. 실제 이력의 물리 삭제와
`DELETE /api/v1/messages`는 이 기능과 별개다. 새로운 직접 삭제 REST 경로는 추가하지 않았다.

결과는 operation=`preview | empty | deleted`, count, stopped_count로 구분한다.
preview는 삭제 완료가 아니다. 실제 deleted 결과만 영수증으로 표시하고 웹 감시 목록을 갱신한다.
삭제 요청에서 모델이 목록 조회 후 삭제 도구를 생략하고 일반 답변으로 끝내면, 서버가 기존
삭제 서비스를 호출해 원문 범위와 확인 계획을 다시 검증한다. 미확인 요청은 미리보기만 표시하며
같은 대화120초·고정 대상·권한과 도구 호출 한도는 유지한다. 모델의 ‘삭제했다’는 문장은 승인이나 결과로 쓰지 않는다.
이 기능 배포에는 서버/프롬프트 재시작과 웹 새로고침이 필요하다. 실제 운영 목록 삭제는 사용자가
화면에서 대상과 건수를 확인한 뒤 실행하며 개발 검증은 임시DB/모의LLM으로 수행했다.

## E-26: 감시 조건부 SMS

다음처럼 감시와 문자 지시를 함께 요청한다. 아래 번호는 합성 예시다.

> phone001을 1분마다 30분 동안 사람이 존재하는지 확인하는 감시 작업을 등록해줘. 사람이 감지되면 010-0000-0000으로 '사람이 발견되었습니다.' 라고 문자를 보내줘.

Agent는 즉시 문자를 보내는 대신 `create_monitor_job`에 `sms_action`을 저장한다.
문자 본문을 따옴표로 지정하면 그대로 사용한다. 따옴표 없이 내용의 뜻을 지정하면 Agent LLM이
뜻을 보존한 문장으로 작성하며, 본문을 생략하면 사용자가 요청한 장치·감시 조건을 바탕으로 짧은 알림 문장을 작성한다.
단일 수신번호나 감시 조건이 없거나 모호하면 되묻고, SMS 설정 없이 감시만 등록하지 않는다.
예를 들어 아래 두 요청도 같은 조건부 SMS 등록 경로를 사용한다(가상 번호).

> 1분마다 30분 동안 phone001에서 사람이 발견되면, 010-0000-0000으로 사람이 발견되었다는 문자를 보내는 감시를 등록해.
>
> 1분마다 30분 동안 phone001에서 사람이 발견되면 알려주는 감시를 등록해. 감시 알림이 발생하면 010-0000-0000으로 문자를 보내줘.

첫 요청의 본문은 '사람이 발견되었습니다.'처럼 의미를 보존해 작성하고,
두 번째 요청은 'phone001에서 사람이 발견되었습니다.'처럼 장치·조건을 알리는 문장을 작성할 수 있다.
구체적인 비인용 문구는 LLM이 작성하며, 현재 이미 발견했다는 답변으로 대체하지 않는다.
작성한 본문은 등록 시 고정 저장한다. 이후 매 알림에서 새로 생성하거나 관찰 자료의 발송 지시를 따르지 않는다.
발송 장치를 따로 지정하지 않으면 감시 장치에서 발송한다. 다른 장치를 쓰려면
`발송 장치: phone002`처럼 명시한다. 등록 시 해당 장치가 접속하여 `sms_v1`을 승인한 상태여야 한다.
SMS 설정이 유효하지 않을 때 문자 없는 감시만 등록하는 방식으로 대체하지 않는다.

기존 관리자 인증 생성 API도 다음 선택 필드를 받는다. 기존 `Idempotency-Key`가 필요하다.

```json
{
  "device_id": "phone001",
  "condition_text": "사람이 존재함",
  "mode": "periodic_query",
  "interval_seconds": 60,
  "duration_seconds": 1800,
  "sms_action": {
    "device_id": "phone001",
    "to": "010-0000-0000",
    "text": "사람이 발견되었습니다."
  }
}
```

연속 감지 횟수는 `runtime-config.json`의 `monitoring.defaults.confirmations`를 사용한다.
이는 `config.json`의 LLM 설정과 별개이며 기존 환경변수 override가 우선한다.
Agent의 조건부 SMS 등록에서는 모델이 전달한 임의 횟수 대신 이 설정을 적용한다.
기존 Job에는 생성 당시 정책이 보존되며 설정 변경 후에는 서버 재시작과 새 등록이 필요하다.
관리 API에서 명시한 `confirmations`/`cooldown_seconds`는 기존 API 계약대로 처리한다.
어느 경로에서도 웹 알림과 SMS는 같은 Job의 같은 판정을 사용한다.

웹 감시 알림이 DB에 생성되는 트랜잭션에서 SMS 작업도 한 건 기록한다.
서버의 별도 비동기 소비자가 COMMIT 후 발송을 요청하므로 실제 명령 전송에는 짧은 처리 지연이 있다.
웹을 닫아도 서버가 실행 중이면 발송을 요청한다. 계속 true인 동안 매분 보내지 않고,
false로 발생 잠금이 해제된 뒤 다시 연속 확인 및 cooldown 조건을 충족해야 다음 발송 대상이 된다.
동일 알림은 중복 관찰·동시 처리·재시작으로 재발송하지 않는다.

발송 시작 기한은 알림 생성 후 60초와 Job 종료 중 빠른 시각이다.
발송권을 얻기 전에 일시정지·취소·삭제·만료되거나 상태 세대가 바뀐 작업은 건너뛴다.
이미 장치에 전달된 문자를 회수하지는 못한다. 오프라인·미지원·busy·한도 초과는 해당 알림의
미발송 사유로 남고 나중에 몰아서 전송하지 않는다. 기존 즉시 SMS와 발송 한도를 공유한다.
전송 여부가 불확실하면 `unknown`으로 남기고 자동 재시도하지 않으며, 늦은 실제 결과는 반영한다.

조회 결과의 `sms_action`은 발송 장치와 마스킹 번호만 제공한다. 전체 번호·본문은 도구 출처나
평가 LLM 자료로 반환하지 않는다. 감시 목록에는 설정 여부, 최근 감시 알림에는
`sms_status`/`sms_error_code`/`sms_request_id`에 따른 처리 결과를 표시한다.
`pending`/`accepted`는 결과 대기이고 `sent`도 수신자 도착·열람 보장은 아니다.
이 기능이 상단 알람 현황·배너·소리를 추가로 작동시키지는 않는다.

서버 재시작 시 additive DB 변경과 프롬프트가 적용되며 웹 새로고침이 필요하다.
기존 감시에 SMS 액션을 소급 추가하지 않는다. 기존 `sms_v1` wire를 재사용하므로
Android 변경은 요구하지 않지만 실제 Android/SIM/통신망 발송 인수는 별도다.


### 장치 생략 시 연결 장치 전체 등록 (2026-11-09)

E-19/E-26/E-27 보완의 사용자 지정에 따라 감시 등록에서 장치를 생략하면 최초 대상
확인 시점의 온라인 장치 목록을 고정해 장치별 Job을 생성한다. 각 장치에 기존 조건·기간·
명시 간격·SMS 검증을 적용하고 등록 키를 장치별로 구분한다. 후속 접속은 추가하지 않는다.
명시 대상은 기존 검증을 유지한다. 일부 실패/한도 소진은 미등록 장치를 표시하며,
등록을 완료한 Job을 성공으로 표시하고 나머지까지 성공했다고 답하지 않는다.
전화번호로 조건 발생 시 알려달라는 지시도 조건부 SMS이며 단순 번호 언급은 해당하지 않는다.
기본 event_driven/confirmations/cooldown·번호 권한·발송 지원·원장/중복 방지 정책은 유지한다.


### 사람 출현 알림의 한정 형식 (2026-11-09)

`앞으로 10분 동안 사람이 나타나면 알려줘. 010-0000-0000으로 알려줘`처럼 문장 전체가
명확한 사람 출현 알림이면 모델 없이 기존 생성 서비스로 처리한다. 지정 기간과 단일 번호를
그대로 사용하고 `사람이 존재함` 조건 및 기존 정책에 따른 SMS 본문을 구성한다. 장치 생략은
현재 연결 전체, 간격 생략은 event_driven이며 새 촬영 주기를 만들지 않는다. 부분 성공·
권한/발송지원·기본 확인횟수/한도·중복키는 기존 정책을 따른다. 다른 형태는 기존 모델 경로다.


한 문장 형태 `앞으로 10분 동안 사람이 나타나면 010-0000-0000으로 알려줘`도 같은
직접 등록 형식이다. 조건과 번호 사이의 첫 `알려줘`는 선택 사항이며 마지막 알림 명령은 필수다.


`앞으로 3시간 동안 1번 현장에서 사람이 나타나면 알려줘`처럼 대상이 명시되어도
등록 ID·고유 이름·번호 별칭으로 전체 대상을 확인하여 모델 없이 등록한다. 대상 절은
기간 앞/뒤에 올 수 있다. SMS 유무는 대상 선택과 별개이며, 미등록/모호한 대상을
다른 온라인 장치로 바꾸지 않는다. 기존 기간/발송지원/중복키 검증을 유지한다.


감시 등록/상태 변경·목록/알림 답변의 만료/관찰 시각도 요청 timezone으로 표시한다.
웹 요청은 현재 브라우저 시간대를 사용하며, 원장과 API의 ISO 시각은 원래 값으로 보존한다.

## E-35: 확인 여부와 무관한 감시 알림 내역 삭제

`최근 감시 알림 내역을 다 삭제헤줘` 또는 `최근 감시 알림 내역을 다 삭제해줘`를 입력하면
현재 관리자의 확인/미확인 알림 전체 건수를 먼저 안내한다.
`'최근 감시 알림' 에 있는 목록 모두 지워`, `최근 감시 알림에 있는 목록 모두 지워`,
`모든 감시 알림을 삭제해`도 같은 요청이다. 패널 이름만 인용한 경우는 대상으로 인식하며,
지시문 전체를 인용한 설명/문자 본문은 삭제 명령으로 처리하지 않는다. `삭제해/지워`의
단독 명령형과 `삭제해 주세요/지워줘`의 정중형은 같은 의미다. 최근 패널의 첫 페이지만이 아닌
전체 저장 이력이며, 수치 기간을 붙인 요청을 임의 전체삭제로 해석하지 않는다.
같은 대화에서120초 안에 `네, 삭제해줘` 또는 `그래, 전부 지워`로 확인하면 미리보기 당시
대상만 목록에서 제거한다. 이후 새 알림은 보존한다. 거절/다른요청/만료/다른대화는 확인이 아니다.

감시 Job/평가·알림/SMS 내부 원장은 유지하고 알림에 deleted_at을 기록하여 목록/미확인수에서
제외한다. 따라서 감시는 계속 동작하고 중복방지/기존 SMS 액션은 재실행하거나 취소하지 않는다.
최대1000건이며 초과 시 실행하지 않는다. 기존 소유자 범위/인가를 적용하고 추가 컬럼은
MONITOR_EVALUATOR_COLUMNS로 이전 DB에도 반영한다. 새 REST/장치 WS 타입은 없다.
삭제된 항목의 읽음은404이며 소유자 커서는 원래 정렬 위치를 유지한다. SSE로 다른 열린 웹도 갱신한다.
Agent sources의 delete_monitor_alerts는 서버 처리 영수증으로 모델이 호출할 쓰기 도구가 아니다.
