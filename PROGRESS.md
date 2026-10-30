# 진행 기록

## 2026-10-30 — Agent 단계 6 회귀·안전성·실제 화면 및 운영 정리

- 범위: Agent 단계1~6의 저장소 검증과 운영 문서 마무리. E-09~E-13, SRV-002/003/004/006, WEB-001/002/003, NFR-001/002/003/004/007/008/009/011. 새 production 기능·스케줄러·Job·브로커·프레임워크·의존성은 추가하지 않았다. 운영 서버/DB/장치/큐/토큰을 변경하지 않았다.
- 기존 테스트와 요구사항을 대조하고 test_agent_acceptance.py 4건을 보강했다. 기록의 지시문 이후 모델이 SQL/스케줄 도구나 authorization 위조를 요청해도 실행하지 않고 원래 데이터·권한을 보존하며 장치 요청0회임을 확인했다. 두 실제 TestClient WS의 다른 device_id 응답과 완료 후 중복 결과가 기존 답변을 덮어쓰지 못함을 확인했다. 해당 focused 4건은 첫 실행에서 모두 통과했다.
- 최종 자동 전체: `.venv/bin/python -m pytest server/tests/ -q --tb=short` → 254 passed, 1 warning (12.40s). 기존 Starlette TestClient/httpx deprecation 경고다. 실패/삭제/skip 테스트는 없다. `node --check web/app.js`, `node --check server/tests/browser/agent_ui.js`, `git diff --check` 통과.
- 최종 UI: `.venv/bin/python server/tests/agent_ui_browser.py` → 실제 Chromium1280/390 각각39 passed, failures=[]. 합성 API/SSE로 알림/기존 보조 기능·상태/출처/부분 오류·HTML/UTF-8·취소/늦은 응답/인증 만료·메모리 대화·반응형을 확인했다. 실제 스피커 소리는 확인하지 않았다.
- 신설 수락 실행기: `.venv/bin/python server/tests/live_agent_browser.py`. 실제 Chromium이 임시 단일-worker Uvicorn/FastAPI에 로그인하고 현재 HTML/CSS/JS·Agent API·SSE를 사용했다. 로컬 Qwen은 기존 JSON 설정을 재사용하고 사용자 제공 키는 비표시 getpass로 메모리에서만 전달했다. 운영 자격 정보 대신 임시 관리자/장치 토큰, 임시 SQLite, 합성 WS 장치2대와 합성 기록3건을 사용했다. 추가 모델 서버를 시작하지 않았다.
- 실제 화면 연동 결과: history=관찰/이벤트 조회, 새 기기 요청0회, 지난1시간 관찰2건; current=phone001 request_visual_analysis1회; mixed=관찰 조회→request_visual_analysis1회; compare=get_devices→phone001/phone002 각각1회. 4건 모두 done/partial=false와 실제 UI 답변·출처 렌더링, request_id 및 종료 후 pending 정리를 확인했다. 종료 시 임시 서버/장치/브라우저를 정리했다. 화면 캡처 /tmp/edge-vlm-agent-live-acceptance.png를 직접 확인했다. 테스트와 브라우저는 필요한 네트워크/TestClient 환경 때문에 승인된 샌드박스 밖에서 실행했다.
- docs/agent-acceptance.md에 최종 결과/조건, 요구사항별 자동화 근거, 화면 수락 절차, 비밀값 없는 env/단일-worker 실행 예시, 명시적 not run·제한·후속 항목을 작성했다. agent.md/README/implementation-plan.md에서 연결하고 README의 오래된 현재110 기준을 최종254 결과로 갱신했으며 이전 결과는 과거 기록으로 구분했다. 문서 수정 후 테스트를 반복하지 않았다.
- 완료 구분: Agent 저장소 범위의 단계6 검증/문서 정리는 완료했다. 외부 Android event_code 생성/영속 큐2건 수정·재전송 ACK는 여전히 증거가 없다. 실제 Android/카메라/VLM, 이동통신/장시간/부하, 실제 TLS/WSS 및 트래픽 캡처, 스피커 소리 인수는 not run이다. M2 수동 항목과 외부 M5 게이트를 자동 완료하지 않았다.
- 한계: 단일 관리자 전체 장치 권한, 사용자별 ACL/토큰 TTL/서버 로그아웃 폐기 API 없음. 모델 해석·현장명 선택·프롬프트 주입 완전 방어·프레임 독립성·시계 동기화는 보장하지 않는다. 장치 대기 중 공유 LLM 슬롯 보유, 이미 시작된 장치 추론/SQLite read thread 강제 취소 불가, UI 대화 메모리10건 정책은 유지한다. 상세 후속 항목은 수락 보고서에 남겼다. 기존 미추적 파일/단계1~5 변경은 보존했다.

