# 진행 기록

## 2026-10-29 — 변경 영향에 따른 테스트 규모 조정

- 사용자 지시에 따라 AGENTS.md의 “모든 변경 후 전체 테스트” 규칙과 TDD 항목을 수정했다. 문서, 단순 UI, UI 동작, 독립 기능/설정값, 공통·고위험 변경으로 검증 범위를 구분했다. README 및 구현 계획도 같은 기준으로 연결했다.
- 기능/버그 수정은 의미 있는 관련 테스트와 영향 화면을 확인하고, 인증/통신 계약/DB 스키마/시작·복구/공통 설정 로더/의존성/광범위 변경은 전체 회귀를 수행한다. 마일스톤·릴리스 및 사용자 명시 요청에서도 전체 회귀를 유지한다.
- 문구/스타일을 고정하는 신규 테스트, 결과 기록만 바꾼 뒤 재실행, 이유 없는 전체 검증 확대를 하지 않도록 명시했다. 실제 LLM/장치 호출도 연결·호환성 변경 또는 통합 검증 요청에 한정한다.
- 이번 변경은 문서만 수정했다. 내용 및 기존 무조건 전체 실행 지시의 제거를 확인했고 `git diff --check`를 통과했다. Python/브라우저 테스트: not run (문서 변경에 불필요).

## 2026-10-29 — 마지막 수신 경과 시간 문구 (WEB-001)

- 장치 현황 상단의 “마지막 수신 N초 전”을 “마지막 수신 N초 경과”로 변경했다. 분/시간/일 및 시각 미확인 표시는 상태 갱신 배지와 같은 규칙을 따른다. JS 캐시 버전도 갱신했다.
- 검증: `node --check web/app.js`, `git diff --check` 통과. `.venv/bin/python -m pytest server/tests/ -q`: 110 passed, 1 warning (10.48s, 기존 Starlette/httpx deprecation 경고). 실제 브라우저 확인: not run.

## 2026-10-29 — 상태 갱신 경과 시간 문구 (WEB-001)

- 장치 현황의 status 배지를 “상태 갱신 N초/분/시간/일 경과”로 변경했다. 수신 시각을 모르는 경우의 “-” 표시는 유지한다. 다른 상대 시각 표시와 통신 동작은 변경하지 않았다.
- 이전 JS 캐시와 분리하도록 파일 URL 버전을 갱신했다. Node 검사에서 초/분/시간/일 경과 및 수신 시각 없는 경우를 확인했다. `node --check web/app.js`, `git diff --check` 통과. `.venv/bin/python -m pytest server/tests/ -q`: 110 passed, 1 warning (10.39s, 기존 Starlette/httpx deprecation 경고). 실제 브라우저 확인: not run.

## 2026-10-29 — 상태 전송 주기 JSON 설정 (E-08)

- config.json에 server.heartbeat_interval_sec=60을 추가하고 서버가 기존 hello_ack 필드로 설정값을 전달하도록 수정했다. 가상 장치도 수신한 주기로 status를 전송한다. WS Ping/Pong 및 status ACK/재전송 정책은 바꾸지 않았다.
- 서버 시작 시 로딩/검증하며 누락 또는 유효하지 않은 주기는 기존 기본 30초를 사용한다. LLM 설정 오류와 별개로 서버 주기를 읽는다. 적용에는 서버 재시작 및 장치 재접속이 필요하다.
- TDD: JSON에 60을 넣어도 기존 코드가 30을 읽는 실패를 먼저 확인했다. 새 테스트 13건으로 유효성/기본값/LLM 오류 분리, 60·90초 핸드셰이크 전달, 가상 장치 핸드셰이크 수신 후 sleep 주기를 실제 대기 없이 검증했다. P-01의 고정 30 검사를 서버 설정값과 일치하는 검사로 수정했다.
- 검증: `node --check web/app.js`, `git diff --check` 통과. `.venv/bin/python -m pytest server/tests/ -q`: 110 passed, 1 warning (10.48s, 기존 Starlette/httpx deprecation 경고).
- 외부 Android 앱의 필드 적용 및 운영 장치 60초 간격 실측: not run. Android 구현은 본 저장소 범위 밖이다.

