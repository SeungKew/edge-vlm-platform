# Edge VLM — M2 (FastAPI + SQLite + 가상 장치 + 관리자 웹 UI)

M2까지 구현됨: M1(서버·DB·가상장치·P-01~P-15) + 동일 프로세스 제공 관리자 UI (`/`).
M3(Android)·M4(카메라/로컬 VLM)는 다른 개발자가 이미 구현했으며 **본 프로젝트의 구현 범위에서 제외**한다(E-04). 이 저장소는 서버·DB·가상 장치·관리자 웹 UI 및 외부 구현체와의 연동 검증을 담당한다. 외부 Android/VLM의 연동 검증과 M5(현장 시험)는 미실행 상태다. 통신 계약은 `docs/edge_vlm_websocket_protocol_v1.0.md`가 최우선.

## 요구사항→테스트 매핑 (원문 ID 그대로)

| 영역 | 구현 | 테스트 |
|---|---|---|
| SRV-001 장치 인증·접속 (P-01/P-02/P-13/P-15) | `server/app/main.py` WS 핸드셰이크, `db.py` 토큰 해시 검증 | `test_P01/P02/P13/P15` |
| SRV-002 검증·ACK·중복제거 (P-03/P-04/P-05/P-12) | `protocol.py` envelope/payload 검증, commit 후 ACK | `test_P03/P04/P05/P12` |
| SRV-003 비동기 질의 (P-06~P-10/P-14) | `POST 202` + WS `query` + `GET` 폴링, 0.5s 타임아웃 스위퍼 | `test_P06~P10/P14` |
| SRV-004 조회 | `GET /api/v1/devices`, `GET /api/v1/reports` | P-01/P-03/P-05에서 함께 검증 |
| SRV-005 재시작 복구 (P-15) | lifespan 시작 시 offline 초기화 + 미완료 질의 실패 처리 | `test_P15_restart_resets` |
| SRV-006 관리자 인증 | `POST /api/v1/auth/login` 단일 관리자 토큰 | `test_admin_auth_required` |
| AND-005~008 (가상) | `simulator/virtual_device.py` + 영속 미확인 큐 (P-11) | `test_simulator.py`, `test_P11` |

판단 기록: 미등록 `device_id` 질의는 명세에 코드가 없어 `404 + DEVICE_OFFLINE`로 응답 (오프라인은 `409`).

## 실행

```bash
python3 -m venv .venv && .venv/bin/pip install -r server/requirements.txt
cp .env.example .env   # 값만 예시, 실제 토큰 금지

# 장치 프로비저닝 (토큰 평문은 1회 출력, 서버는 해시만 저장)
EDGE_VLM_DB_PATH=./data/edge_vlm.db .venv/bin/python -m server.app.provision --device-id phone001

# 서버 (단일 worker 고정)
EDGE_VLM_DB_PATH=./data/edge_vlm.db EDGE_VLM_ADMIN_USERNAME=admin EDGE_VLM_ADMIN_PASSWORD=<pw> \
  .venv/bin/uvicorn server.app.main:app --host 127.0.0.1 --port 8000 --workers 1

# 가상 장치 (별도 터미널)
.venv/bin/python -m simulator.virtual_device --server ws://127.0.0.1:8000 \
  --device-id phone001 --token <TOKEN> --reports 2 --event
# 질의 모드: --mode normal|camera-fail|vlm-fail|busy|always-busy|slow|no-ack|no-result|no-hello
```

자동 생성 장치 토큰은 읽고 입력하기 쉬운 소문자 단어 4개 + 4자리 숫자 3묶음이다.
형식 예시(실제 토큰 아님): `apple-river-cloud-tiger-4827-1936-8052`.
단어/숫자는 `secrets` 난수로 선택하며 DB에는 해시만 저장한다.
기존 `--token` 직접 지정 옵션도 유지한다. 같은 장치 ID로 다시 프로비저닝하면 기존 동작대로 토큰이 교체된다.