## 2026-10-30 — 재전송 이벤트의 event_code 실패 필드 확인

- 사용자 새 상세 로그: `Payload validation failed: event.event_code must match [a-z][a-z0-9_]{0,63}`. hello 성공 뒤 큐 재전송 구간에서 최소 한 event의 event_code가 누락·비문자열·형식 불일치 중 하나로 거절된 것을 확인했다. 실제 event_code 값과 두 항목 각각의 상태는 아직 확인되지 않았다.
- 프로토콜 §5.3 및 protocol.py 규칙은 첫 글자 영문 소문자, 나머지 영문 소문자/숫자/밑줄, 전체1~64자다. 예: smoke_suspected. 서버는 해당 규칙대로 동작하므로 수락 조건이나 코드를 변경하지 않았다. 외부 Android의 신규 이벤트 생성과 이미 저장된 미확인 큐 항목을 함께 확인해야 한다.
- 앱 수정만으로 기존 영속 큐의 잘못된 값이 자동 변경되는지는 외부 구현에 따라 다르다. 실제 값 확인 없이 다른 이벤트 코드로 치환하거나 큐를 삭제하지 않았다. Android 구현/수정은 이 저장소 범위 밖이며 연동 조치는 미완료 상태다.
- 이번 변경은 TASKS/PROGRESS 기록뿐이다. `git diff --check` 통과. Python·실제 장치 재검증: not run (코드 변경 없음). 직전250 passed는 이번 실행 결과가 아니다.

## 2026-10-30 — hello 성공 후 큐 재전송 INVALID_PAYLOAD 진단

- 사용자 신고: hello 성공→미확인 큐 2건 재전송 시작→Payload validation failed. 해당 문구는 main.py의 hello 이후 payload 검증에서만 반환되므로 인증/초기 envelope 실패와 구분했다. 읽기 전용 DB 점검에서는 phone001 online 및 정상 status(ready/idle) 수신을 확인했다. 실제 실패 payload는 확보하지 못했으므로 특정 필드/두 항목 모두 불량이라고 단정하지 않는다.
- 대상: SRV-002, P-03/04/05, NFR-007 및 외부 장치 연동 진단. protocol.py의 기존 규칙을 payload_validation_issue()로 옮겨 한 곳에서 유지하고 validate_payload()는 기존 INVALID_PAYLOAD/None 반환을 보존했다. main.py는 같은 코드로 메시지 종류·필드·기대 규칙을 error_message에 붙이고 payload_rejected 로그에 장치/종류/message_id/실패 규칙만 기록한다. 수신 원문·필드 값·토큰·헤더는 포함하지 않는다. WS schema/수락 조건/ACK 정책은 유지했다.
- TDD: 신규 test_payload_diagnostics.py 첫 실행23건 실패를 확인했다. 필드별 오류 진단22건과 큐 재전송 통합1건으로 같은 불량 message_id 반복의 INVALID_PAYLOAD/related_message_id/미저장·무ACK, 정상 이웃 항목의 저장·ACK, 로그 비밀/본문 마스킹을 검증했다. 오류를 없애려고 검증을 완화하거나 실제 큐를 지우지 않았다.
- 최종 집중: `.venv/bin/python -m pytest server/tests/test_payload_diagnostics.py server/tests/test_m1_protocol.py server/tests/test_heartbeat.py -q --tb=short` → 56 passed, 1 warning (9.37s). 전체: `.venv/bin/python -m pytest server/tests/ -q --tb=short` → 250 passed, 1 warning (11.85s). 기존 Starlette/httpx deprecation 경고다. TestClient 환경 문제로 승인된 샌드박스 밖에서 timeout60으로 실행했다. `git diff --check` 통과.
- README에 큐 재전송 진단·필드 요구사항·related_message_id 확인 절차를 추가했다. 기존 단계 1~5 변경을 보존했으며 단계 6 작업은 미진행이다.
- 미해결/not run: 운영 서버 재시작·스마트폰 재접속·실제 큐 payload/상세 오류 확인은 not run. 진단 기능은 완료했으나 외부 스마트폰의 실제 규격 불일치 원인과 클라이언트 수정은 아직 미확정이다. 재시작 후 새 error_message(실패 필드 포함)와 related_message_id를 확인해야 한다. 운영 DB/장치 큐/토큰은 변경하지 않았다.