## 2026-10-29 — 읽기 쉬운 장치 토큰 (E-07)

- 자동 발급을 소문자 단어 4개와 4자리 숫자 3묶음(하이픈 구분)으로 변경했다. 128개 단어와 12자리 숫자를 secrets로 독립 선택한다. 원문 1회 출력/해시 저장/기존 --token 지정과 인증 계약은 유지한다.
- 사용자 예시의 phone002 또는 운영 DB를 재프로비저닝하지 않았다. 테스트는 임시 DB만 사용한다. 같은 ID 재실행 시 토큰이 교체되는 기존 동작은 README에 명시했다.
- TDD: 기존 불규칙 토큰이 새 형식 검사를 통과하지 못함을 먼저 확인했다. 해시만 저장 및 올바른 토큰 인증/수동 토큰/다른 장치 보존을 신규 테스트로 검증했다.
- 검증: `node --check web/app.js`, `git diff --check` 통과. `.venv/bin/python -m pytest server/tests/ -q`: 97 passed, 1 warning (10.65s, 기존 Starlette/httpx deprecation 경고). AGENTS.md의 기준 건수도 갱신했다.

## 2026-10-29 — LLM 설정 JSON 분리 (E-06)

- 사용자 요청을 E-06으로 기록한 뒤 루트 config.json의 llm 객체에 주소/모델/API 유형/키 환경변수 이름/타임아웃/토큰·입력 한도/JSON 모드/서버별 요청 옵션을 모았다. 기본 Qwen 설정을 유지하고 코드의 고정 모델명과 Qwen 전용 요청 옵션을 제거했다.
- 서버 시작 시 파일을 검증한다. 기본 경로는 저장소 루트로 고정되어 cwd에 무관하며 EDGE_VLM_CONFIG_PATH로 대체 파일을 지정할 수 있다. 기존 주소/타임아웃 환경변수 우선순위는 유지한다. 실제 키는 JSON에 쓰지 않고 지정 환경변수에서만 읽는다.
- 잘못된/누락된 설정은 분석 API에서 안전한 503으로 안내하고 장치 기능은 유지한다. 설정 파일은 웹 경로 밖에 있으며 /config.json 및 /static/config.json은 404다. 기존 WS/REST 계약과 프런트엔드 동작 변경은 없다.
- TDD: 새 설정 필드 부재로 실패하는 테스트를 먼저 확인했다. 다른 모델·옵션으로 기간 해석/답변 요청 전환, SDK 주소/키/타임아웃 적용, 경로/환경변수 우선순위, 잘못된 JSON/타입/민감 필드 거부 등을 검증한다.
- LLM 명세/README/.env.example에 새 설정과 모델 전환 방법을 반영했다. 현재 어댑터는 OpenAI 호환 로컬 서버용이며 비호환 API는 별도 어댑터가 필요하다. 적용 시 서버 재시작이 필요하다.
- 최종 회귀: `node --check web/app.js`, `git diff --check` 통과. `.venv/bin/python -m pytest server/tests/ -q`: 95 passed, 1 warning (10.35s, 기존 Starlette/httpx deprecation 경고). AGENTS.md 기준 건수도 갱신했다.
- 실제 로컬 서버: 새 JSON에서 읽은 Qwen 모델/주소/옵션과 환경변수 키로 메모리 DB의 합성 보고 1건을 분석했다. 기간 해석, 1건 선택, 답변 스트리밍 및 done 완료를 확인했다. 실제 키를 파일에 기록하지 않았다. 다른 실제 모델 서버 검증: not run (모의 호환 서버로 전환 검증).