질의 예: `POST /api/v1/auth/login` → 토큰으로 `POST /api/v1/devices/phone001/queries`
`{"prompt":"...","timeout_sec":60}` → `202 {request_id}` → `GET /api/v1/queries/{id}` 1초 폴링.
브라우저 UI: 서버 기동 후 `http://127.0.0.1:8000/` 접속 → 로그인 → 장치 선택/질의/이력 조회.
(UI는 M1 REST 그대로 사용, 세션 대신 sessionStorage Bearer 토큰. 배터리/카메라/VLM 상태는 M1 미수집으로 `-` 표시.)

M2 확장(2026-10-19, `docs/decisions.md` E-01~E-03) 및 v0.2 관제 개편:
- 이력 페이징: `GET /api/v1/reports` 선택 파라미터 `before_id`(키셋 커서). "이전 기록 더 보기", 행 클릭 상세 모달.
- 이력 전체 삭제: `DELETE /api/v1/messages`(관리자 인증) — 보고/이벤트·질의 이력 삭제, 장치/토큰 보존. "삭제" 타이핑 확인. 되돌리기 불가.
- **관제화면 (v0.2)**: 한 화면 구성 — 상단바(온라인 현황·알람 배지·경고음 토글·전체화면), 장치 카드 그리드(배터리/카메라/VLM 스냅샷), 실시간 질의 패널, 통합 타임라인(신규 행 하이라이트), critical 이벤트 시 빨간 배너+Web Audio 경고음. devices 5s·타임라인 5s·질의 1s REST 폴링(브라우저↔서버 REST 유지, 배경 탭 중단า).
- E-03 스냅샷: `status` 최신값을 `device_status` 테이블에 저장(재시작에도 유지), `GET /api/v1/devices`에 선택 필드 `status` 추가. WS·재전송 정책 불변.
- **v0.2.1 (2026-10-19)**: 타임라인 시각 절대시각 `MM-DD HH:mm:ss`(로컬, 풀 ISO 툴팁), warning/critical **미해제 알람 패널** — 관리자가 개별 ✕/모두 해제할 때까지 화면에 고정(localStorage 영속 + 최근 50건 이력 복원, 복원분은 경고음 없음). warning 1음·critical 3음.
- **v0.2.2 (2026-10-19)**: 질의·답변 좌우 분할(모바일 세로 스택). 답변은 고정 높이 창에서 내부 스크롤 → 카드 높이 불변으로 타임라인이 밀리지 않음. 성공 시 상태 문구 없음(실패/진행 메시지는 유지), 새 답변은 창 상단부터.
- **v0.2.3 (2026-10-19)**: 실시간 질의 카드를 타임라인과 같은 전체 폭 행(장치현황+알람 아래)으로 확장, 답변 창 180px로 컴팩트화.
- **v0.2.4 (2026-10-19)**: 답변 창을 카드 최상단(제목 줄 높이)까지 올림 — 제목을 입력 열 안으로, 답변 열은 그리드 1행부터 2행 병합. 상단 빈 공간 제거(좁은 화면은 세로 스택 유지).
- **v0.2.5 (2026-10-19)**: 상단바 우측에 현재 시각 시계(`10-19 18:52`, 분 단위, 브라우저 로컬). 진입·5초 폴링·배경 탭 복귀 시 갱신, 서버 왕복 없음. `poll-info`의 "갱신" 시각과 혼동 없도록 분리 배치.
- **2026-10-29**: 장치 현황의 최근 보고·이벤트 미리보기를 최대 3줄로 제한하고 넘친 내용은 말줄임표로 표시. 클릭 또는 키보드로 타임라인과 동일한 상세 팝업에서 전체 내용 확인.
- **2026-10-29 보완**: 미리보기의 높이 상한을 명시하고 CSS/JS 파일 주소에 버전을 추가해 이전 캐시와 분리. Chromium의 데스크톱·태블릿·모바일 폭에서 3줄 제한과 상세 팝업 검증.
- **2026-10-29 타임라인 수정**: 초기 조회와 신규 묶음 추가 시 최근 수신 내용이 위에 오도록 역전 오류 수정. 이전 기록은 아래에 이어 붙이고 장치 카드도 최신 내용을 유지.
- **2026-10-29 상태 문구**: 장치 상태 배지를 “수신 N초 전”에서 “상태 갱신 N초 경과”로 변경(분/시간/일에도 적용).
- **2026-10-29 수신 문구**: 장치 현황 상단도 “마지막 수신 N초 경과”로 통일.
- **2026-10-30 Agent UI (E-12)**: 장치·알림 아래 단일 상황 분석 입력과 최근 10개 질문의 대화 표시를 추가. 진행·출처·부분 답변·중지/지우기를 제공하고 기존 기간 분석/장치 직접 질의는 접을 수 있는 보조 기능으로 유지한다. 대화 표시는 새로고침·로그아웃 시 지워지며 질문별 독립 요청이다. 서울 기준 시간 표시, 모바일 버튼·고정 알림/상단바 배치 보완.
- **2026-10-30 감시 UI (E-18)**: Agent 아래 감시 목록/상태 필터·페이지 이동·일시정지/재개/취소 및 최근 알림/미확인 총수·읽음 처리를 추가. DB 이력을 재접속에도 복원하고 관리자 SSE로 갱신한다. 토큰은 헤더로만 보내며 로그아웃 시 연결/화면을 정리한다. 모바일에는 세로 배치한다. 열린 웹의 실시간 표시이며 OS Push/문자/메일은 제공하지 않는다.
- **2026-10-30 감시 Tool (E-19)**: 기존 Agent에 감시 생성/목록/상세/일시정지/재개/취소/알림 도구를 추가. 실제 서비스 결과로 Job ID·장치·조건·방식·만료를 표시하고 누락/모호함·다수 변경은 확인한다. 같은 대화의 검증된 Job 참조만 기억하며 새로고침/대화 지우기/로그아웃 때 초기화한다. 등록/목록 예시와 감시 출처 표시를 추가했다.
- **2026-10-30 텍스트 대시보드 v2**: 네이비 헤더와 장치/감시·AI 대화·알람/타임라인의 3영역 화면으로 재배치했다. 중앙 AI 대화와 실제 심각도에 따른 알람을 강조하고 모바일에서는 알람과 대화를 먼저 보여 준다. 기존 제어·이력·SSE·보조 기능을 유지하며 알람 원문 펼치기, 키보드 상세 보기, 긴 텍스트·동작 줄이기 설정에 대응한다. 영상·이미지를 표시하지 않으며 백엔드/API 변경은 없다.
- **2026-10-30 장치 카드 최적화**: 장치 상태와 한 줄 최근 분석으로 압축해 1366×768·1920×1080에서 장치2대를 스크롤 없이 표시한다. 카드 클릭/키보드로 전체 상태·앱 버전·최신 관찰 원문을 기존 팝업에서 확인한다. 낮은 데스크톱 화면의 대화 여백도 줄였으며 3단 디자인과 기존 API/실제 데이터 처리는 유지한다.
- **2026-10-30 타이틀 강화**: 전체 문구 “AI 현장눈 지능형 상황분석”을 유지하고 현장눈을32px/900 굵기로 강조했다. 모바일에서는 크기를 줄여 전체 제목을 표시하며 외부 폰트는 추가하지 않았다.
- **2026-10-30 대화 안내 이미지**: 빈 대화의 아이콘/문구를 사용자 제공 시스템 구성 이미지로 교체했다. 원본 비율을 유지하며 클릭하면 새 탭에서 크게 볼 수 있다. 질문 시작 시 숨기고 대화 지우기 시 복원하며 실제 현장 이미지 수신 기능은 추가하지 않았다.
- **2026-10-30 안내 이미지 교체**: 두 번째 제공 이미지 `Gemini_Generated_main_image2.png`로 변경하고 이미지 캐시를 갱신했다. 기존 표시·확대·숨김/복원 동작은 유지한다.
- **2026-10-30 안내 이미지 재반영**: 사용자가 갱신한 같은 원본을 무손실로 다시 반영하고 캐시를 v3로 변경했다. 디코딩 픽셀의 원본 일치를 확인했다.
- **2026-10-30 안내 배경 합성**: 원본을 보존하면서 CSS로 이미지의 밝은 배경을 패널 바탕에 합성해 투명한 것처럼 표시한다. 새 탭 원본에는 원래 배경이 유지된다.
- **2026-10-30 안내 이미지 확대**: 빈 대화의 높이 제한과 여백을 줄여 이미지를 패널 폭에 맞춰 크게 표시한다. 대화가 시작되면 기존 대화 크기로 돌아간다.