## 2026-10-30 — “1번 현장 현재 확인” 도구 미실행 수정

- 사용자 신고: 같은 현재 확인 질문이 여러 번 중 한 번만 장치 분석을 반환했다. SRV-003/006, WEB-003, E-13에 해당한다. 단계 6 작업은 진행하지 않았다.
- 읽기 전용 DB 점검에서 phone001 online/name 빈 값, phone002 offline/name 빈 값, 장치 질의 completed 1건만 확인했다. 운영 DB의 이름/토큰/질의 상태는 변경하지 않고 질문·답변 원문도 읽거나 출력하지 않았다. 기존 코드는 현장 번호 해석과 도구 실행을 모델에 맡겨 get_devices만 조회해도 정상 done을 반환했다.
- 실제 Qwen 재현: 운영 DB 대신 같은 빈 이름/온라인 상태의 메모리 DB와 RespondingSocket을 사용했다. `.venv/bin/python /tmp/edge-vlm-current-repro.py` (키 getpass 비표시 입력)로 정확한 신고 문장을 4회 반복했다. 수정 전 get_devices만 조회한 done 3회, 실제 VLM 도구 호출 1회로 1/4를 재현했다. 수정 후 4회 모두 phone001에 request_visual_analysis 1회씩 전송하고 done을 확인했다. 키는 메모리에서만 사용했다.
- agent.py: 제한된 단일 긍정 현재 상황/사진/화면 명령에 대해 실제 인증된 등록 목록에서 정확한 ID·고유 이름 우선, N번은 등록 phoneNNN과 유일한 숫자 대응일 때만 해석한다. 확인된 ID만 신뢰된 지시에 추가하고 native tool_choice 및 device_id enum으로 요청하며 서버가 실제 인자를 다시 검증한다. 실행 후에는 tool_choice=none으로 답변 생성만 수행한다. 실행하지 않은 텍스트/목록 조회를 정상 완료로 보이지 않게 LIVE_QUERY_NOT_EXECUTED로 종료한다. 다른 장치로 바꾸거나 오프라인 대상을 온라인 장치로 대체하지 않는다.
- 과거/복합/비교/부정문은 기존 native 루프를 유지한다. 초기 구현의 무조건적인 사전 get_devices 조회가 기존 비허용 도구 테스트 6건을 실패시켜 조사 후, 좁은 현재 확인 문장에만 사전 조회하도록 수정했다. 실패 테스트를 삭제하거나 생략하지 않았다. 기존 WS fresh_frame·ACK/상태·busy/offline·전체 한도·권한·DB 스키마는 유지한다.
- TDD: 신규 test_agent_current_target.py의 13건 실패를 먼저 확인했고 목록-only 및 offline 비대체를 보강해 최종15건으로 검증했다. 집중 `.venv/bin/python -m pytest server/tests/test_agent_current_target.py server/tests/test_agent.py server/tests/test_agent_multistep.py server/tests/test_visual_queries.py -q --tb=short` → 75 passed, 1 warning (1.45s). 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → 227 passed, 1 warning (11.81s). 기존 Starlette/httpx deprecation 경고다. TestClient 환경 문제로 승인된 샌드박스 밖에서 timeout60으로 실행했다. `git diff --check` 통과.
- 문서: decisions.md E-13 및 agent.md에 번호 해석·실시간 실행/완료 조건을 기록했다. 변경은 agent.py, 신규 회귀 테스트, 관련 문서/작업 기록이며 기존 단계 1~5 변경을 보존했다.
- not run/적용: 운영 서버 재시작, 실제 Android/카메라/VLM 장치 재질의, 브라우저 재검증은 not run. 실제 Qwen+Mock 장치 반복 결과는 운영 기기의 성공 보장이 아니다. 현재 실행 중인 서버는 모듈을 다시 로딩해야 수정이 반영되므로 기존 환경변수로 재시작해야 한다. 실제 장치의 busy/offline/timeout은 이후에도 명시적 오류로 처리한다.

## 2026-10-30 — Agent 단계 5 단일 자연어 입력 UI