## 2026-10-29 — 지능형 상황 분석 초기화 (E-05, WEB-003)

- 분석 패널에 초기화 버튼을 추가했다. 질문/답변/조회 기간/상태/오류 표시와 답변 스크롤을 초기화하고 입력란에 포커스를 돌려준다. 분석 중에는 요청을 취소하고 즉시 새 질문을 제출할 수 있다.
- 초기화 전 요청이 늦게 종료되어도 새 분석의 상태나 답변을 덮어쓰지 않도록 요청 식별 검사를 추가했다. 로그아웃에도 같은 초기화를 적용한다. 서버/DB/통신 계약 변경은 없다.
- 변경 전 초기화 버튼 부재 검사의 실패를 확인했다. 실제 Chromium 1280/390 폭에서 각각 14개 검사 통과: 내용/오류 제거, 포커스, 진행 요청 취소, 즉시 재질의, 이전 요청의 늦은 오류/정리 처리 차단, 새 답변 정상 완료, 반복 초기화 및 모바일 배치. JS URL 버전을 갱신했다.
- 검증: `node --check web/app.js` 및 `git diff --check` 통과. `.venv/bin/python -m pytest server/tests/ -q`: 72 passed, 1 warning (10.19s, 기존 Starlette/httpx deprecation 경고). 사용자 배포 환경 검증: not run.

## 2026-10-29 — 지능형 상황 분석 구현 (E-05)

- 사용자 요청을 E-05로 먼저 기록한 뒤 실시간 질의 위에 분석 패널을 추가했다. 기간별 변화 조회 입력 → 서버 수신 시간 기준 전체 장치 report/event 조회 → 로컬 LLM 답변 스트리밍. 기존 장치 질의/WS 계약과 M3/M4 범위 제외를 유지한다.
- 대상: WEB-001/002/003, SRV-004/006, NFR-001/002/007. 새 관리자 인증 POST /api/v1/analysis, 자연어 기간 해석/검증, 시간대 인식 [start,end) SQL 조회, 모델 조회 선행, 직렬화/300초 기한/취소/안전한 오류 응답을 구현했다.
- SDK는 .venv에 openai 1.109.1을 설치했고 requirements에 호환 범위 1.100 이상 2 미만을 추가했다. 공식 SDK/스트리밍 문서를 확인했으며 요청은 LOCAL_LLM_BASE_URL의 Qwen3.5-122B에만 보낸다. 키는 환경변수만 읽고 예시에는 placeholder만 기록했다.
- 최대 1000건 및 입력 자료 UTF-8 96000바이트 제한을 초과하면 기간 축소를 안내한다. 일부 자료만 분석하지 않는다. 빈 기간, 모호한 기간, 인증/연결/과부하/기한 초과 및 잘린 스트림을 명시적으로 처리한다.
- TDD: 신규 모듈 부재로 실패하는 테스트를 먼저 확인한 후 실제 SDK + httpx MockTransport 기반 25개 테스트를 통과했다. 기간 경계/시간대, 50건 초과, 빈 자료, 초과 자료, 오류 마스킹, 모델 누락, 공용 API 방지, 중지 후 슬롯 해제 및 대기를 검증했다.
- 실제 로컬 LLM 통합: 운영 DB 대신 임시 DB의 합성 자료 5건을 사용했다. 기준 시각을 2026-10-29로 고정하고 “어제 오후 3시부터 6시까지” 질문이 2026-10-28 15:00~18:00(Asia/Seoul)로 해석됨을 확인했다. 구간 밖 2건을 제외한 3건으로 장비 전원 변화/작업자 1→3명 및 기록 공백을 설명하는 1085자 한국어 답변을 정상 완료했다. 사용자 제공 키는 테스트 프로세스 메모리에서만 사용했다.
- 실제 Chromium: 현재 HTML/CSS/JS + 합성 SSE로 1280/390 폭 각각 19개 검사 통과. 패널 위치/답변 배치, UTF-8 1바이트 분할, HTML 이스케이프, 중복 요청 방지, 해석 기간 표시, 잘린 스트림/설정 오류, 중지 및 로그아웃 시 초기화를 확인했다.
- 운영 적용: LOCAL_LLM_API_KEY를 서버 실행 환경에 설정하고 서버 재시작 및 페이지 새로고침이 필요하다(.env 자동 로딩 없음). CSS/JS URL 버전을 갱신했다. 운영 DB를 사용한 사용자 배포 환경 검증: not run.
- 최종 회귀: `node --check web/app.js`, `git diff --check` 통과. `.venv/bin/python -m pytest server/tests/ -q`: 72 passed, 1 warning (10.72s, 기존 Starlette/httpx deprecation 경고). AGENTS.md의 테스트 기준도 72건으로 갱신했다.