## 장치 상태 전송 주기 (E-08)

루트 `config.json`의 `server.heartbeat_interval_sec`에서 초 단위로 지정한다. 현재 값은 **60초(1분)**다.
서버 재시작 후 장치가 재접속하면 `hello_ack.payload.heartbeat_interval_sec`로 전달한다.
가상 장치의 `--status` 모드는 이 값을 따라 전송하며 외부 Android 앱도 해당 필드를 적용해야 한다.
생략하거나 유효하지 않은 값(양의 정수가 아닌 값)이면 프로토콜 기본 30초를 사용한다.
WS Ping/Pong 주기와는 별개이며 status의 무ACK/무재전송 정책은 유지한다.

## Agent 대화 및 검증 (단계 1~6)

관리자 로그인 후 “현장눈과 대화”에서 기록·현재 상황·과거와 현재 비교를 질문한다.
예: “phone001의 지난 1시간 변화”, “1번 현장의 현재 상황을 확인해 줘.”,
“phone001의 지난 2시간 통로 장애물과 지금 상태”. 대화는 최근 10개 질문만 메모리에 표시하고
새로고침·로그아웃 시 지운다. 기록·현재 상황 질문은 독립 요청이며 전체 대화를 자동 전달하지 않는다.
감시의 “방금 만든/그 감시”는 같은 대화의 검증된 Job 참조로 처리하며 대화 지우기에도 초기화한다.
기존 기간 분석과 장치 직접 질의는 “보조 기능”을 펼쳐 사용할 수 있다.