- 범위: E-12, WEB-001/002/003, NFR-008/011. 기존 장치/알림 아래 Agent 질문·대화 내역·예시4개·전송/중지/대화 지우기를 추가했다. 기존 기간 분석/장치 직접 질의는 접을 수 있는 보조 영역에 보존했다. 서버/DB/REST/WS 계약 및 의존성은 변경하지 않았으며 단계 6 종합 검증·운영 정리는 진행하지 않았다.
- web/app.js는 기존 SSE 파서에 선택적 error 이벤트 전달을 추가해 Agent에서 partial 답변/sources를 보존한다. 기존 분석 호출의 오류 동작은 유지한다. 기존 mdLite와 textContent로 질문/답변/출처를 표시하고 서울 기준 기간·촬영/수신 시각·자료 부족·오프라인·한도/기한·부분 결과를 안내한다. 진행 상태는 기록 조회/스마트폰 질의/결과 정리로 표시한다.
- 대화 표시는 페이지 메모리의 최근10개 질문이며 새로고침/로그아웃/인증 만료 시 지운다. 질문별 독립 요청으로 이전 대화를 서버에 자동 전달하지 않으며 대화 원문을 브라우저 저장소에 저장하지 않는다. 기존 queries 감사 이력과 보조 질의 request_id 복구는 유지한다. 중지/지우기 후 즉시 재질의하며 이전 응답과 늦은 인증 오류가 새 요청/로그인 상태를 덮어쓰지 않도록 소유권 검사를 넣었다.
- UI: HTML의 중복 alarm-btn ID를 제거하고 CSS/JS 캐시 버전을 갱신했다. 모바일 버튼 줄바꿈을 막고, ResizeObserver로 critical 배너 높이를 반영해 스크롤 중 상단 상태바가 가려지지 않도록 했다. 실제 데스크톱/모바일 캡처에서 배치를 확인했다.
- 검증 도구: server/tests/agent_ui_browser.py + server/tests/browser/agent_ui.js. 실제 현재 HTML/CSS/JS를 격리 Chromium에 주입하고 합성 API/SSE로 입력/중복 방지/예시/진행/출처/UTF-8 바이트 분할/HTML 실행 방지/부분 오류/자료 없음/장치 미지정/잘린 스트림/중지·늦은 응답/인증 만료·로그아웃/10개 상한·저장소 무저장/알림/기존 보조 입력/반응형을 검사한다. 테스트 스크립트는 /static 밖에 두었다. 추가 패키지는 설치하지 않았다.
- 초기 브라우저 실행은 Snap 디버그 포트/종료 권한 및 고정 포트 충돌로 실패했다. 실패를 숨기지 않고 기존 캐시의 headless Chromium·격리 프로필·동적 포트로 해결했다. 테스트 하네스는 구현 전에 작성했지만 초기 실행은 환경 오류여서 UI 부재의 실행 증거로 간주하지 않았다. 화면 검토에서 발견한 모바일 버튼/배너 겹침 보완 후 최종 검사를 완료했다.
- 최종 검증: `node --check web/app.js`, `node --check server/tests/browser/agent_ui.js`, `git diff --check` 통과. `.venv/bin/python server/tests/agent_ui_browser.py` → 1280px 39 passed / 390px 39 passed, failures=[]. 캡처: /tmp/edge-vlm-agent-ui-{1280,390}.png 및 focused 버전.
- 관련 회귀: `.venv/bin/python -m pytest server/tests/test_m2_web.py server/tests/test_m2_dashboard.py server/tests/test_m2_admin_history.py server/tests/test_agent.py server/tests/test_analysis.py -q --tb=short` → 80 passed, 1 warning (1.80s). 기존 Starlette/httpx deprecation 경고다. TestClient/Chromium은 승인된 샌드박스 밖에서 실행했다. UI만 변경했으므로 영향별 정책에 따라 전체 Python suite는 not run; 직전 단계 기록212 passed와 구분한다.
- 문서: README UI 변경 기록, docs/agent.md의 화면 사용법·메모리/새로고침 정책·검증 명령, E-12 결정을 갱신했다. 기존 단계1~4 변경과 미추적 파일을 보존했다.
- not run/한계: 이번 단계의 실제 LLM/운영 서버/외부 Android·카메라·VLM/현장 시험은 not run. 브라우저 검증은 실제 Chromium+합성 응답이며 운영 환경 전체 통합 검증이 아니다. 이전 대화 참조는 지원하지 않으며 각 질문에 장치/기간이 필요하다. 클라이언트 중지는 이미 시작된 장치 추론 자체를 취소하지 않는다. 사용자별 ACL은 기존 단일 관리자 정책 그대로다.

## 2026-10-30 — Agent 단계 4 다단계 조회·비교 및 부분 답변