## 2026-10-29 — 타임라인 최신순 수정 (WEB-001/002)

- API는 id DESC(최신 수신순)인데 UI가 반환 순서대로 prepend하여 묶음 내부 순서를 뒤집는 오류를 재현했다. 같은 루프의 장치 카드 캐시도 오래된 내용으로 덮어쓰고 있었다.
- 최신순 API/커서 계약은 유지하고 새 묶음을 복사 후 역순으로 순회하여 prepend한다. 결과적으로 타임라인 맨 위 및 장치 카드에 가장 최근 수신 내용이 남는다. 이전 기록은 기존대로 아래에 최신순으로 추가한다.
- 브라우저의 이전 JS 캐시를 피하도록 app.js URL 버전을 갱신했다.
- 변경 전 Node 검사에서 초기 순서가 [6,5,4] 대신 [4,5,6]으로 나오는 실패를 확인했다. 변경 후 `node /tmp/edge-vlm-timeline-order-check.js`에서 초기/신규 묶음/이전 페이지/중복 방지/최신 장치 카드 검사가 모두 통과했다.
- 실제 Chromium에 현재 HTML/CSS/JS 및 합성 API 응답을 직접 전달해 같은 흐름의 DOM 표시와 장치 카드 최신 내용을 확인했다(7개 검사 통과). 사용자 배포 서버 검증: not run.
- 회귀 검증: `node --check web/app.js` 및 `git diff --check` 통과. `.venv/bin/python -m pytest server/tests/ -q`: 47 passed, 1 warning (9.45s, 기존 Starlette/httpx deprecation 경고).

## 2026-10-29 — 장치 미리보기 변경 미반영 대응 (WEB-001/002)

- 사용자 화면에서 3줄 제한이 적용되지 않는다는 신고를 확인했다. 지난 구현 소스를 합성 HTML로 Chromium에 직접 전달한 검증에서는 3줄 제한/팝업이 정상 작동했다. 사용자 브라우저의 캐시 상태는 직접 확인하지 못했다.
- web/index.html의 CSS/JS 주소에 버전 쿼리를 추가해 이전 파일 캐시와 분리하고, 미리보기 CSS에 line-height 1.45 × 3줄인 max-height 4.35em을 추가했다. 클릭 시 기존 상세 팝업에서 원본 전체 내용을 보여주는 동작은 유지한다.
- 로컬 127.0.0.1:8000은 접속되지 않아 사용자가 보는 배포 서버의 제공 파일 확인은 not run.
- 실제 Chromium에 수정된 HTML/CSS/JS와 합성 보고/이벤트를 data URL로 직접 전달해 검사했다. 1280/800/390 폭 각각 17개 검사(3줄 높이/명시적 높이 상한, 넘침 숨김, 원문 팝업, 타임라인과 동일 팝업, 긴 단어 줄바꿈, 빈 상태)가 통과했다. 이전 Snap 파일/HTTP 접근 제한 없이 렌더링 검증을 완료했다.
- 회귀 검증: `node --check web/app.js` 및 `git diff --check` 통과. `.venv/bin/python -m pytest server/tests/ -q`: 47 passed, 1 warning (9.64s, 기존 Starlette/httpx deprecation 경고).