기본 한도는 반복6/VLM2회/전체120초이며 환경변수로 설정한다.
[API·설정·사용법](docs/agent.md), [읽기 도구 스키마](docs/agent-tools.md),
[단계 6 결과·화면 수락 절차·운영 실행·남은 항목](docs/agent-acceptance.md)을 참고한다.
저장소 검증 통과와 외부 Android/실제 VLM/현장 인수는 구분한다.

## 감시 Job 관리·보고/주기 기반 조건 평가·알림 UI·Agent Tool (J1~J6)

감시 Job 관리 API(J1)·조건 평가기(J2)·보고 기반 감시(J3)·주기 재관찰(J4)은 [docs/monitor-jobs.md](docs/monitor-jobs.md)를 참고한다.
활성 event_driven Job은 새 report/event 저장 후 백그라운드에서 평가하고 충족 시 SQLite에 알림을 저장한다.
periodic_query는 기존 장치 WebSocket으로 fresh_frame 질의 후 같은 조건 평가·알림 저장을 수행한다.
APScheduler 3.11.0을 사용하므로 `.venv/bin/pip install -r server/requirements.txt` 후 단일 worker로 재시작한다.
관리자 로그인 후 Agent 아래에서 Job 상태 관리·최근 알림·읽음 처리를 할 수 있다.
미확인 이력은 SQLite에서 복원하며 열린 웹에는 관리자 SSE로 갱신한다.
기존 Agent 채팅에서도 장치·기간을 명시해 감시를 등록/조회/중지/재개/취소할 수 있다.
예: “앞으로 3시간 동안 1번 현장에서 사람이 나타나면 알려줘.” 간격을 명시한 경우만 주기 재관찰이다.
외부 OS Push/문자/메일은 제공하지 않는다. [J7 통합 검증·운영 가이드](docs/monitor-acceptance.md)에 저장소 검증 결과와 외부 현장 인수의 남은 항목을 구분했다.

## 지능형 상황 분석 (E-05, 보조 기능)

“보조 기능”을 펼쳐 “실시간 질의” 위의 “지능형 상황 분석”에서 기간을 포함한 질문을 입력한다.
예: “어제 오후 3시부터 6시까지 무슨 변화가 있었어?” → 브라우저 시간대로 기간 해석 →
해당 기간에 서버가 수신한 전체 장치 보고·이벤트 조회 → 답변을 입력란 아래에 스트리밍 표시.
해석한 기간과 자료 건수를 함께 표시하며, 장치의 현재 화면을 묻는 기존 실시간 질의와 독립적으로 동작한다.