- 범위: E-11, SRV-003/004/006, NFR-004/007/011. 기존 native Agent와 조회/WS 질의 도구를 재사용했다. 기존 REST/WS·DB 스키마·웹 화면은 유지하며 단계 5 UI 통합, 예약/Job, 외부 Android/VLM 구현은 미진행이다.
- server/app/agent.py의 시스템 지시를 보강했다. 과거→현재 확인 순서, 기록만으로 답할 때 VLM 생략, 장치 name/ID 기반 비교, 어제 15~18시 시간순 정리, 관찰/해석·보이지 않음/존재하지 않음 구분, 검증되지 않은 확률 및 프레임 독립성 제한을 명시한다. 기본 반복6/전체120초는 유지하고 VLM 기본 시도 수를 1→2로 변경했다. 기존 명시 환경변수는 우선하므로 값이 1인 배포는 변경·재시작이 필요하다.
- 한도/기한/상위 LLM 장애 시 추가 LLM 호출 없이 실제 확보된 도구 원문으로 제한된 부분 답변을 delta로 제공한다. 이력은 중복 DB 기록을 제외한 시간순 앞20건/각400자, VLM 원문은 각1000자로 생략을 명시하며, 장치·기간·최신 촬영 시각·불확실성을 함께 제공한다. 기존 error 종결/code/message/sources를 유지하고 partial을 추가했다. 정상 생성된 답변도 일부 장치 실패/자료 잘림이면 done.partial=true다. 명시적 취소/권한 철회에는 부분 자료를 추가 공개하지 않는다.
- 요청 중 (장치ID, UTC 정규화 촬영시각)을 추적해 같은 촬영 시각의 live 결과에 same_capture_as/independent_confirmation=false/evidence_note를 role=tool로 전달하고 sources 및 답변에 독립 증거가 아님을 표시한다. 이력 촬영 시각과도 비교하며 서로 다른 장치는 별도로 취급한다. 기존 fresh_frame 전송을 재사용하고 프레임 해시나 이미지 업로드는 추가하지 않았다.
- TDD: 신규 다단계 테스트 첫 실행에서 7 failed/2 passed로 기본1회 한도, 부분 답변 부재, 촬영 중복 미표시를 확인했다. 이후 초과 도구 시도를 알기 위한 두 번째 LLM 응답까지 허용하는 올바른 기대치로 테스트를 수정했다(한도 감지 후 추가 호출 금지는 유지). 신규 test_agent_multistep.py 15건으로 A/B/C·도구 순서·VLM 무호출·3번째 VLM/7번째 LLM 금지·한도/timeout/장애의 부분 답변·오프라인 현장 누락·오프셋이 다른 동일 촬영 시각·권한 철회·명시적 취소·전체 기한 후 정리를 검증했다. 기존 실시간 한도 테스트는 명시적인 1회 설정과 새 error/partial 종결에 맞췄고 설정 fallback 기대값을 2로 변경했다.
- 최종 집중: `.venv/bin/python -m pytest server/tests/test_agent_multistep.py server/tests/test_agent.py server/tests/test_visual_queries.py server/tests/test_llm_config.py -q --tb=short` → 90 passed, 1 warning (1.66s). 전체: `.venv/bin/python -m pytest server/tests/ -q --tb=short` → 212 passed, 1 warning (12.04s). 기존 Starlette/httpx deprecation 경고다. TestClient 환경 문제를 피하기 위해 승인된 샌드박스 밖에서 timeout60으로 실행했다. `git diff --check` 통과.
- 실제 로컬 Qwen 검증: `.venv/bin/python /tmp/edge-vlm-agent-multistep-live.py`에서 기존 키를 getpass 비표시·메모리로만 사용했다. 운영 DB 대신 합성 이력, 현재 기준2026-10-30 12:00 Asia/Seoul, 자동 응답 Mock 소켓을 사용했다. A: get_devices→get_event_history→get_observation_history→request_visual_analysis(1회), B: get_devices→각 phone001/phone002 request_visual_analysis(2회), C: get_devices→각 장치 event/report 기간 조회(VLM0회), 모두 done·pending 정리·출처를 확인했다. C는 2026-10-29 15:00~18:00의 2건을 선택하고 종료 시각 기록을 제외했으며 새 queries가 생성되지 않았다. 실제 하드웨어/VLM이 아닌 합성 장치 결과다.
- 문서: docs/decisions.md E-11, docs/agent.md의 partial SSE/시나리오/중복 촬영/한도·한계 및 .env.example 기본값을 갱신했다. 키는 파일·로그에 저장하지 않았다. 기존 단계 1~3 작업과 미추적 파일은 보존했다.
- not run/한계: 실제 브라우저·외부 Android/카메라/VLM/현장 시험은 not run. 사용자별 ACL은 기존 단일 관리자 정책 그대로다. native 모델의 질문 해석과 도구 선택 정확성은 보장하지 않으며 실제 출처와 함께 확인해야 한다. 서로 다른 촬영 시각도 다른 프레임임을 검증하지 못한다. 공유 LLM 슬롯 보유와 장치 추론 취소 불가는 단계 3과 같다. 운영 적용은 설정 export 후 서버 재시작이 필요하다.