## 2026-10-29 — 장치 현황 미리보기 높이 제한 (WEB-001/002)

- 장치 카드의 보고·이벤트 내용을 최대 3줄로 표시하고 넘친 내용은 CSS 말줄임으로 처리했다. 긴 공백 없는 문자열도 카드 폭 안에서 줄바꿈한다.
- 미리보기를 접근 가능한 버튼으로 제공하고 기존 타임라인의 openDetail에 원본 보고/이벤트를 전달한다. 전체 본문, 메타데이터 및 원본 JSON을 같은 팝업에서 확인할 수 있다. 보고가 없는 카드는 기존 안내를 유지한다.
- 변경 전 Node DOM 동작 검사에서 클릭 가능한 미리보기가 없어 실패함을 확인했다. 변경 후 보고/이벤트의 미리보기 버튼, 원본 객체 상세 팝업 전달, 텍스트 보존 및 보고 없는 상태 검사가 모두 통과했다.
- 검증: `node --check web/app.js` 및 `git diff --check` 통과. `.venv/bin/python -m pytest server/tests/ -q`: 47 passed, 1 warning (9.80s, 기존 Starlette/httpx deprecation 경고).
- 실제 브라우저 렌더링 검증: not run (완료하지 못함). Chromium 자동 검사에서 Snap 파일 접근 ERR_FILE_NOT_FOUND 및 로컬 합성 HTTP 페이지 ERR_ACCESS_DENIED가 발생했다. 임시 HTTP 서버는 중지했다. 실제 화면의 말줄임/키보드 조작은 수동 확인이 남아 있다.

## 2026-10-29 — 로컬 LLM 연동 점검

- 기준: docs/LLM서버연동명세서.md. 관련 요구사항: WEB-003, NFR-001/002/007. 이번 요청은 연동 상태 확인이며 기능 구현 및 기존 장치 질의 계약 변경은 하지 않았다.
- 정적 확인: 웹 질문은 /api/v1/devices/{device_id}/queries → 장치 WebSocket → 결과 REST 폴링 흐름이다. 서버에 /v1/chat/completions 호출, LLM용 환경변수 설정, 스트리밍 전달 및 LLM 전용 오류/타임아웃 처리가 없다. requirements.txt에 OpenAI SDK도 없다.
- 현재 실행 환경의 LOCAL_LLM_API_KEY는 미설정이다. 값이나 다른 비밀정보는 출력하지 않았다.
- httpx(trust_env=False, timeout=8, 리다이렉트 금지)로 http://127.0.0.1:9000/v1/models 조회: 샌드박스 안/밖 모두 ConnectError. 샌드박스 밖 TCP 검사도 ECONNREFUSED(연결 거부)였다. 따라서 모델 ID, Bearer 인증 및 Chat Completions/스트리밍 검증은 not run. 서버 프로세스나 모델은 새로 실행하지 않았다.
- 127.0.0.1은 프로젝트 실행 호스트 기준이다. 외부 컴퓨터의 로컬 LLM을 의미하는 경우 실제 접근 주소와 안전한 연결 구성이 필요하다.
- 연동 방안 검토 시 API 키는 백엔드 환경변수로만 읽고 브라우저로 전달하지 않아야 한다. 기존 장치 질의와 LLM 기능의 용도를 구분하고, 기존 WS/REST 계약 및 이미지 업로드 금지 규칙을 유지해야 한다.
- 회귀 검증: `node --check web/app.js` 및 `git diff --check` 통과. `.venv/bin/python -m pytest server/tests/ -q`: 47 passed, 1 warning (9.56s, 기존 Starlette/httpx deprecation 경고). 실제 브라우저 및 LLM 추론 검증: not run.

## 2026-10-29 — 웹 제목 오타 수정 (WEB-001)