LLM 접속 정보는 루트 [config.json](config.json)의 `llm` 객체에서 관리한다(E-06).
현재 기본값은 기존 로컬 서버와 `Qwen3.5-122B`다. 다른 OpenAI 호환 로컬 LLM으로 교체하려면
`base_url`, `model`과 서버별 옵션을 수정한 뒤 서버를 재시작한다. Python 코드 수정은 필요하지 않다.
키는 `api_key_env`가 가리키는 서버 환경변수에서만 읽는다. `.env` 자동 로딩은 없으므로 같은 셸에서 설정한 뒤
기존 서버 실행 명령으로 **서버를 재시작**한다. 키를 파일이나 명령 이력에 적지 않고 입력하는 예:

```bash
read -rs -p 'Local LLM API key: ' LOCAL_LLM_API_KEY
export LOCAL_LLM_API_KEY
```

| JSON 설정 | 의미 |
|---|---|
| `api_type` | 현재 `openai_compatible` 지원 |
| `base_url`, `model` | 서버 API 주소와 `/v1/models`의 모델 ID |
| `api_key_env` | 실제 키를 읽을 환경변수 이름 |
| `timeout_sec` | 대기를 포함한 분석 제한 시간, 기본 300초 |
| `max_tokens`, `period_max_tokens` | 답변/기간 해석의 출력 토큰 한도 |
| `max_context_bytes` | 질문·기간·자료를 합친 입력 JSON의 UTF-8 바이트 한도 |
| `json_mode` | 기간 추출에 JSON 응답 모드 사용 여부 |
| `extra_body` | 서버별 요청 옵션. Qwen 전용 옵션을 지원하지 않는 서버에서는 `{}` 사용 |

기본 설정 파일 경로는 실행 디렉터리와 무관하게 저장소 루트다. `EDGE_VLM_CONFIG_PATH`로 다른 파일을
지정할 수 있다. 기존 `LOCAL_LLM_BASE_URL`/`LOCAL_LLM_TIMEOUT_SEC` 환경변수는 파일보다 우선하므로
파일만으로 관리하려면 해당 환경변수를 해제한다. JSON에 실제 API 키를 넣지 않는다.
파일 누락·JSON 오류·잘못된 값은 분석 기능에 설정 오류로 표시하고 기존 장치 기능은 유지한다.

관리자 인증이 필요한 `POST /api/v1/analysis` 입력은
`{"prompt":"어제 오후 3시부터 6시까지 무슨 변화가 있었어?","timezone":"Asia/Seoul"}`이다.
응답은 `text/event-stream`이며 data JSON의 type은 status, meta(start/end/timezone/count),
delta(text), done 또는 error(code/message)다. 설정 누락은 HTTP 503, 잘못된 입력은 422다.
브라우저에서 중지하거나 로그아웃하면 요청을 취소한다. “초기화”는 진행 요청도 취소하며
질문·답변·조회 기간·상태를 지우고 새 질문을 바로 입력할 수 있게 한다. 한 슬롯 서버에 맞춰 분석을 직렬 처리하고,
대기부터 답변 완료까지 기본 300초 제한을 적용한다.

조회 기준은 서버 수신 시각의 `[시작, 종료)`이며 화면에 로드된 최근 50건과 무관하다.
자료가 없으면 안내하고, 1000건 또는 입력 자료의 설정 한도(기본 96000 UTF-8 바이트)를 넘으면 기간 축소를 요청한다.
자료를 조용히 생략하거나 이미지·영상·상태 메시지를 LLM에 보내지 않는다. 보고 원문은 분석 자료로만
취급하며, 답변에는 관측 시점/장치와 자료 공백을 구분하도록 요청한다.