## 2026-10-30 — Agent 단계 3 실시간 VLM 질의 도구

- 범위: E-10, SRV-003/006, P-06~P-10/P-13~P-15, NFR-003/004/007/009. 사용자 요청에 따라 request_visual_analysis(device_id,prompt)를 Agent에 등록했다. 단계 4 시나리오·UI 통합·스케줄러·외부 Android/VLM 재구현은 미진행이다.
- server/app/queries.py의 QueryService로 기존 REST 질의의 DB 생성·UUID·build_query·WS 전송을 추출해 재사용했다. 기존 /ws/v1/devices/{device_id}, query/query_result 스키마, REST 202/1초 폴링 응답 및 P-14 장치 DEVICE_BUSY 계약은 유지한다. Agent는 진행 중인 관리자/Agent 질의가 있으면 새 요청을 보내지 않는다. 발송 예약은 같은 asyncio.Lock에서 처리하고 소켓 전송 중 전역 잠금을 보유하지 않는다.
- VisualAnalysisTool은 기존 관리자 인증과 VisualAnalysisArgs 스키마를 강제한다. 질문·장치·요청 ID·답변·촬영 시각·추론 시간·수신 시각·오류를 JSON으로 반환한다. 촬영 메타데이터는 Agent 대기 중 메모리에만 보존하며 완료/오류/timeout/취소 시 정리한다. DB 스키마와 기존 GET /queries 응답은 변경하지 않았다.
- main.py의 결과 수신은 기존 DB terminal 전이 후 metadata를 전달한다. request_id/device_id 및 현재 활성 소켓 확인, 수신 시 만료 sweep으로 늦은 결과와 교체된 소켓의 응답을 무시한다. Agent 취소/전체 기한은 로컬 요청 failed/INTERNAL_ERROR로 종결하고 재전송하지 않는다. 장치 추론 자체를 취소하는 프로토콜은 추가하지 않았다.
- Agent의 native 도구 목록·시스템 안내·출처 형식에 실시간 도구를 추가했다. 현재 장치 확인 후 단일 온라인 장치 선택 또는 장치 선택 안내를 지시한다. 촬영 시각을 출처에 표시하고 실시간 실패 및 다른 관찰 근거가 없는 경우 현재 상황을 확정하지 않는다. 독립 설정 EDGE_VLM_AGENT_VISUAL_TIMEOUT_SEC(기본60,1~120), EDGE_VLM_AGENT_MAX_VISUAL_CALLS(기본1,1~32)를 추가했다. 전체 Agent 기한(기본120초)도 유지한다.
- TDD: test_visual_queries.py가 신규 queries 모듈 부재로 collection 실패하는 것을 먼저 확인했다. 신규 17건은 정상/인자/권한/오프라인/동시 진행/두 장치 역순 응답/실패/지연/취소/정리/오래된 소켓/만료/발송 실패/전체 기한/VLM 횟수 한도 및 Mock native LLM→실제 FastAPI WS→최종 답변을 검증한다. 기존 Agent 화이트리스트 테스트는 새 허용 도구와 비허용 재부팅 도구로 갱신했고 설정 경계 4건을 추가했다.
- 최종 집중: `.venv/bin/python -m pytest server/tests/test_visual_queries.py server/tests/test_agent.py server/tests/test_m1_protocol.py server/tests/test_llm_config.py -q` → 95 passed, 1 warning (10.38s). 전체: `.venv/bin/python -m pytest server/tests/ -q` → 197 passed, 1 warning (12.15s). 기존 Starlette/httpx deprecation 경고다. TestClient 환경 문제를 피하기 위해 승인된 샌드박스 밖에서 timeout 60으로 실행했다. `git diff --check` 통과.
- 실제 로컬 LLM 결합 검증: `.venv/bin/python /tmp/edge-vlm-agent-visual-live.py`로 사용자 제공 키를 getpass 비표시·메모리에서만 사용했다. 임시 DB/합성 phone001 및 Mock WS 장치로 두 질문을 시험했다. 명시 장치 현재 확인→request_visual_analysis, 장치 없는 사람 유무→get_devices→request_visual_analysis, 모두 실제 Qwen native tool_calls·기존 query/ack/query_result·촬영 시각·정상 done·pending 정리를 확인했다. 운영 DB나 운영 장치에 요청하지 않았으며 키를 저장하지 않았다.
- 문서: E-10, docs/agent.md, .env.example에 공유 발송/결과 스키마/한도/취소/운영 한계를 기록했다. 실제 브라우저 화면, 외부 Android/카메라/실제 VLM 프레임/현장 시험: not run. 실제 Qwen+Mock WS 성공은 외부 장치 검증 완료를 의미하지 않는다.
- 알려진 제한: 기존 단일 관리자 권한 정책 유지. 취소 후 장치 추론은 계속될 수 있으나 로컬 결과는 종결·무시된다. 실시간 촬영 metadata는 영속하지 않는다. Agent는 장치 대기 중에도 기존 공유 LLM 슬롯을 보유한다. 기존 단계 1/2 변경과 미추적 파일은 보존했다.