- 사용자 정정에 따라 web/index.html의 title 및 h1을 “AI 현장눈 지능형 상황분석”으로 수정했다.
- 검증: `node --check web/app.js` 및 `git diff --check` 통과. `.venv/bin/python -m pytest server/tests/ -q`: 47 passed, 1 warning (9.66s, 기존 Starlette/httpx deprecation 경고). 실제 브라우저 표시 확인: not run.

## 2026-10-29 — 웹 제목 교체 (WEB-001)

- 사용자 요청 문구 그대로 web/index.html의 title 및 h1을 “AI 현장눈 지능형 상환분석”으로 교체했다.
- 검증: `node --check web/app.js` 및 `git diff --check` 통과. `.venv/bin/python -m pytest server/tests/ -q`: 47 passed, 1 warning (9.58s, 기존 Starlette/httpx deprecation 경고).
- 실제 브라우저 표시 확인: not run.

## 2026-10-29 — 현재 상태 점검

- 점검 시작 시 TASKS.md와 PROGRESS.md가 없어 인수인계용으로 생성했다. 애플리케이션 코드와 명세는 변경하지 않았다.
- HEAD: fa19a68 (v0.2.5 시계 추가 커밋). 실제 태그는 v0.1/v0.2만 확인했다.
- M1 서버/SQLite/가상 장치 및 M2 관리자 관제 UI 구현을 확인했다. Android 프로젝트는 없으며 M3~M5는 미구현이다.
- 매핑: P-01~P-15, SRV-001~006, WEB-001~003; AND-005~008은 가상 장치로 검증하는 범위다.
- 검증: `node --check web/app.js` 통과. `.venv/bin/python -m pytest server/tests/ -q` 결과 47 passed, 1 warning (9.68s). Python 3.12.3 사용.
- 샌드박스 내 첫 pytest 실행은 출력 없이 정지해 중단했다. 권한 승인 후 샌드박스 밖에서 같은 명령으로 통과했다.
- 경고: Starlette TestClient의 httpx 사용에 관한 deprecation 경고 1건. 의존성 변경은 하지 않았다.
- not run: 실제 브라우저 수동 조작, 이번 점검에서의 별도 uvicorn/CLI 네트워크 e2e, Android 및 실제 VLM/현장 시험.
- 문서상 주의점: implementation-plan.md의 완료 체크박스는 아직 미체크이며 README에는 실제 브라우저 검증 미실행이 기록되어 있다. 자동 테스트 통과와 수동 게이트 증거를 구분해야 한다.
- 기존 작업 트리 변경인 AGENTS.md 수정 및 미추적 AGENTS.md_old는 보존했다.
- 당시 판단한 다음 단계는 M3 구현이었으나, 아래 E-04 범위 조정으로 대체되었다.

## 2026-10-29 — M3·M4 범위 제외 (E-04)

- 사용자가 Android 통신 앱 및 카메라/로컬 VLM은 다른 개발자가 이미 구현했다고 명시하고 본 프로젝트에서 제외하도록 지시했다.
- AGENTS.md, README.md, 구현 계획, 요구사항의 적용 범위 안내 및 TASKS.md를 수정했다. M3/M4는 외부 구성요소이며 이 저장소에서 구현·재구현하지 않는다.
- AND 요구사항과 통신 계약은 외부 구현체 연동 인수 기준으로 유지한다. 외부 구현 완료와 연동 검증 완료는 구분한다.
- 다음 작업 범위는 서버/웹 유지보수, M2 수동 검증 및 외부 구현체 연동 검증/M5다. 애플리케이션 코드 및 WS/REST 계약 변경은 없다.
- 검증: `node --check web/app.js` 및 `git diff --check` 통과. `.venv/bin/python -m pytest server/tests/ -q`: 47 passed, 1 warning (9.51s, 기존 Starlette/httpx deprecation 경고). 외부 구현체 연동/실기기 시험: not run.