SDK 스트리밍 구현 참고: [OpenAI Python SDK](https://developers.openai.com/api/reference/python),
[Chat Completions 스트리밍](https://developers.openai.com/api/docs/guides/streaming-responses).
호출 대상은 위 로컬 주소로 명시하며 공식 OpenAI 서버를 사용하지 않는다.

## 접속 후 재전송 큐의 INVALID_PAYLOAD 진단

`hello_ack` 뒤 미확인 큐를 재전송하다 `Payload validation failed`가 나오면 해당 메시지의
payload 필드를 확인한다. 현재 서버는 예를 들어 `Payload validation failed: report.analysis_kind must be periodic`처럼
메시지 종류·필드·기대 규칙을 알려준다(예시는 실제 원인 확정이 아니다). 코드와 검증 조건은 유지한다.
적용에는 서버 재시작이 필요하다. `related_message_id`로 스마트폰 큐 항목을 찾을 수 있으며,
서버 로그의 `payload_rejected`에도 장치·종류·message_id·실패 규칙이 표시된다.
진단에는 수신 본문/필드 값/토큰을 기록하지 않는다.

주기 보고는 text 1~4000자, analysis_kind=periodic, 시간대 포함 capture_timestamp,
0 이상 정수 inference_ms가 필요하다. 이벤트는 유효한 event_code, severity(info/warning/critical),
text 1~4000자, 시간대 포함 capture_timestamp가 필요하다. 검증에서 거절된 항목은 DB에 저장하거나
ACK하지 않으며 정상인 다음 항목은 기존대로 저장·ACK한다. 외부 Android 큐의 수정/보존 정책은
해당 구현에서 확인하며, 이 저장소에서는 운영 큐를 삭제하거나 장치 앱을 재구현하지 않는다.

## 테스트

변경 영향에 따라 검증 범위를 선택한다. 문서 수정은 내용·diff 확인, 단순 문구/스타일 수정은
필요한 문법·화면 확인, 기능 변경은 관련 테스트와 해당 동작 확인으로 마무리한다.
인증·통신 계약·DB 스키마·공통 설정 로더·의존성 변경 및 마일스톤/릴리스 검증에는 전체 회귀를 수행한다.
상세 기준은 `AGENTS.md`의 “Verification by change impact”를 따른다. 아래는 전체 검증이 필요할 때의 명령이다.

```bash
node --check web/app.js
.venv/bin/python -m pytest server/tests/ -q
.venv/bin/python server/tests/agent_ui_browser.py
# 실제 로컬 LLM + 임시 DB/합성 장치 + 실제 화면 (명시적 실행, 키 비표시 입력)
.venv/bin/python server/tests/live_agent_browser.py
```

## 결과 (2026-10-14, Python 3.12, 로컬)

- `47 passed` (2026-10-19 갱신, v0.2.2 질의 좌우 배치 핀 포함).
- 2026-10-29 E-05: 로컬 LLM 분석용 자동 테스트 25건 추가. 실제 로컬 Qwen에 합성 기록을 전달해 기간 해석·구간 필터·한국어 답변 스트리밍 통합 확인. Chromium 1280/390 폭에서 패널 위치, UTF-8 분할 스트림, 중복 제출 방지, 오류·중지·로그아웃 등 각 19개 검사 통과.
- 2026-10-29 자동 테스트: `110 passed, 1 warning` (10.48초). E-06 설정, E-07 토큰 발급 및 E-08 상태 전송 주기(JSON→hello_ack→가상 장치)를 포함한 당시 기록이다.
- **현재 자동 회귀: `447 passed, 1 warning` (2026-10-30, J7, 30.84초)**. 경고는 기존 Starlette TestClient/httpx deprecation이며 pytest의 LLM은 모의 API다. Chromium1280/390에서 Agent 각45건·감시 UI 각39건 통과. 별도 실제 Qwen+임시 서버+합성 WS 시험에서 감시 채팅 생성→보고 판정→알림 DB→SSE/DOM 표시, 읽음·웹 종료 중 누적·재개방 보존도 통과했다. 실제60초 주기 질의/알림과3상태 판정은 직전 실제 Qwen 검증 증거를 유지한다. [J7 결과표·운영 절차](docs/monitor-acceptance.md)를 참고한다. 실제 Android/운영 DB·ngrok 외부 HTTPS/WSS 인수는 NOT RUN이다.
- 실 네트워크 e2e(uvicorn + CLI WS 클라이언트): 관제 서빙, status 스냅샷 저장·조회, report/event 저장, 커서 페이징, 전체 삭제 후 장치/토큰 보존 확인.
- 미실행: 실제 스피커 경고음, 외부 Android/카메라/VLM·이동통신·장시간 현장 인수. 큐 이벤트의 event_code 규격 불일치는 수정·재전송 ACK 증거가 아직 없다. 실제 브라우저 검사는 위 합성 장치 범위이며 M5 외부 인수 완료를 뜻하지 않는다.