## 2026-10-30 — Agent 단계 2 읽기 전용 native Tool Calling

- 범위: E-09, SRV-004/006, WEB-003 확장, NFR-001/002/007/011. 사용자 요청에 따라 별도 POST /api/v1/agent와 AgentService를 구현했다. 기존 기간 분석/장치 API·WebSocket·웹 화면·DB 스키마를 유지했다. Agent 단계 3, 스마트폰 질의, UI 통합, 예약/Job은 미진행이다.
- native 선행 검사: 최초 환경 키 미설정, 샌드박스 안 ConnectError, 밖 /v1/models 401을 확인했다. 사용자 제공 키를 비표시 getpass로 받아 메모리에서만 사용한 뒤 설정 모델 존재 및 native get_devices tool_calls/finish_reason=tool_calls, assistant 메시지→role=tool→후속 최종 stop 응답을 확인했다. 키를 파일·환경 템플릿·로그에 저장하지 않았다.
- server/app/agent.py: 기존 analysis.new_client 및 AnalysisService.lock 재사용. 허용 읽기 도구 3개와 Pydantic 인자 검증, native tool_call_id 연계, 잘못된 도구/인자 거절, 요청별 messages/출처 분리, 빈 근거·빈 이력 안내, 서버 구성 출처와 관찰/수신 시각 표시. 도구 자료는 tool role로만 전달하며 신뢰할 수 없는 자료임을 system에 명시한다. 문자열 파싱으로 함수 실행하지 않는다.
- config.py의 시작 시 환경변수로 반복 6/도구 12/전체 120초/LLM 개별 60초/도구 개별 5초 기본 한도. 대기를 포함한 전체 기한, 누적 messages+tools 바이트 제한, 취소 후 공유 슬롯 해제를 구현했다. llm_config.py는 extra_body가 tools/tool_choice/parallel_tool_calls를 덮어쓰지 못하게 했다. 로그에는 요청 ID·반복·허용 도구명·결과 코드·소요 시간만 남긴다.
- TDD: 신규 agent 모듈 부재로 collection 실패를 먼저 확인했다. 신규 test_agent.py 28건과 설정 테스트 7건을 추가했다. native 연쇄·출처·빈 기록·인자/화이트리스트·인증·한도·개별/전체 timeout·취소·대기·요청 분리·공유 슬롯 직렬화·누적 컨텍스트·오류 마스킹·로그·별도 API를 검증한다.
- 최종 집중: `.venv/bin/python -m pytest server/tests/test_agent.py server/tests/test_agent_tools.py server/tests/test_analysis.py server/tests/test_llm_config.py -q` → 114 passed, 1 warning (1.12s). 전체: `.venv/bin/python -m pytest server/tests/ -q` → 176 passed, 1 warning (10.78s). 기존 Starlette/httpx deprecation 경고이며 TestClient 환경 문제 때문에 승인된 샌드박스 밖에서 timeout 60으로 실행했다. `git diff --check` 통과.
- 실제 Qwen 서비스 검증: 운영 DB 대신 메모리 DB, 합성 phone001 1대 online + 관찰 2건 + 이벤트 1건, 기준 2026-10-30 12:00 Asia/Seoul로 고정했다. 접속 장치 수→get_devices, 지난 1시간 변화→get_observation_history(2건)+get_event_history(0건), 오늘 중요 이벤트→get_devices+get_event_history(1건), 모두 done 및 답변의 장치 ID·출처를 확인했다. queries 0건으로 스마트폰 요청이 없음을 확인했다. 임시 재현 스크립트: `.venv/bin/python /tmp/edge-vlm-agent-live-check.py` (키 비표시 입력 필요). Mock 결과와 별개인 실제 로컬 서버 결과다.
- 문서: E-09 및 docs/agent.md에 API/SSE·설정·한계·검증 절차를 기록하고 .env.example에 비밀 없는 Agent 한도를 추가했다. docs/agent-tools.md에서 단계 2 문서를 연결했다. 운영 서버에서는 기존 키 환경변수를 별도로 export한 뒤 재시작해야 하며 이번 검증은 실행 중인 운영 프로세스의 환경을 바꾸지 않았다.
- 한계/not run: 실제 브라우저/UI 통합 및 외부 Android/VLM 연동은 not run. 사용자별 ACL은 기존 단일 관리자 정책 그대로다. SQLite 읽기 thread는 취소 후 강제 종료하지 못하지만 응답은 버리고 후속 LLM 호출을 중단한다. 모델의 해석 정확성과 프롬프트 주입 완전 방어를 보장하지 않으며 실제 출처와 불확실성을 함께 확인해야 한다. 기존 미추적 파일과 단계 1 변경은 보존했다.

## 2026-10-30 — Agent 단계 1 읽기 전용 조회 도구

- 대상: docs/codex_edge_vlm_agent_prompts.md 단계 1, SRV-004/006, NFR-001/002/007. 기존 WS/REST/UI·설정·DB 스키마를 유지했다. 단계 2, LLM Tool Calling, 실시간 장치 질의, 예약/Job은 구현하지 않았다.
- 신설 server/app/agent_tools.py: AgentTools.get_devices/get_observation_history/get_event_history, Pydantic 입력·출력 JSON 스키마, 안전한 ToolError. 타임존 포함 ISO 문자열·장치 ID·정수 limit 검증, 최대 31일/200건/96,000바이트, limit+1 초과 감지와 truncated 표시, 수신 시간 [start,end) 순서 및 자료 출처를 제공한다. 빈 결과는 성공, 오프라인 장치 이력도 조회한다. 오늘/어제는 Asia/Seoul 자정 경계로 결정적으로 변환한다.
- Database.reports_between에 선택적 장치/종류 SQL 필터를 추가했다. 기존 기본 호출은 전체 장치 report/event 조회를 유지한다. auth.validate_admin으로 기존 인증 본문을 추출해 REST와 Tool에서 공유하며 매 호출 검사한다. 현재 단일 관리자는 모든 장치 접근 가능하며 사용자별 ACL을 신설하지 않았다. 인증은 모델 인자 스키마에서 제외했다.
- 신규 test_agent_tools.py 31건: 장치/종류 필터와 limit 적용 순서, 시작 포함·종료 제외·다른 오프셋·시간순, 출처 및 비밀/추가 payload 제외, 빈/오프라인/미등록, 잘못된 인자, 무인증/오류·폐기 토큰, 명시적 개발 인증 생략, 건수/UTF-8 바이트 한도, 서울 상대 날짜를 검증했다. 구현 전 신규 모듈 부재로 collection 실패를 먼저 확인했다.
- 검증: `.venv/bin/python -m pytest server/tests/test_agent_tools.py server/tests/test_analysis.py -q` → 60 passed, 1 warning (0.89s). `.venv/bin/python -m pytest server/tests/ -q` → 141 passed, 1 warning (10.83s). 기존 Starlette/httpx deprecation 경고다. `git diff --check` 통과.
- 실행 환경: 샌드박스 내 첫 집중 실행은 신규 29건 후 기존 TestClient 단계에서 멈춰 중단했다. 신규 Tool 단독은 29건 통과했다. 이후 경계/스키마 테스트 2건을 추가한 최종 집중·전체 실행은 승인된 샌드박스 밖에서 timeout 60으로 완료했다. 실패 테스트를 삭제하거나 생략하지 않았다.
- 사용법·스키마·오류·운영 경계를 docs/agent-tools.md에 기록했다. 한도 초과 시 결과를 완전한 기간 자료로 취급하면 안 된다. last_seen_at은 기존 연결 종료에서도 갱신되므로 촬영/관찰 시각과 구분한다.
- not run: 실제 LLM/native Tool Calling, 실제 브라우저, 외부 Android/VLM 연동. 이번 단계는 네트워크를 호출하지 않는 내부 조회 계층이며 다음 단계의 검증은 미완료다. 기존 미추적 AGENTS.md_old와 프롬프트 문서는 보존했다.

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
