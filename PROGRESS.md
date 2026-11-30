# 진행 기록

## 2026-11-30 — 모델 연결 및 답변 표시 개선 GitHub 커밋/푸시

- 사용자 ‘github에 커밋해’ 요청에 따라 앞선 모델목록 응답검증/SGLang30000·Qwen3.6 설정과 답변 보조정보 간결화·색상완화 변경을 함께 커밋/푸시한다. fetch 결과 로컬0fdbc95보다 원격main이10커밋 앞서 있었으며 실파일차이는 README.md와 AndroidApp/app-debug.apk뿐이었다. 작업과 비중첩임을 확인하고 origin/main(5f1c568)으로 fast-forward했다. Android 구성요소를 수정하거나 인수하지 않았다.
- 대상은 config.json, server의 공통모델목록 검증/관련시험, web답변표시/브라우저시험 및 개발·작업기록이다. 기존 운영 runtime-config.json과 미추적 docs/design/chatgpt_generated_2504.png는 제외해 보존한다. 실제키/운영DB/캡처는 추가하지 않는다.
- 변경내용·스테이징범위와 `git diff --check`를 검토한다. 코드추가수정 없음. 이전 검증(전체1389통과/기존설정6실패, 관련145통과, Chromium라이트/다크1280·390 각108통과)을 사용하며 이번 커밋요청에서 pytest/브라우저 재실행은 **not run**이다. 실제모델/단말·운영반영도 **not run**. 최종커밋해시/푸시결과는 Git기록과 최종응답으로 확인한다.

## 2026-11-26 — 질의 답변 하단 보조 정보 정리 (WEB-003, E-12/34)

- 사용자 예시의 조회출처/수신/완료상태·최신관찰·긴불확실성 문구가 본문과 같은 강도로 중복 표시됐다. 웹 표시에서 서버가 생성한 완성된 출처/안내 꼬리말만 분리하고, 관찰시각과 짧은 안전안내로 요약했다. 본문·API/SSE·서버 원문은 변경하지 않았다. 상세출처는 기존 접힌 조회근거에 유지하고 긴 관찰한계도 그 안에서 확인할 수 있다.
- 일부실시간 실패 및 같은촬영 반복 경고는 기본화면에 유지한다. 꼬리말이 없는 일반답변/스트리밍 미완성본문/뒤에 SMS영수증 등이 붙는 경우는 기존 그대로 렌더링한다. 원본문/시각의 HTML 이스케이프와 로컬시각 표시를 유지한다.
- 보조안내는 본문보다 작은 글자와 라이트/다크 공통 muted 회색·얇은 경계로 구분하고 조회근거의 진한글씨/파란경계를 낮췄다. CSS/JS 캐시 버전20261126-answer-notes1 갱신. 서버 변경/재시작 없이 웹 새로고침으로 적용한다.
- 검증: `node --check web/app.js`, `git diff --check` 통과. `.venv/bin/python server/tests/agent_ui_browser.py` 및 `--dark`는 각각1280/390폭 **108 passed, failures 없음** (`/tmp/edge-vlm-answer-notes-light.log`, `/tmp/edge-vlm-answer-notes-dark.log`). 신규6검사로 본문·안전문구·시각 보존/중복삭제/실패·반복경고/미완성본문/XSS/모바일폭을 확인했다. 기존 출처펼치기 전체200기록도 보존됐다.
- 별도 테스트없는 예시렌더링(`/tmp/edge-vlm-answer-preview.py`)으로 라이트/다크1280/390 화면을 생성하고 모바일라이트·데스크톱다크 이미지를 검토했다. 캡처: `/tmp/edge-vlm-agent-Asia-Seoul-ui-focused-390.png`, `/tmp/edge-vlm-agent-dark-Asia-Seoul-ui-focused-1280.png` 등.
- 전체pytest/서버API시험·실모델·운영브라우저·외부Android/VLM/M5: **not run** (웹 표시 변경 범위). 앞선 모델연동 수정 및 사용자 운영설정/미추적이미지는 보존했다.

## 2026-11-26 — SGLang Qwen3.6-35B 전환의 모델 목록 오류 (E-06/09, SRV-004/006)

- 사용자 로그는 GET9000/v1/models 200 직후 `_base_client.py:295 AttributeError`였다. 사용자가 제공한 SGLang30000 응답은 정상 `data` 목록이고 모델ID도 `Qwen3.6-35B`로 일치했다. 실제 읽기 전용 확인에서9000은200 `text/html`/비JSON,30000은키 없는 요청에401을 반환했다. 잘못된 포트의 HTML을 SDK가 모델 페이지로 변환하다 실패한 원인이다. 인증 키/응답 원문은 기록하지 않았다.
- 사용자가 변경한 모델명은 보존하고 config.json의 base_url만 `http://127.0.0.1:30000/v1`로 수정했다. `LOCAL_LLM_BASE_URL` 환경변수는 JSON보다 우선한다. 이 검사 프로세스에는 해당 주소 환경변수와 LLM키가 없으며 운영 프로세스 환경/재시작은 확인하지 않았다.
- analysis.model_available에서 SDK raw response를 통해 기존 인증/상태/타임아웃 처리를 유지하며 JSON객체/data배열/모든id문자열을 검증한다. HTML/최상위배열/불량목록은 본문 공개 없이 LLM_BAD_RESPONSE와 /v1/models·base_url 확인 안내로 종료한다. 정상목록의 모델누락은 기존 LLM_MODEL_MISSING을 유지한다. Agent/분석/감시 판정에 공통 적용하고 REST/WS·DB·도구 실행 정책은 유지했다.
- TDD: 신규 Agent5건 최초5실패로 HTML과배열의 사용자로그와 동일한 SDK AttributeError 및 data불량을 재현했다. 신규 공통13건은 정상JSON·잘못된/없는Content-Type, 새모델/다른모델/빈목록/정확ID매칭과401전파를 검증한다. 기존 분석모의응답의 옛모델 고정값을 현재설정으로 변경하고 cwd독립 설정시험은 저장소JSON과 임시cwd의 다른JSON을 대조하도록 보완했다. 시험 삭제/skip 없음.
- 최종 집중 `.venv/bin/python -m pytest server/tests/test_llm_models.py server/tests/test_agent.py server/tests/test_analysis.py server/tests/test_monitor_evaluator.py server/tests/test_llm_config.py -q --tb=short` → **173 passed, 기존설정2 failed,1 warning (5.67s)**. 실패는 runtime의 도구8초/최대VLM4회와 기대5초/2회의 차이다. 앞선 Agent/분석/감시·새모델목록 집중145건은 모두통과(6.05s)했다.
- 최종 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **1389 passed, 기존설정6 failed,1 warning (49.04s)** (`/tmp/edge-vlm-model-discovery-final.log`). 실패6건은 이전기록과 같은 LLM환경경계2/runtime기본값2/SMS한도2다. `git diff --check` 통과. 문서/기록 이외 최종코드의 추가 변경 없음.
- 기존 runtime-config.json과 미추적 디자인 이미지는 보존했다. 실제 SGLang chat/tool/stream 호출·운영서버 재시작·브라우저·외부Android/VLM·M5 인수는 **not run**이다. 적용에는 올바른 키를 서버 환경변수로 설정하고 서버 재시작이 필요하다.


## 2026-11-11 — 누적 Agent 개선 GitHub 푸시 요청의 커밋 준비

- 사용자가 ‘푸시해’로 누적 변경의 커밋/원격 반영을 승인했다. main/origin main 기준03263e1이 같은 상태임을 fetch 후 확인했다. 자연어 공통계획·SMS 표현·명시 현장/전체 이력·오늘 경계·알림 목록 삭제의 코드/프롬프트/테스트/문서를 명시 경로로 스테이징한다.
- 기존 운영 runtime-config.json 조정(확인1회/도구8초/VLM4회/SMS9·23)과 미추적 docs/design/chatgpt_generated_2504.png는 커밋에서 제외하고 보존한다. 비밀정보·운영 DB/이미지/단말 릴리스 파일을 추가하지 않는다.
- 마지막 실제 검증은 전체1371 passed/기존설정6 failed/경고1(49.83s), 집중251 passed(2.43s), 기존 의미계획 UI Chromium1280/390 각102통과다. 코드 추가 변경 없이 git diff --check·스테이징 범위를 확인하며 결과 갱신 목적으로 시험을 반복하지 않는다. 실모델/운영삭제/SMS/실기기 인수·서버 재시작은 not run이다.
- 이 항목은 커밋 준비 기록이며 실제 커밋 해시/원격 푸시 결과는 Git 기록과 최종 응답으로 확인한다. 적용 시 서버 재시작이 필요하다.


## 2026-11-11 — 현장 생략 이력은 모든 등록 현장에 적용 (E-29/34/36, 사용자 명시 변경)

- 사용자는 `지난 1시간 동안 어떤 변화가 있었어?`에서 현장을 지정하지 않으면 모든 현장을 조회하도록 지시했다. 기존 일반 이력의 ‘온라인 한 대 자동선택·여러 대면 질문’ 기본값을 폐기하고 등록 전체(오프라인 저장기록 포함)로 통일했다. 현재 새프레임/감시의 연결 전체 기본값은 유지하며 모델/운영 설정은 바꾸지 않았다. 구현 전 결정·영향 시험을 기록했다.
- resolve_targets(history=True), 직접 기간 _history_summary_scope, legacy _history_meaning_scope의 기본 대상 및 load_history를 복수 대상 스냅샷으로 변경했다. 같은 요청시점의 기간으로 각 현장의 보고·이벤트를 모두 읽어 실제 데이터를 요약에 제공한다. 명시대상/대화참조는 제한을 유지하고 미등록 번호·혼동 이름은 전체로 확대하지 않는다. 모델이 대상을 생략했다고 해석해놓고 단일device_id를 보충한 경우도 등록 전체로 보정한다.
- native 이력 도구도 원문/등록목록 대상 정책을 따른다. 하나의 model tool_call에 대해 서버가 실제 단일장치 조회를 확장하며 sources는 각 실제 대상, 복수 tool 응답은 scope=all_registered/results와 origin=server_default_all로 구별한다. native 호출을 생성한 것처럼 꾸미지 않고 각 실제 조회를 기존 도구/시간/입력·권한 한도에 포함한다. 두 번째 현장 오류/한도로 전체를 못 읽으면 확보한 실제 자료를 보존한 부분 답변으로 종료한다.
- 프롬프트·docs/agent.md·agent-tools.md의 기존 단일 온라인 기본값을 전체 이력으로 정리했다. 같은 이름의 장치가 여러 개일 때는 필요한 대상만 확인하고 과거 기록이 없는 현장도 실제0건으로 표시한다. 단일 API/도구 스키마·REST/WS·DB·웹/Android 변경 없음. 이전 이력/삭제/SMS 수정·운영설정·미추적 이미지는 보존했다.
- TDD 신규 최초8건 전부 실패(`/tmp/edge-vlm-history-all-before.log`,8 failed,1 warning,0.32s)로 직접/의미/legacy/native×온라인/오프라인2대의 누락을 재현했다. 최종 신규16건은4경로 전체의 실제 입력·현장별 동일기간/보고·이벤트, 명시/미등록/혼동대상3종의 비확대, 모델 임의단일ID 보정, 전체0건·미요약, 직접/native의 호출한도와 두번째현장 장애의 실제자료 부분답변을 검증한다. 기존 무대상=질문 시험은 사용자 정책 변경대로 전체4개 이력 조회를 확인하고, 별칭 해석 시험은 복수 scope 내부 타입을 반영했다. 시험 삭제/skip 없음.
- 집중 `.venv/bin/python -m pytest server/tests/test_history_all_default.py server/tests/test_agent_history_summary.py server/tests/test_history_explicit_device.py server/tests/test_history_open_day.py server/tests/test_device_aliases.py server/tests/test_agent_semantic_plan.py server/tests/test_agent.py server/tests/test_agent_multistep.py -q --tb=short` → **251 passed,1 warning (2.43s)** (`/tmp/edge-vlm-history-all-focused-final.log`).
- 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **1371 passed,기존설정6 failed,1 warning (49.83s)** (`/tmp/edge-vlm-history-all-full.log`). 실패는 이전과 같은 LLM설정경계2/runtime기본값2/SMS한도2이며 운영 조정을 보존했다. `git diff --check` 통과.
- not run: 실제 로컬 모델·운영 자료 재질의/SMS·외부 Android/VLM 인수·브라우저(웹 변경 없음). 코드/캐시된 프롬프트 반영을 위해 서버 재시작이 필요하다. 운영 서버 재시작·커밋/푸시는 실행하지 않았다.


## 2026-11-11 — 오늘 관찰 요약의 미래 기간 오인 수정 (E-29/34/36)

- 사용자 요청 `오늘 관찰한 내용을 요약해줘`는 정상적인 하루 관찰 요약이다. 기존 E-36 공통 계획이 E-29에서 서버 확정한 오늘00:00~다음날00:00 범위의 종료를 일반 미래 조회로 거부해 PLAN_CLARIFY를 반환했다. 기존 달력 전용 경로/legacy 의미 복구는 허용하던 하루 경계를 신규 계획에서 놓친 회귀다. 또한 ‘관찰한 내용’이 관찰보고 전용 범위 명사에서 빠져 의미 계획으로 흘렀다.
- agent_plan.resolve_history_period는 원문 달력 우선·일반 범위검증과 같은 대화의 실제 오늘 범위 참조를 함께 처리한다. 서버 확정 하루 경계만 미래 종료 거절과 구분하며 일반 미래·모호한 세부기간·역전/naive/31일초과는 유지한다. agent.calendar_report_scope는 관찰한 내용/관찰 내용도 기존 report 전용 선조회로 연결한다. 대상 생략 시 등록전체/오프라인 포함,0건 정상안내, 실제 보고만 모델에 전달한다.
- 조회 계약은 기존 로컬00:00~다음날00:00/수신시각 기준/[시작포함,끝미포함)을 유지하며 미래 관찰을 생성하지 않는다. 새프레임/감시/SMS·REST/WS·DB·Android/UI/운영설정 변경 없음. 오늘의 현재 저장 자료와 미관찰 시간은 구별한다.
- TDD 신규 최초5건 모두 실패(`/tmp/edge-vlm-today-history-before.log`,5 failed,1 warning,0.29s)로 사용자 원문/뉴욕DST/일반 의미 계획/모델 범위오류·같은기간 참조를 재현했다. 최종 신규12건은 서울/뉴욕25시간 하루·시작/끝경계·오프라인 보고/범위밖 제외, 서버 범위가 모델 범위보다 우선, 같은기간/다른장치, 실제 미래/오늘오후의 거절,0건 및 인용/부정/세부기간/문자혼합 비확대를 검증한다. 기존 시험 삭제/skip 없음.
- 집중 `.venv/bin/python -m pytest server/tests/test_history_open_day.py server/tests/test_calendar_report_summary.py server/tests/test_calendar_event_summary.py server/tests/test_agent_semantic_plan.py server/tests/test_agent_history_summary.py server/tests/test_history_explicit_device.py server/tests/test_agent.py -q --tb=short` → **201 passed,1 warning (2.09s)** (`/tmp/edge-vlm-today-history-focused-final.log`). `git diff --check` 통과.
- 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **1355 passed, 기존 설정6 failed,1 warning (50.34s)** (`/tmp/edge-vlm-today-history-full.log`). 이전과 동일한 LLM설정경계2/runtime기본값2/SMS한도2 실패이며 운영 설정은 보존했다.
- not run: 실제 모델/운영 자료 재질의·외부 Android/VLM 인수·브라우저(웹 변경 없음). 서버 재시작 후 반영이 필요하다. 이전 공통 계획/삭제/이력/SMS 수정과 운영설정·이미지는 보존했다.


## 2026-11-11 — 알림 패널 이름 인용과 ‘목록 모두 지워/모든 알림을 삭제해’ 인식 수정 (E-35/36)

- 사용자3문장은 감시 Job이 아닌 알림 이력 전체 삭제다. 기존 _alert_history_delete는 instruction_text로 인용한 `최근 감시 알림` 제목을 제거해 감시 변경으로 흘렀고, 제목이 남아도 단일 전체문장 검사가 `에 있는 목록`과 `지워/삭제해`의 단독 명령형을 거절했다. 실제 알림0건은 list_monitor_alerts의 기본 미확인 범위일 수 있으므로 운영DB 건수를 추정하지 않았다.
- agent_alerts.py에서 알림 처리에 한해 정확한 패널 이름의 인용만 대상 이름으로 보존한다. 전체 지시/예시/SMS 본문은 명령으로 승격하지 않는다. 대상·전체 범위·삭제 동작을 분리해 조사/목록 연결어·명령형/정중형을 처리하며, 수치 기간·특정 장치/읽음상태/추가 작업은 전체삭제로 확대하지 않는다. 해당 요청은 native 감시 Job 삭제/조회로 보내지 않는다.
- 실제 삭제 서비스·소유권·최대1000건·같은대화120초 확인·스냅샷/동일turn영수증을 유지한다. 알림0건은 모델을 호출하지 않고 done/empty로 끝난다. 감시 Job/평가·SMS원장과 미리보기 이후 새 알림을 보존한다. UI·DB·REST/WS·Android/운영설정 변경 없음. docs/agent.md·monitor-jobs.md·결정/작업 현황을 보완했다.
- TDD: `.venv/bin/python -m pytest server/tests/test_monitor_alert_delete.py -q --tb=short` 최초 **13 failed, 25 passed (3.39s)** (`/tmp/edge-vlm-alert-phrase-before.log`). 신규22건은 사용자3문장 포함 표현10종의 read/unread 실제 미리보기→확인삭제/새알림·Job보존,0건3종, 인용지시/문자본문·부정/시간·장치·읽음하위범위/추가행위/전체범위미지정9종의 비확대를 검증한다. 기존 시험 삭제/skip 없음.
- 집중 `.venv/bin/python -m pytest server/tests/test_monitor_alert_delete.py server/tests/test_monitor_alerts.py server/tests/test_monitor_delete.py server/tests/test_agent_semantic_plan.py server/tests/test_agent_repeat.py -q --tb=short` → **152 passed, 1 warning (9.63s)** (`/tmp/edge-vlm-alert-phrase-focused.log`).
- 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **1343 passed, 기존 설정6 failed, 1 warning (49.19s)** (`/tmp/edge-vlm-alert-phrase-full.log`). 실패는 기존 LLM설정경계2/runtime기본값2/SMS한도2이며 운영 설정을 바꾸지 않았다. `git diff --check` 통과.
- not run: 실제 모델·운영 알림 삭제/SMS·실기기 인수·브라우저(웹 코드 변경 없음). 서버 재시작 후 코드 적용이 필요하다. 기존 공통 의미 계획/이력/SMS 수정과 운영 설정·이미지는 보존했다.


## 2026-11-11 — E-36 공통 의미·실행 계획 개선 구현 (사용자 승인)

- 승인: 사용자가 E-36 검토 제안에 ‘개선해줘’로 구현을 승인했다. 구현 전 결정 문서에 채택/영향 시험을 보완했다. 미등록 장치/번호·권한·삭제 확인을 완화하지 않고 언어 해석 기회와 일관된 실행 계획을 개선했다. 이전 이력/SMS 수정·운영 runtime-config.json 조정·미추적 이미지는 보존했다.
- RequestMeaning은 기존 스키마와 호환되는 steps(history/current/monitor/sms/explain), 복수device_ids/target_scope, condition_text/query_prompt, clarification/use_previous_period를 추가했다. 의미 없는 빈 결과는 기존 native 지시의 거절로 취급하지 않는다. 일반 구어체/미확정 감시는 실패 전에 해석하고 명시 숫자 기간과 원문 등록 장치를 우선한다. 정확히 처리하던 직접 등록/조회는 유지한다.
- agent_plan.py는 원문/등록목록으로 대상 검증, 같은 세션/대화의 조회 대상·기간 참조, 공유 CompletionBudget을 담당한다. 현재 전체 조회를 동시에 실행하고 history→current→sms는 자료 확보 후 한 번만 요청한다. 모든 현재 확인 실패 시 상황 요약 SMS는 미발송이다. 신규 감시는 서버 서비스로 실제 등록하며 복수 장치의 idempotency key를 구분한다. source origin=server_plan, 새REST/WS/DB/Android 변경 없음.
- 네이티브 인자 사전검증 실패도 해석·교정으로 연결하고, 감시 JSON 형식 교정은 외부 실행 전1회만 수행한다. 실패 뒤 재교정을 반복하지 않으며 잘못된 모델 형식과 실제 미확정 정보를 구분한다. 해석/교정/native 호출은 기존 max_iterations·전체/개별 기한·입력/도구 한도를 공유하며 한도를1로 설정하면 기존 native1회 경로를 유지한다.
- 일반 명사 현장/장치를 미등록 ID로 취급하지 않고 실제 미등록/혼동 번호는 차단한다. 문장의 기간 수정 ‘말고’와 SMS 발송 부정을 분리하며 현재 단일번호/인용본문/SMS지원·원장·삭제스냅샷·소유권 검증은 유지한다. 구조화 참조는 실제 조회 target IDs/기간만 기존30분/128개 메모리에 두고 새대화/세션 경계를 지키며 번호/본문/관찰원문을 새로 저장하지 않는다.
- 활성 프롬프트: agent_system 131행/14,530B→45행/10,991B, agent_request는 목적/steps/대상/기본값/기간/SMS/확인 기준으로 정리했다. ‘현재 현장 전체’와 ‘기타 과거 조회의 대상 확인’을 분리하고, 예시를 문구 허용 목록처럼 취급하지 않도록 했다. 5종 프롬프트 시작 검증 통과. 모델/추론 옵션은 변경하지 않았다.
- TDD: 최초 신규6건 모두 실패(`/tmp/edge-vlm-semantic-before.log`)로 구어체/일반명사·복수대상 등록 누락을 재현했다. 최종 test_agent_semantic_plan.py 신규26건은 구어체5종/복수SMS/전체현재3종/대화참조와새대화/미등록2종/진짜확인/이력→현재→SMS/같은기간·명시다른장치/형식교정/native필드누락/공유한도/원문기간/단일현재번호3종/동일turn/카메라실패/SMS부정범위/등록부정 검증이다.
- 집중 중 기존 시험과의 차이는 선해석 호출/공유 검토 한도를 반영했다. test_agent_multistep은 해석+native 총6회 이후7번째 호출 없음, 기존 native 전용 custom transport는 의미 결과{}를 별도 처리한다. 부정/미래/혼합 이력은 선해석을 허용해도 실제 이력/Job/query가 실행되지 않음을 계속 검사한다. 형식 오류는 같은 불량 결과를 교정에도 반환해1회 뒤 실패하도록 시험했다. 기존 시험 삭제/skip 없음.
- 검증: 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **1321 passed, 기존 설정6 failed, 1 warning (48.29s)** (`/tmp/edge-vlm-semantic-full-final.log`). 실패6건은 이전과 같은 LLM설정경계2/runtime기본값2/SMS한도2이며 운영 조정을 바꾸지 않았다. 최종 교정 재진입 방지 보완 후 `.venv/bin/python -m pytest server/tests/test_agent_semantic_plan.py server/tests/test_monitor_creation_recovery.py -q --tb=short` → **48 passed, 1 warning (0.67s)** (`/tmp/edge-vlm-semantic-repair-final.log`).
- UI `.venv/bin/python server/tests/agent_ui_browser.py --timezone Asia/Seoul` → **1280/390 각각102 passed, failures=[]** (`/tmp/edge-vlm-semantic-ui.log`). 웹 코드를 바꾸지 않아 자산 버전은 유지했다. `git diff --check` 통과.
- not run: 실제 Qwen의24개 구어체/반복 성능·응답시간 인수(현재 실행환경 키 미설정, 값/비밀 출력 없음), 운영Job/SMS 발송·실제 Android/VLM/M5. 코드·프롬프트 적용을 위한 서버 재시작은 필요하며 운영 서버 재시작/실제 질의는 실행하지 않았다. 합성 시험 통과를 실제 언어 일반화나 단말 인수로 주장하지 않는다.


## 2026-11-11 — Agent가 과도하게 문구에 의존하는 문제의 전반 검토 (E-36 제안)

- 사용자 요청은 전체 검토다. Agent/관리/SMS/기간/조건평가 코드와 5종 프롬프트, 기존 E-27 fallback·기본값 결정/메모리·설정/수용 시험을 읽었다. 이번 검토에서 애플리케이션/활성 프롬프트/설정은 추가 변경하지 않았고 앞선 이력/SMS 수정·운영 설정·이미지를 보존했다.
- 확인한 P1: 도구 호출 자체가 없으면 의미 해석에 진입하지 않는 감시 표현, `좀` 등 표현에 따라 전체 새분석 보장 여부가 달라지는 정규식과 프롬프트 기본값 충돌, 일반 명사 현장/장치를 미등록 명시대상으로 거절, native 인자 사전검증이 의미복구 밖인 경로. P2: 잘못된 JSON과 실제 정보 부족의 오류 분리/교정 부재, 단일 의미 스키마와 제한된 대화참조, 실제 자연어 일반화 수용 시험 미검증. 14개 도구/시스템14,530B·해석6,218B를 확인했으나 크기만으로 모델 성능을 단정하지 않았다.
- 재현: `/tmp/test_edge_vlm_agent_review.py`에 모델/단말/운영 DB 없는 읽기 전용 검토 probe를 작성해 `.venv/bin/python -m pytest /tmp/test_edge_vlm_agent_review.py -q --tb=short` → **7 passed (0.34s)** (`/tmp/edge-vlm-agent-review.log`). 정상 기대를 만족했다는 의미가 아니라 현재 문제 경로가 재현됐다는 뜻이다. 도구 없는 구어체 감시2건, 올바른 의미 뒤 일반명사 현장 거절, 같은 목표의 현장 설명 경로차, 불량스키마의 MONITOR_CLARIFY 혼합, 의미 스키마 표현력, 인자검증의 의미교정 미진입을 확인했다. 시험은 `/tmp`에만 두었으며 기존 회귀를 변경하지 않았다.
- 검토 프로세스에서 로컬 키는 값 출력 없이 설정 여부만 확인했고 미설정이었다. 실제 Qwen 호출/자연어 성공률/추론 옵션 비교, 운영 등록/SMS·Android/VLM 인수·브라우저: **not run**. 문서만 바꿔 전체 pytest는 반복하지 않았다. `git diff --check` 통과. 직전 구현의 전체1295통과/기존설정6실패 결과는 실모델 품질 증거와 구별한다.
- docs/decisions.md의 E-36에 근거/예시·목표 처리 흐름·프롬프트 원칙·단계별 범위·영향시험/24개 실모델 수용 사례 기준을 정리했다. 서버 기본값·권한/현재번호/발송·삭제동의/실행 결과 검증을 유지하고 언어 해석→공통계획→실제 실행을 통합하는 제안이다. E-27의 오류 뒤 해석 정책·의미 스키마/제한적 문맥 보완은 명세 변경이므로 AGENTS.md의 제안·영향시험 후 사용자 확인 절차에 따라 구현 승인 대기로 표시했다.


## 2026-11-11 — 사람이 감지되면 문자(번호)로도 알려줘 인식 보완 (E-19/26, SRV-004/006)

- 사용자 문장은 조건과 문자 수신자를 명시했지만 직접 등록은 `나타나면`만, 조건부 SMS 판정은 번호 바로 뒤 `으로/로/에 알려줘`만 받아 `감지되면`·괄호 번호·`로도`가 빠졌다. 두 경로에서 공통 NOTIFY_RECIPIENT를 사용하고 감지/발견을 사람 존재 조건으로 직접 등록한다. SMS/SMS 소문자·괄호 공백/번호 공백·국제번호는 기존 번호 정규화와 연계한다.
- 기간 생략 기본24시간·현재 연결 전체, 명시 기간/대상·권한·SMS 확장·접두사·중복 방지 및 실제 알림 발생 시 발송 정책을 유지한다. 기존 Job 수정이나 즉시 SMS 발송으로 처리하지 않는다. 부정/인용/설명/복수번호/혼합행위는 직접 등록하지 않는다. 기존 일반 해석 경로는 유지한다.
- TDD: 신규 최초10건 중 6 failed/4 passed로 사용자 문장 인식 및 실제 등록 실패를 재현(`/tmp/edge-vlm-sms-phrase-before.log`). 최종 신규15건은 표현4종·1/2대24시간 실제 Job 및 SMS 설정 저장·즉시 미발송·부정/예시/인용/연락처·복수번호/혼합/깨진괄호·명시3시간/1번현장·SMS미지원 검증이다.
- 기존 모델 native/JSON 추출 전용 시험은 직접 등록을 피하려고 사용했던 `발견되면`이 지원 범위에 들어와 `보이면`으로 입력만 변경했다(test_agent_monitor/test_monitor_creation_recovery/test_monitor_notify_number). 기존 불량 JSON·잘못된 번호/장치·인증·기한·한도·SMS누락에 대한 검증/기대값은 유지하며 시험을 삭제/skip하지 않았다.
- 집중 `.venv/bin/python -m pytest server/tests/test_monitor_sms_notify_phrase.py server/tests/test_person_monitor_direct.py server/tests/test_person_monitor_targets.py server/tests/test_monitor_notify_number.py server/tests/test_monitor_sms.py server/tests/test_monitor_default_duration.py server/tests/test_monitor_creation_recovery.py -q --tb=short` → **181 passed, 1 warning (2.43s)** (`/tmp/edge-vlm-sms-phrase-focused.log`). 추가 `.venv/bin/python -m pytest server/tests/test_agent_monitor.py -q --tb=short` → **65 passed, 1 warning (0.70s)** (`/tmp/edge-vlm-sms-phrase-native.log`).
- 최종 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **1295 passed, 기존 설정 차이 6 failed, 1 warning (47.55s)** (`/tmp/edge-vlm-sms-phrase-full-final.log`). 실패는 이전과 동일한 LLM 한도2/runtime 기본값2/SMS한도2이며 운영 설정은 보존했다. 첫 전체 실행은 지원 범위에 들어온 native 전용 입력 탓에3건이 추가 실패했고, 입력 보완 후65건 및 최종 전체에서 해결했다. `git diff --check` 통과.
- 실제 모델/운영 Job 등록·SMS 발송/Android·VLM 인수, 브라우저: **not run**. 웹/단말/WS 변경 없음. 기존 이력 조회 수정·운영 설정·미추적 이미지는 보존했다. 적용 시 서버 재시작 필요.


## 2026-11-11 — 과거 조회에서 명시한 현장을 다시 묻는 오류 (E-12/34, SRV-004/006)

- 사용자 재현문: `지난 4시간 동안 1번 현장에서 어떤 변화가 있었어?`. 별칭 자체는 등록 목록의 phone001로 인식했지만 `_history_meaning_scope`가 모델의 device_specified 누락/false 또는 device_id 누락/불일치 때문에 원문의 대상을 버렸다. 원문에서 유일하게 확인한 등록 장치를 우선하도록 수정했다. 장치 표현의 위치와 무관하며 명시한 오프라인 장치도 해당 과거 기록을 조회한다.
- 여러 장치/미등록 대상은 다른 장치로 대체하지 않고 되묻는다. 이 경로의 done에 기존 clarification_required=true를 추가했다. 권한/기간 검증/도구 한도/읽기 전용 정책은 유지한다. 프롬프트·Agent 문서·결정 기록을 보완했다. 웹/Android/WS 변경 없음.
- TDD: 사용자 문장/위치/별칭 × 온라인/오프라인 8건이 수정 전 실패(`/tmp/edge-vlm-history-target-before.log`). 최종 신규 27건은 모델 false/true-null/잘못된 ID와 4시간 경계(시작 포함/종료 미포함), 실제 보고·이벤트 전달, 오프라인 대상, 복수/미등록 대상의 확인 필요, 실시간 질의 미실행을 검증한다. 기존 잘못된 ID 시험도 phone002 대체 금지를 유지하며 올바른 phone001을 읽도록 보완했다.
- 집중: `.venv/bin/python -m pytest server/tests/test_history_explicit_device.py server/tests/test_agent_history_summary.py server/tests/test_device_aliases.py server/tests/test_agent_current_target.py server/tests/test_calendar_event_summary.py server/tests/test_calendar_report_summary.py -q --tb=short` → **200 passed, 1 warning (1.15s)**. 로그 `/tmp/edge-vlm-history-target-focused-final.log`.
- 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **1280 passed, 기존 설정 차이 6 failed, 1 warning (47.30s)**. 로그 `/tmp/edge-vlm-history-target-full.log`. 실패는 기존 runtime-config.json 운영 조정과 기본값 기대의 차이(LLM 도구 한도 2건, 확인 횟수 1건, 배포 설정 기본값 1건, SMS 제한 2건)로 이전 전체 실행과 동일하다. 기존 시험 삭제/skip 및 운영 설정 변경 없음. `git diff --check` 통과.
- 실제 로컬 모델/운영 자료·외부 단말 인수 및 브라우저: **not run**. 기존 운영 runtime-config.json 조정과 미추적 디자인 이미지는 보존했다. 실행 중 서버는 최신 코드/프롬프트 로드를 위한 재시작이 필요하다.

## 2026-11-11 — 확인 여부와 관계없는 최근 감시 알림 내역 전체 삭제

- 사용자는 `최근 감시 알림 내역을 다 삭제헤줘`를 확인/미확인과 무관하게 동작시켜 달라고 요청했다. 기존은 조회/읽음만 있고 감시 Job 삭제와 구분되는 이력삭제가 없었다. E-35 결정/영향 시험을 구현 전에 기록하고 기존 E-24와 같이120초의 같은 세션/대화 스냅샷 확인을 적용했다. 실제 운영 알림을 삭제한 작업이 아니라 기능 구현/임시DB 검증이다.
- MonitorAlerts.prepare_delete/delete_many가 owner의 읽음/미읽음 전체를 최대1000건 스냅샷으로 확인 후 삭제표시한다. UI첫페이지 한정이 아니다. db.MONITOR_EVALUATOR_COLUMNS에 monitor_alerts.deleted_at을 추가했고 목록/미확인수/읽음/SSE 가시성에 반영했다. Alert/run/Job/SMS원장은 유지하여 평가/dedup/기존 발송상태를 바꾸지 않는다. Job은 계속 실행하며 미리보기 이후 새 알림은 남긴다. 소유자 cursor는 기존 정렬위치를 유지해 다른 창도404 없이 갱신한다. 삭제된 항목 읽음은404다.
- Agent는 LLM 없이 명시 요청/취소/확인을 처리한다. 삭제헤줘 오타를 해당 동작에서 지원하며 수치기간/불명확범위는 전체삭제로 확대하지 않는다. Job 삭제 확인을 재사용하지 않고 다른 요청/거절/만료/새대화·세션을 차단한다. 같은 확인turn 재시도는 완료 영수증을 반환하여 새 알림을 다시 지우지 않는다. source delete_monitor_alerts는 server_request 영수증이며 모델용 쓰기도구/새REST/WS는 추가하지 않았다. alert ID 목록은 repr=False 대화 메모리에만 둔다.
- 웹은 알림삭제 전용 preview/deleted 안내와 건수 영수증을 표시하고 실제삭제 뒤 알림 cursor/history를 초기화해 최신 목록을 갱신한다. Job 목록은 유지한다. app.js 캐시20261111-alert-delete1로 갱신했다. docs/monitor-jobs.md·agent.md·agent-tools.md 및 결정/작업상태 갱신.
- TDD 최초 신규2건 **2 failed**로 메서드/자연어 경로 미구현을 재현했다(`/tmp/edge-vlm-alert-delete-before.log`). 최종 신규16건은 읽음혼합/스냅샷새알림/동일turn/확인표현2종·owner/read/cursor·SSErevision/reopen·55건페이지밖/SMSqueued보존·이전DB컬럼추가/롤백·거절/새요청/만료·Job확인교차차단·상한·다른세션/대화·0건/기간명시/부정 요청을 검증한다. 기존시험 삭제/skip 없음.
- 집중 `.venv/bin/python -m pytest server/tests/test_monitor_alert_delete.py server/tests/test_monitor_alerts.py server/tests/test_monitor_delete.py server/tests/test_monitor_sms.py server/tests/test_agent_repeat.py -q --tb=short` → **156 passed, 1 warning (8.63s)**. 로그 `/tmp/edge-vlm-alert-delete-focused-final.log`. 추가 세션/대화 및0건/범위/부정5건까지 최종 전체에서 통과했다.
- Chromium `.venv/bin/python server/tests/agent_ui_browser.py --timezone Asia/Seoul` → **1280/390 각각102 passed, failures=[]**. 삭제 미리보기/실제영수증/알림페이지초기화·감시유지3건 추가. 로그 `/tmp/edge-vlm-alert-delete-ui.log`. node --check web/app.js 및 browser/agent_ui.js, git diff --check 통과.
- 최종 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **1253 passed, 6 failed, 1 warning (45.90s)**. 로그 `/tmp/edge-vlm-alert-delete-final.log`. 기존 LLM설정경계2/runtime기대값2/SMS한도2의 운영설정·시험기대 불일치로 이전과 같으며 변경/skip하지 않았다. 기존 Starlette/httpx 경고1건. 앞선 확인표현 보완 전 전체도1247통과/같은6실패였다(`/tmp/edge-vlm-alert-delete-full.log`).
- 적용: 서버 재시작·웹 새로고침(기존 DB는 additive column 반영). 운영 알림 삭제/실모델/실제SMS·Android·VLM/M5 인수 NOT RUN. 기존 이력조회 수정·운영설정/이미지 보존, 커밋/푸시 미실행.

## 2026-11-11 — 어제 중요 관찰기록 요약의 KeyError 운영 원인 확정·수정

- 사용자 원문 `어제 발생한 중요 관찰기록을 요약해줘`는 보고 원문 일부를 읽은 뒤 일반 오류로 종료됐다. 안전한 진단로그를 요청해 사용자로부터 KeyError/location=agent.py:1144를 받았고, 수정 전 해당 줄이 messages[-1]['tool_calls']임을 확인했다. 한 assistant 응답이 여러 도구를 호출하면 첫 tool 결과가 메시지 끝에 붙어 두 번째 이력의 날짜보정에서 tool_calls가 없는 tool 결과를 읽는 것이 원인이다. 질문별 표현 누락으로만 처리하지 않고 공통 native 경로를 수정했다.
- 구현 전에 E-29/34 결정/영향 시험을 기록했다. assistant_message에 현재 도구 요청 메시지 참조를 보존해 messages에 추가하고, 각 이력의 실제 실행 날짜를 같은 참조의 tool_calls에 반영한다. 날짜보정/부족한자료·오류를 숨기는 처리가 아니며 기존 호출ID/인가/한도·tool 결과·최종모델 요약은 유지한다. 중요라는 단어를 개별매처에 추가하지 않았으며 사용자 원문을 일반 native 배치에서 그대로 검증한다.
- 운영진단을 위해 journal에서 agent_failed 메타데이터만 찾았으나 보관된 로그가 없었다. 프로세스 이름·cwd·stdout경로 및 reload플래그/소스수정후시작 여부만 확인했고 출력은 터미널PTY였다. PTY를 읽거나 환경변수/키/원문을 수집하지 않았다. 원인 확정은 사용자가 준 안전한 로그와 같은 코드위치 재현에 근거한다. 운영서버/DB 변경·실모델 호출 없음.
- TDD 신규 test_agent_history_batch4건 수정 전 **4 failed (0.27s)**, 로그 `/tmp/edge-vlm-history-batch-before.log`에 **같은 KeyError/location=agent.py:1144**가4회 재현됐다. 장치목록→보고, 보고→이벤트, 목록→보고→이벤트, 금지도구거부→보고의 한배치이며 날짜 인자를 일부러 전전날로 줘 서버수신기준 전날로 보정되는지 함께 검증한다. 수정 후 실제자료1건씩·assistant 인자와 tool ID/결과 일치·종합요약/정상done·다음 LLM4단계 도달·실시간질의없음을 확인했다.
- 집중 `.venv/bin/python -m pytest server/tests/test_agent_history_batch.py server/tests/test_calendar_report_summary.py server/tests/test_calendar_event_summary.py server/tests/test_agent_history_summary.py server/tests/test_agent.py server/tests/test_agent_multistep.py server/tests/test_agent_repeat.py -q --tb=short` → **183 passed, 1 warning (2.31s)**. 로그 `/tmp/edge-vlm-history-batch-focused.log`.
- 최종 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **1237 passed, 6 failed, 1 warning (46.55s)**. 기존 LLM설정경계2/runtime기대값2/SMS한도2의 운영설정·시험기대 불일치로 이전과 같으며 변경/skip하지 않았다. 기존 Starlette/httpx 경고1건. 로그 `/tmp/edge-vlm-history-batch-full.log`. git diff --check 통과.
- product UI/API/DB/Android/서버지연 변경 없음. 브라우저 재실행 NOT RUN(서버 내부 참조만 변경), 실제 운영 원문 재질의/로컬모델·단말 인수 NOT RUN. 최신 서버코드 적용 후 원문 재질의 필요. 앞선 작업/운영설정·이미지 보존, 커밋/푸시 미실행.

## 2026-11-11 — 관찰보고 특이사항 요청의 공통 하루 조회와 도구 응답 방어

- 사용자 원문 `어제 발생한 관찰보고 중에 특이사항 있어?`는 앞선 이벤트 요청의 직접조회에 포함되지 않아 일반 모델 도구 선택 경로였다. 작업환경 설정 DB를 mode=ro로 열어 실제 AgentTools.get_observation_history로2026-11-10 자료를 확인했고 phone001 43건·phone002 1건이 정상 스키마/조회 검증을 통과했다. 원문/토큰/모델 입력은 출력하지 않았으며 DB변경 없음. 실제 운영 서버와 동일 DB/원래 예외 유형인지는 확인하지 않았다.
- E-29/34 결정/영향 시험을 먼저 기록했다. calendar_history_scope와 _calendar_history로 이벤트/보고의 달력·등록전체/오프라인/명시별칭·모호성/한도·인가 처리를 공유한다. 보고 요청은 report만 선조회하고 report가 있을 때만 특이사항/변화를 모델로 요약한다. 이벤트0건과 독립이며 보고를 이벤트나 안전판정으로 격상하지 않는다.0건 정상done, 요약실패는 확보자료 부분답변이다. 빈 자료 안내도 실제 조회한 종류만 말하도록 보완했다.
- 별도로 불량 native arguments(None/dict/list)의 .encode 호출에서 일반 예외가 되는 결함을 재현하고 유형 검증을 앞당겼다. function/문자열ID/도구목록/이름·빈choices·null message/불량content를 검증하며 INVALID_ARGUMENT/LLM_BAD_RESPONSE로 명시한다. 불량도구는 실행하지 않는다. 모델 이력은 SDK model_dump 대신 검증된 문자열 필드로 구성하고 비문자열 인자는 null 표시로 전달해 직렬화경고가 원문을 출력하지 않게 했다. 요약과 native 루프는 validated_completion 경계검증을 공유한다. 원래 운영 예외가 이 재현과 같다고 단정하지 않는다.
- TDD 신규 test_calendar_report_summary 최초8건 **8 failed, 3 warnings (0.31s)**로 보고선조회 누락/빈자료 모델의존·불량args 일반오류를 재현했다(`/tmp/edge-vlm-day-reports-before.log`). 최종 신규19건: 원문4표현·offline/범위·빈보고, 불량args3/호출구조3·빈choices, 부정/인용/시간한정/복합4, 명시offline별칭, 불량요약2의 자료보존. 수정 후 불량args SDK serializer 경고는 없어졌다. 기존 시험 삭제/skip 없음.
- 집중 `.venv/bin/python -m pytest server/tests/test_calendar_report_summary.py server/tests/test_calendar_event_summary.py server/tests/test_agent.py server/tests/test_agent_history_summary.py server/tests/test_agent_progress.py server/tests/test_agent_all_current.py -q --tb=short` → **155 passed, 1 warning (1.63s)**. 로그 `/tmp/edge-vlm-day-reports-focused.log`.
- Chromium `.venv/bin/python server/tests/agent_ui_browser.py --timezone Asia/Seoul` → **1280/390 각각99 passed, failures=[]**. 원문의 보고특이사항 정상완료·offline phone002 이력출처 표시2건 추가. 로그 `/tmp/edge-vlm-day-reports-ui.log`. product web 변경 없음. node --check server/tests/browser/agent_ui.js 및 git diff --check 통과.
- 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **1233 passed, 6 failed, 1 warning (44.86s)**. 기존 LLM설정경계2/runtime기대값2/SMS한도2의 운영설정·시험기대 불일치로 이전과 같으며 설정변경/skip하지 않았다. 기존 Starlette/httpx 경고1건. 로그 `/tmp/edge-vlm-day-reports-full.log`.
- 적용은 서버 재시작 후 원문 재질의. 실제 로컬모델/운영서버 재시작·원래 예외/실기기·Android/VLM/SMS/M5 인수 NOT RUN. 앞선 이벤트 수정·운영설정/별도이미지 보존, 커밋/푸시 미실행.

## 2026-11-11 — 어제 중요 이벤트 조회0건 이후 일반 오류 보완

- 사용자 화면은 phone001의 전날 이벤트0건 조회 뒤 LLM_BAD_RESPONSE 일반 처리 예외로 끝났다.0건과 예외는 별개이며 화면만으로 원본 예외유형을 확정하지 않았다. TASKS/PROGRESS를 먼저 읽고 E-29/34 결정/영향 시험을 구현 전에 기록했다.
- 작업환경 설정 DB를 SQLite mode=ro로 읽어2026-11-10 로컬 자정~다음자정의 집계만 확인했다: phone001 보고43·phone002 보고1, 이벤트0; 실시간질의 completed phone001 15·phone002 7, failed phone001 1. 원문/번호/토큰은 출력하지 않았고 DB 변경 없음. 운영 서버와 같은 DB인지는 확인하지 않았다. 보고/질의가 자동 이벤트가 된다고 해석하지 않는다.
- 명확한 오늘/어제 이벤트 요청을 서버가 local calendar 범위로 고정해 저장 이벤트/참고보고를 직접 조회한다. 대상을 생략하면 등록전체이며 offline 장치의 과거자료도 포함한다. 명시 ID/이름/번호별칭을 유일하게 확인하며 모호/미등록은 묻는다.0건 이벤트는 모델 서버 추가호출 없이 정상done으로 끝내고 보고건수를 별도안내한다. 이벤트가 있는 경우만 실제 severity·원문으로 요약(tool_choice=none), 보고를 등록이벤트로 꾸미거나 질의원장을 합치지 않는다.
- 기존 도구/입력/시간한도·truncated/부분답변/인가취소·로컬표시/원본불변을 유지했다. 일반 예외 로그에는 유형·파일명/행번호만 추가하고 원문/예외메시지/지역변수는 기록하지 않는다. 이는 실제 운영 예외의 다음 재현을 진단하기 위한 보완이며 원래 예외를 확인했다고 주장하지 않는다.
- TDD 신규 test_calendar_event_summary 최초3건 **3 failed (0.25s)**: 빈이벤트/보고존재에도 모델실패 영향을 받는 경로 및 offline이벤트 누락을 재현했다. 로그 `/tmp/edge-vlm-day-events-before.log`. 최종15건은 해당원문·0건/보고존재·모델503에서도 정상완료,offline이벤트/반열린범위·별칭·중복이름/모호성·부정/인용/복합/시간한정 제외·뉴욕DST25시간·도구한도·권한취소비노출·요약의추가도구거부/자료보존을 검증한다. 권한취소 합성fixture는 실제 auth detail 구조에 맞게 보완했다. 기존 시험 삭제/skip 없음.
- 집중 `.venv/bin/python -m pytest server/tests/test_calendar_event_summary.py server/tests/test_agent_history_summary.py server/tests/test_agent.py server/tests/test_agent_multistep.py -q --tb=short` → **132 passed, 1 warning (1.67s)**. 로그 `/tmp/edge-vlm-day-events-focused.log`.
- Chromium `.venv/bin/python server/tests/agent_ui_browser.py --timezone Asia/Seoul` → **1280/390 각각97 passed, failures=[]**. 사용자원문의 이벤트0/보고44 결과가 정상완료·비오류이고 두 기록종류를 구분하는2개 검사를 추가했다. product web 변경 없음. node --check server/tests/browser/agent_ui.js 및 git diff --check 통과. 로그 `/tmp/edge-vlm-day-events-ui.log`.
- 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **1214 passed, 6 failed, 1 warning (45.69s)**. 기존 LLM설정경계2/runtime기대값2/SMS한도2의 운영설정·시험기대 불일치로 이전과 같으며 변경/skip하지 않았다. 기존 Starlette/httpx 경고1건. 로그 `/tmp/edge-vlm-day-events-full.log`.
- 적용은 서버 재시작 후 같은 질의 재실행. 실제 로컬모델/운영서버재시작/원본예외·운영등록/단말·Android/VLM/SMS/M5 인수 NOT RUN. 기존 운영설정 조정/별도이미지 보존, 커밋/푸시 미실행.

## 2026-11-10 — 로컬 시각 표시에서 +0900/IANA 접미사 제거

- 사용자 요청에 따라 `2026-11-10 16:29:24 +0900 (Asia/Seoul)`을 `2026-11-10 16:29:24`로 표시한다(E-13/34, WEB-001/002/003). 결정/영향 시험을 먼저 기록했다. 로컬 변환과 API/DB/WS 원본 ISO, timezone 요청, 조회/삭제경계·동일촬영 비교는 그대로다. DST의 표시 오프셋 구별 정책은 이 사용자 지시로 대체한다.
- server/app/display_time.py 공통 formatter가 현지 날짜·초만 출력한다. 본문 ISO 및 기존 공백offset+IANA 형식은 숫자offset을 보존해 요청 로컬로 먼저 변환한 뒤 접미사를 생략한다. naive/invalid를 추측 변환하지 않는다. 웹 agentTime은 browser IANA의 formatToParts로 같은 표시 형식을 만들고 localTimeText/JSON 표시복사본·조회근거/감시/상세·본문·정리미리보기/보조분석기간도 접미사를 생략한다. 원본 구조는 수정하지 않는다. 모델 프롬프트/Agent 문서 갱신, JS캐시20261110-local-clock1 적용.
- TDD: 신규 서울/뉴욕2건은 수정 전 **2 failed**로 형식/기존접미사본문을 재현했다(`/tmp/edge-vlm-clock-label-before.log`). 기존 DST/로컬답변/등록만료·API원본/부분답변 검증은 접미사 비표시의 사용자 정책에 맞춰 기대값을 바꾸되 변환/원본불변 검증을 보존했다. `.venv/bin/python -m pytest server/tests/test_agent_display_time.py server/tests/test_agent.py server/tests/test_agent_multistep.py server/tests/test_agent_monitor.py -q --tb=short` → **143 passed, 1 warning (1.72s)**. 로그 `/tmp/edge-vlm-clock-label-focused.log`.
- Chromium Agent `--timezone Asia/Seoul` →1280/390 각각95 passed, `--timezone America/New_York` →각각96 passed(DST 포함), failures=[]. 대시보드 `--dashboard --timezone Asia/Seoul` →1366/1920 각80·1024 76·768/390 각77 passed, failures=[]. 출처/본문/상세/JSON복사본·원본비변경/정리시각·기존접미사본문·naive/invalid를 검증했다. 로그 `/tmp/edge-vlm-clock-label-ui-seoul.log`, `/tmp/edge-vlm-clock-label-ui-new-york.log`, `/tmp/edge-vlm-clock-label-dashboard.log`. node --check web/app.js 및 browser agent_ui.js/dashboard_ui.js, git diff --check 통과.
- 최종 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **1199 passed, 6 failed, 1 warning (44.62s)**. 로그 `/tmp/edge-vlm-clock-label-full.log`. 남은6건은 기존 LLM설정경계2/runtime기대값2/SMS한도2의 운영설정/시험기대 불일치로 앞선 회귀와 같으며 변경/skip하지 않았다. 기존 Starlette/httpx 경고1건. 적용은 서버 재시작·웹 새로고침. 실제 로컬 모델/운영/단말/Android/카메라/M5 인수는 NOT RUN. 기존 작업/운영설정/이미지 보존, 커밋/푸시 미실행.

## 2026-11-10 — 3시간/5분 주기 조건 알림 등록 실패 보완

- 사용자가 `3시간 동안 5분 주기로 복도에 물체가 보이면 알려줘`의 로컬모델 인자형식 실패를 신고했다. 이는 JSON 복구값이 CreateJobArgs 검증을 통과하지 못한 경로다. 실제 모델의 누락/형식 필드는 확보하지 않아 단정하지 않았다. 별도로 숫자주기 원문 검증이 마다/간격만 허용하고 주기를 누락한 결함을 확인했고, 앞으로5분주기가 감시기간으로 잡히지 않도록 explicit_period 제외조건에도 주기를 포함했다. E-19/26/27 결정/영향 시험을 코드 수정 전에 기록했다.
- explicit_periodic_alert는 전체 문장이 명시 숫자기간+숫자주기+단일조건면+알려줘일 때 원문조건을 보존하고 periodic_query/기간/간격/query_prompt를 서버에서 구성한다. 기간·주기 앞뒤와 마다/간격/주기 표기를 지원하며 선택적 기간앞 명시대상은 기존 등록 ID/별칭 유일성을 검증한다. 장치 생략은 연결전체다. 기존 MonitorService/인가/기간·간격정책/장치별키·부분성공을 재사용하며 native/일반복구 경로를 삭제하지 않았다. 등록즉시촬영/문자 없음.
- 원문 조건은 면까지 그대로 저장하고 현재 화면과 해당 조건을 관찰한 사실로 설명하도록 query_prompt를 구성한다. 부정명령/인용/설명/추가행위·복합조건/여러기간·주기·SMS번호는 한정직접형식에서 제외한다. 조건내 부정 의미는 보존한다. 복잡한 임의 자연어 전체가 모델없이 처리된다고 주장하지 않는다.
- TDD `.venv/bin/python -m pytest server/tests/test_periodic_monitor_direct.py -q --tb=short` → 수정 전 **10 failed (0.30s)**. 초기 신규10건은 사용자원문/순서·단위표현×1/2대/모델503·실제기간10800/간격300/질문보존·주기raw검증/명시대상·반복/동일turn 키를 검증했다. 로그 `/tmp/edge-vlm-periodic-direct-before.log`.
- 집중 `.venv/bin/python -m pytest server/tests/test_periodic_monitor_direct.py server/tests/test_agent_monitor.py server/tests/test_agent_language.py server/tests/test_person_monitor_direct.py server/tests/test_person_monitor_targets.py server/tests/test_monitor_creation_recovery.py server/tests/test_monitor_jobs.py -q --tb=short` → **247 passed, 1 warning (5.08s)**. 로그 `/tmp/edge-vlm-periodic-direct-focused.log`. 이후 부정/인용/추가행위 등9건·정책한도3건·앞으로주기우선2건을 추가하여 최종 신규24건이다.
- 중간 전체 `/tmp/edge-vlm-periodic-direct-full.log`는 앞으로주기 오인 보완 후 중단했고 완주결과로 간주하지 않는다. 최종 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **1197 passed, 6 failed, 1 warning (46.08s)**. 로그 `/tmp/edge-vlm-periodic-direct-final.log`. 신규24건 모두 통과했으며 남은6건은 기존 LLM설정경계2/runtime기대값2/SMS한도2의 운영설정/시험기대 불일치다. 기존 Starlette/httpx 경고1건. 기존 시험 삭제/skip 없음. git diff --check 검토, docs/agent.md·TASKS 갱신. UI변경 없어 브라우저 NOT RUN. 실제 모델/운영DB 등록/스케줄·Android/VLM/SMS/M5 인수는 NOT RUN이다. 서버 재시작 후 원문을 다시 요청해야 실제 운영등록된다. 기존 작업/운영설정/이미지 보존, 커밋/푸시 미실행.

## 2026-11-10 — 검토 회차를 LLM 검토로 표시

- 사용자의 명확화 요청으로 web/app.js의 회차 라벨을 LLM 검토 n/N회로 변경했다(WEB-003). 처리단계와 호출회차의 동작/한도는 동일하며 서버 변경 없음. docs/agent.md와 기존 브라우저 기대값, app.js 캐시20261110-agent-progress3 갱신.
- node --check web/app.js 및 server/tests/browser/agent_ui.js, git diff --check 통과. Chromium `.venv/bin/python server/tests/agent_ui_browser.py --timezone Asia/Seoul` →1280/390 각94 passed, failures=[]; 로그 `/tmp/edge-vlm-llm-review-label-ui.log`. pytest 재실행/운영 검증 NOT RUN(표시문구만 변경). 웹 새로고침 필요. 기존 미커밋 작업 보존.

## 2026-11-10 — 처음부터4/6으로 보이는 진행 단계 오분류 수정

- 사용자가 첫 상태가4/6 LLM해석으로 오래 표시된다고 신고했다. native 모델의 최초 계획 호출까지4단계로 고정했던 분류가 원인이며,1/2단계가 빠르게 지나가 최신상태만 남는 UI도 함께 보완했다. 수정 전에 E-09/11/27 결정/영향 시험을 기록했다.
- 조회 전의 질의 해석/조회 계획 및 장치 목록만 조회한 뒤 모델 호출은2단계다. 관찰·이벤트·실시간 결과를 얻은 뒤의 해석만4단계로 구분한다. 실제 검토회차는 유지했다. 웹은 전송 즉시1단계부터 실제 진입한 단계명을 별도 진행 기록으로 남겨 완료 후에도 확인할 수 있다. 기록은 방문사실이며 완료율/남은시간/누락단계의 완료를 꾸미지 않는다. 인위지연/추가LLM호출/서버·단말촬영 동작변경 없음. JS캐시20261110-agent-progress2 갱신.
- TDD: `test_agent_progress` 수정 전 **2 failed, 1 passed (0.26s)**로 첫모델4단계·목록만조회후4단계를 재현했다. 로그 `/tmp/edge-vlm-agent-phase-before.log`. 기존 native 진행시험에 첫2/둘째4를 추가하고 새 목록→실시간 경로에2/2/4 및 실제1/2/3회차를 검사한다. 새 합성시험의 두 tool_call ID 중복을 고친 뒤 최종 집중 `.venv/bin/python -m pytest server/tests/test_agent_progress.py server/tests/test_agent_all_current.py server/tests/test_agent.py server/tests/test_agent_multistep.py server/tests/test_agent_repeat.py -q --tb=short` → **107 passed, 1 warning (1.96s)**. 로그 `/tmp/edge-vlm-agent-phase-focused.log`. 중간 전체 `/tmp/edge-vlm-agent-phase-full.log`는 합성fixture ID 수정 후 중단했으며 완주 결과로 간주하지 않는다. 기존 시험 삭제/skip 없음.
- Chromium `.venv/bin/python server/tests/agent_ui_browser.py --timezone Asia/Seoul` → **1280/390 각각94 passed, failures=[]**. 전송즉시1/6, 빠른단계 기록·실제들어가지않은단계 비생성, 종료뒤기록유지와 기존 상세상태/실측시간·중지/늦은상태/XSS를 검증했다. 로그 `/tmp/edge-vlm-agent-phase-ui.log`. node --check web/app.js 및 server/tests/browser/agent_ui.js, git diff --check 통과.
- 최종 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **1173 passed, 6 failed, 1 warning (44.61s)**. 로그 `/tmp/edge-vlm-agent-phase-final.log`. 남은6건은 이전과 같은 LLM설정경계2/runtime기대값2/SMS한도2의 운영설정/시험기대 불일치이며 설정을 변경하거나 시험을 skip하지 않았다. 기존 Starlette/httpx 경고1건. 실제 로컬모델/운영/실기기 인수는 NOT RUN. 적용은 서버 재시작·웹 새로고침 필요. 이전 작업/운영설정/이미지 보존, 커밋/푸시 미실행.

## 2026-11-10 — 사용자에게 질의 처리 단계·응답수·실측 경과시간 표시

- 사용자가 `(4/6) LLM 해석중`처럼 구체적인 진행을 요청했다(E-09/11/27, WEB-003). 기존 agentProgress는 서버 상태를 스마트폰에질의중/결과정리중 같은 단문으로 덮어썼다. 결정/영향 시험을 먼저 기록하고 status의 선택 step/total, iteration/max_iterations·장치응답수/상태를 추가했다. device wire/API 최종결과는 바꾸지 않았다.
- 단계는 준비1→대상확인2→자료조회3→LLM해석4→답변정리5→표시6이다. 요청별 생략/반복되며 완료율·남은시간 추정이 아니다. native 검토회차/실제 조회건수/장치ID·분석완료/실패를 전달한다. 전체장치 경로는 gather 대기만 하던 부분을 as_completed 수신으로 바꿔 첫 장치 결과부터 status/meta를 즉시 전달한다. 기존 취소/기한/인가·자식task정리/장치별실제결과는 유지했다. 추가 LLM호출/가짜진행·인위지연은 없다.
- 웹은 상세 원문과 단계·회차를 textContent로 보존하고 performance.now 기준 전체/현재단계 경과초를 갱신한다. phase가 바뀔 때만 단계시계를 재설정한다. 초단위 안내는 aria-hidden으로 반복음성알림을 막는다. 완료/오류/중지/초기화/로그아웃·이전run의 timer를 정리하며 terminal 뒤 늦은status를 무시한다. 구버전 text-only status도 그대로 표시한다. app.js 캐시20261110-agent-progress1로 갱신했다. CSS/레이아웃/Android는 변경하지 않았다.
- TDD 신규 test_agent_progress: 수정 전 **2 failed (1.27s)**, 로그 `/tmp/edge-vlm-agent-progress-before.log`. 실제 소켓 한 대를 보류해 첫대응답status가 최종LLM/둘째완료 전에 도착하는지, 모든step범위/4→5→6·실제device완료·native모델회차를 검증한다. 집중 `.venv/bin/python -m pytest server/tests/test_agent_progress.py server/tests/test_agent_all_current.py server/tests/test_agent.py server/tests/test_agent_multistep.py server/tests/test_agent_repeat.py -q --tb=short` → **106 passed, 1 warning (1.91s)**. 로그 `/tmp/edge-vlm-agent-progress-focused.log`.
- Chromium `.venv/bin/python server/tests/agent_ui_browser.py --timezone Asia/Seoul` → **1280/390 각각91 passed, failures=[]**. 기존84검사에 단계/세부상태·실측시간·음성반복제외·검토회차/XSS·완료timer정리·구버전status·장치응답수·중지timer정리를 검증했다. 로그 `/tmp/edge-vlm-agent-progress-ui.log`. node --check web/app.js 및 server/tests/browser/agent_ui.js 통과.
- 최종 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **1172 passed, 6 failed, 1 warning (44.91s)**. 기존 LLM설정경계2/runtime기대값2/SMS한도2의 운영설정·시험 기대 불일치로 동일하며 변경/skip하지 않았다. 기존 Starlette/httpx 경고1건. 로그 `/tmp/edge-vlm-agent-progress-full.log`. git diff --check 통과.
- 적용: 서버 재시작·웹 새로고침. 실제 로컬 모델/운영/단말/Android/카메라/M5 인수는 NOT RUN. 기존 반복명령/별칭/전체장치 작업·운영설정/이미지 보존, 커밋/푸시 미실행.

## 2026-11-10 — 장치 생략 현장 설명을 연결 전체 실시간 분석으로 보장

- 사용자 요청으로 `현장 상황을 설명해줘` 등 장치 미지정의 명확한 현장 설명은 연결 전체에 새 분석을 요청한다(E-11/12/27, WEB-003, SRV-004/006). 구현 전에 결정/영향 시험을 기록했다. generic 문장 전체가 일치할 때만 새 경로를 사용하며 명시대상/과거/부정/인용/추가행위/임의 고유이름은 기존 처리로 보존한다.
- 요청 시점 온라인 장치 스냅샷을 고정해 기존 VisualAnalysisTool/QueryService의 fresh_frame 질의를 asyncio.gather로 동시에 시작한다. 한 장치의 대기가 다른 장치의 시작을 막지 않는다. 요청 종료/기한/오류 시 남은 task를 취소하고 기존 query terminal 정리·pending 제거를 따른다. 실행 전 도구/실시간 한도를 검증해 일부 장치를 조용히 누락하지 않는다. 연결0대 안내,1대 단독 처리, 오프라인 제외·다시해봐에서 새 연결 스냅샷 적용이다. 서버/Android 지연 추가 없음.
- 모든 결과 종료 뒤 모델에는 요약만 요청(tool_choice=none)하며 추가 도구/재촬영을 허용하지 않는다. 장치별 실제 분석 원문/실패 사유도 함께 표시해 모델이 일부만 언급해도 확인범위를 숨기지 않는다. 일부 실패는 done.partial=true, 전체기한/모델 오류 시 기존 부분답변으로 확보한 관찰을 보존한다. 실제 촬영시각·수신시각은 기존 로컬 표시를 사용한다. 동시 촬영/프레임 독립성은 보장하지 않는다.
- TDD: 신규 test_agent_all_current 최초7건 **7 failed (0.31s)**로 미실행 재현(`/tmp/edge-vlm-all-current-before.log`). 최종 신규16건은2대 모두 실제질의·두 요청 시작 전 첫 결과 금지 게이트·요약입력/출력에 두 원문 보존,0대/1대·연결변경반복·상한·제외문장7·카메라 부분실패·전체기한시 성공결과보존/자식취소를 검증한다. native3회 한도 시험은 명시phone001 질의로 유지하고 이전 반복 시험은 변경된 서버 직접 수집 후 요약 경로에 맞췄다. 삭제/skip 없음.
- 집중 `.venv/bin/python -m pytest server/tests/test_agent_all_current.py server/tests/test_agent_current_target.py server/tests/test_agent_multistep.py server/tests/test_agent_repeat.py server/tests/test_device_aliases.py -q --tb=short` → **141 passed, 1 warning (1.44s)**. 로그 `/tmp/edge-vlm-all-current-focused.log`.
- 첫 전체 회귀는 **1164 passed, 12 failed (45.23s)**였다. 기존 설정6건 외에 일반 요청의 불필요한 선행 get_devices가 거부도구 시험6건에 영향을 주어, generic 현장 설명 전체문장 일치 시에만 inventory를 조회하도록 수정했다. 해당 거부 시험은 그대로 유지했다. 중간 로그 `/tmp/edge-vlm-all-current-full.log`, 최종 로그 `/tmp/edge-vlm-all-current-final.log`. prompt/Agent 문서와 TASKS 갱신, git diff --check 검토. UI변경 없어 브라우저 NOT RUN. 실제 로컬 모델/운영·단말/Android·카메라/M5 인수 NOT RUN. 적용은 서버 재시작 필요. 이전 작업/운영설정/이미지 보존, 커밋/푸시 미실행.
- 최종 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **1170 passed, 6 failed, 1 warning (45.23s)**. 신규16건 모두 통과. 남은6건은 기존 LLM설정경계2·runtime기대값2·SMS한도2의 운영설정/시험 기대 불일치로 앞선 회귀와 같으며 설정 변경/시험 skip은 하지 않았다. 기존 Starlette/httpx 경고1건. git diff --check 통과.

## 2026-11-10 — 번호 앞뒤·폰 축약 장치 별칭 지원

- 사용자 지정에 따라 phone001에 1번 현장/현장 1번/폰1/폰 1 등 번호별칭을 공통 적용했다(E-12/19/27, WEB-003, SRV-004/006). 결정/영향 시험을 먼저 기록하고 신규 test_device_aliases에서 수정 전 **33 failed, 4 passed (0.34s)**로 누락을 재현했다. 로그 `/tmp/edge-vlm-device-alias-before.log`.
- server/app/device_aliases.py에 실제 phoneNNN 등록 목록에 대조하는 번호 추출·전체별칭·참조유무·이력prefix 라벨을 추가했다. 현장/장치/기기/스마트폰/폰의 번호 앞뒤·공백을 지원한다. 실시간 required_visual_target, 감시 devices_in_prompt/명시대상, 이력 요약·의미회복의 대상, SMS 발송장치 참조 검증에 재사용한다. 기존 실시간 등록이름 우선·중복모호성/인가·부정/복합 정책을 유지하며 미등록 번호를 자동 생성하지 않는다. 인용 SMS 본문의 폰번호별칭은 발송장치 지시로 보지 않는다.
- 신규53건은 별칭12형식·오프라인/다자리·실제fresh_frame 요청·모델503에서도 명시감시대상 보존·중복번호/미등록·이력prefix·SMS 이름순 첫장치와 명시대상 구분·인용본문을 검증한다. 첫 집중 `.venv/bin/python -m pytest server/tests/test_device_aliases.py server/tests/test_agent_current_target.py server/tests/test_person_monitor_targets.py server/tests/test_agent_history_summary.py server/tests/test_agent_sms.py server/tests/test_monitor_sms.py server/tests/test_agent_repeat.py -q --tb=short` → **251 passed, 1 warning (3.12s)**. 로그 `/tmp/edge-vlm-device-alias-focused.log`.
- 이력/SMS 신규16건 추가 후 전체 검사에서 **1153 passed, 7 failed (46.31s)**: 새 이력prefix의 `1 번 현장` 공백1건과 기존 설정6건. 숫자·번 사이 공백을 라벨정규식에 반영하고 최종 전체 검사를 다시 수행했다. 중간 로그 `/tmp/edge-vlm-device-alias-full.log`, 최종 로그 `/tmp/edge-vlm-device-alias-final.log`.
- 최종 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **1154 passed, 6 failed, 1 warning (44.93s)**. 신규53건 모두 통과. 남은6건은 기존 LLM설정경계2·runtime기대값2·SMS한도2의 운영설정/시험 기대 불일치이며 변경/skip하지 않았다. 기존 Starlette/httpx 경고1건.
- 소스/문서 차이 및 git diff --check 검토. UI/Android/장치ID/WS 계약 변경 없음. 서버 재시작 필요. 실제 모델/운영 서버/단말·SMS 인수/브라우저는 NOT RUN. 기존 반복명령 수정·운영설정·이미지 보존, 커밋/푸시 미실행.

## 2026-11-10 — Android 대기 변경 제외

- 사용자가 Android 앱에서 별도 처리했다고 알려, 이 작업에서 추가한 Android 준비 대기 수정과 관련 결정/안내를 제거했다. Android 파일은 이번 작업 전 상태와 동일하다. 서버의 다시 해봐 반복 수정과 관련 회귀 결과, 기존 운영 설정/이미지는 보존했다. 서버 딜레이는 추가하지 않았다.
- 검증: Android 변경 없음 및 git diff --check 확인. 테스트 재실행 NOT RUN(Android 변경 철회·문서 정리만 수행, 서버 코드 변경 없음).

## 2026-11-10 — 다시 해봐 반복 명령 및 화면 꺼짐 카메라 오류 점검

- 사용자 사례의 `다시 해봐`는 기존 단독 반복 정규식에 포함되지 않아 이전 원문 대신 일반 질문으로 처리됐다. E-27 보완 결정을 먼저 기록하고 해봐/해 봐/해봐줘/해보세요를 기존 반복 경로에 포함했다. 실패한 원문도 유지하며 새로운 turn/request_id로 실행한다. 세션·대화·만료/상한·인가·SMS/감시/삭제확인 정책은 그대로다. 부정/인용/추가조건은 반복으로 확장하지 않는다.
- TDD: `.venv/bin/python -m pytest server/tests/test_agent_repeat.py -q --tb=short` → 수정 전 **7 failed, 21 passed (0.78s)**. 새 표현5건/API1건·실시간 오류 후 반복1건의 실패를 재현했다. 로그 `/tmp/edge-vlm-repeat-haebwa-before.log`.
- 최종 `.venv/bin/python -m pytest server/tests/test_agent_repeat.py server/tests/test_agent_multistep.py server/tests/test_visual_queries.py server/tests/test_agent_display_time.py server/tests/test_agent.py server/tests/test_monitor_default_duration.py server/tests/test_person_monitor_direct.py -q --tb=short` → **178 passed, 1 warning (3.18s)**. 합성 소켓 첫 CAMERA_UNAVAILABLE→명시 반복→별도fresh_frame 질의 성공, 실패 원장 불변·실제 새 요청출처를 검증한다. 기존 Starlette/httpx 경고1건. 로그 `/tmp/edge-vlm-repeat-haebwa-focused.log`. git diff --check 통과.
- 화면 꺼짐 문제는 단말이 보내는 CAMERA_UNAVAILABLE 경로임을 정적 확인했다. MainViewModel.handleServerQuery의 촬영/권한 실패, selectedImageBitmap 대체 사용·촬영 콜백 전 timestamp, VlmForegroundService의 camera 실패 시 dataSync 대체가 확인된다. 이후 성공만으로 새 촬영을 입증할 수 없다. 실제 원인은 단말 예외/권한/서비스 상태 로그 없이 확정하지 않는다. E-04에 따라 Android/카메라 코드는 수정하지 않았으며 docs/monitor-acceptance.md에 외부 재현/수정 확인 항목을 기록했다. 서버가 실패를 자동 재시도하거나 화면을 켜는 동작은 추가하지 않았다.
- **NOT RUN:** 전체pytest(국소 반복명령 변경으로 관련 회귀 수행), 브라우저(UI변경 없음), 실제 로컬 모델/운영 서버 재시작/화면꺼짐·잠금·카메라/Android빌드·APK/M5 인수. 서버 변경 적용은 재시작 필요. 기존 runtime-config.json 운영 조정·별도이미지 보존, 이번 커밋/푸시는 미실행.

## 2026-11-09 — GitHub 원격 변경 병합

- 커밋/푸시 요청 중 원격 선행 커밋으로 최초 push가 거절되어 origin/main을 fetch 후 병합했다. 원격 Android/APK 변경은 그대로 보존했으며 로컬에서 수정/검증하지 않았다. 공개 README 분리 구조를 유지하고 로컬 서버 개발 안내는 docs/development.md에 통합했다. AGENTS/TASKS/PROGRESS의 양쪽 기록을 보존했다.
- 병합 충돌은 문서에만 발생했다. 내용/링크/충돌표식 및 git diff --check 검사를 수행했다. pytest·브라우저 재실행 NOT RUN(서버/web 코드는 직전 검증 결과와 동일). 운영 설정 조정과 별도 이미지 원본은 커밋에서 제외했다.

## 2026-11-09 — 감시 기간 기본24시간 및 통로 장애물 JSON 실패 보완

- 사용자 지정에 따라 기간 생략은 기본86400초로 변경했다(E-19/21/26, WEB-003, SRV-004/006). 앞선 기간누락 질문 정책은 대체하며 조건 자체가 없을 때만 질문한다. 변경 전에 결정/영향 시험을 기록했다. 기존 운영 조정·이미지·다른 미커밋 작업은 보존했다.
- monitoring.defaults.duration_seconds와 EDGE_VLM_MONITOR_DEFAULT_DURATION_SEC를 추가했다. Agent는 원문에 기간/종료 단서가 없으면 모델의 임의 기간을 서버 기본값으로 교체한다. 관리 API도 기간 필드 전부 생략 시 같은 값을 사용한다. 명시 기간/종료·주기/최대한도를 보존하고 기존Job은 바꾸지 않는다. 설정 변경 뒤 같은 Idempotency-Key/turn 재시도는 기존 기간으로 비교하여 원래 Job을 반환한다. 답변에 기본 기간 적용과 로컬 만료를 표시한다.
- 추가 신고의 `작업 통로에 장애물이 생기면 알려줘`는 기간 기본값만으로 해결되지 않는 모델JSON 생성 실패 경로였다. 원문 전체가 명확한 작업통로/통로 장애물 조건 알림이면 사람 출현과 동일한 기존 생성 서비스를 모델 없이 실행한다. 생략대상은 연결전체, 명시 대상/기간/선택적 단일SMS 번호를 보존한다. 등록 즉시 SMS를 발송하지 않는다. 부정/인용/복합/추가명령/오타/주기는 한정 파서에서 제외하며 일반 native/JSON 처리를 보존한다. 기간 선택화로 명시기간이 장치명에 포함되던 파싱도 회귀 시험으로 수정했다.
- 신규 장애물 시험에서 명시대상 사례 실패를 재현 후 수정했다. 최종 집중 `.venv/bin/python -m pytest server/tests/test_obstacle_monitor_direct.py server/tests/test_monitor_default_duration.py server/tests/test_monitor_period_clarification.py server/tests/test_agent_monitor.py server/tests/test_person_monitor_direct.py server/tests/test_person_monitor_targets.py server/tests/test_monitor_creation_recovery.py server/tests/test_monitor_jobs.py -q --tb=short` → **247 passed, 1 warning (4.92s)**. 이후 추가한 파서 부정/복합8건까지 전체 회귀에서 통과했다. native/JSON 기본값 검증은 직접 형식과 다른 `쌓이면`으로 경로를 명확히 분리했다. 로그 `/tmp/edge-vlm-default-obstacle-focused.log`.
- 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **1092 passed, 6 failed, 1 warning (44.54s)**. 기존 LLM설정경계2·runtime기대값2·SMS한도2 실패로 이전 회귀와 동일하며 사용자 운영 설정을 수정하거나 시험을 skip하지 않았다. 로그 `/tmp/edge-vlm-default-obstacle-full.log`. 샌드박스 내부 시험 정지로 중단 후 허용된 샌드박스 밖 실행으로 검증했다. 임시DB/합성장치/모의LLM만 사용했다.
- Chromium `.venv/bin/python server/tests/agent_ui_browser.py --timezone Asia/Seoul` → **1280/390 각각84 passed, failures=[]**. `node --check web/app.js`, `node --check server/tests/browser/agent_ui.js` 통과. 로그 `/tmp/edge-vlm-default-obstacle-ui.log`. UI 안내/캐시20261109-monitor-default-day1, Agent/감시/런타임 문서·README/env 예시를 갱신했다.
- 적용은 서버 재시작·웹 새로고침 필요. **NOT RUN:** 실제 로컬 모델/운영재시작·배포/운영DB Job 생성/Android·VLM·SIM발송/M5. 실제 사용 문장이 아닌 임의 자연어 전체를 모델 없이 해석한다고 주장하지 않는다.

## 2026-11-09 — 조건 알림에 빠진 감시 기간을 질문

- 사용자 `작업 통로에 장매물이 생기면 알려줘`는 조건 알림 의도가 있지만 필수 감시 기간이 없다. 기존 정책상 기간을 만들 수 없는데도 생성 도구 미실행/대상·기간을 확인하라는 일반 안내와 분석 완료로 표시됐다. 오타를 실제 실패 원인으로 단정하지 않고 원문을 유지한다. E-19, WEB-003, SRV-004/006, NFR-007/008/011 보완이며 결정·영향 시험을 구현 전에 기록했다.
- 조건+알려줘 형태의 create 요청에 명시 기간/종료도 시간 단서도 없으면 등록 전 필요한 기간만 묻는다. 모델/생성 도구를 호출하지 않고 기간을 포함한 전체 요청을 다시 입력하도록 안내한다. 숫자/한국어 기간·오늘/내일·종료/시각/계속/당분간 등 단서가 있으면 기존 해석 경로를 보존하며 기본/무기한 기간을 만들지 않는다. 장치 생략의 현재 연결 전체와 기존 기간/인가·도구 정책을 바꾸지 않았다.
- 관리자 SSE done의 선택적 clarification_required=true를 웹이 추가 정보 필요로 표시한다. 실제 등록/분석 완료나 오류로 표시하지 않는다. device WS/DB/API 입력 스키마는 변경하지 않았고 기존 클라이언트는 선택 필드를 무시할 수 있다. JS 캐시를20261109-monitor-period1로 갱신했다. 기간만 답하는 새 후속 등록 기능은 추가하지 않았으며 전체 요청 재입력 방식임을 안내/문서에 명시했다.
- TDD: 신규17건을17실패로 재현했다. 오타/정상 조건·대상명시×연결1/2대6건에서 모델503이어도질문/clarification/원문보존·등록0건/전송없음을 검증했다. 자연어 기간/종료8건과 부정/인용/설명3건은 질문으로 덮어쓰지 않는다. 기존 회귀1건은 장치가 생략되어도 연결 장치를 사용하는 기존 정책에 맞춰 기간·clarification·미등록을 검증하도록 보완했다. 기존 시험 삭제/skip 없음.
- 최종 집중 `.venv/bin/python -m pytest server/tests/test_monitor_period_clarification.py server/tests/test_agent_monitor.py server/tests/test_agent_language.py server/tests/test_person_monitor_direct.py server/tests/test_person_monitor_targets.py server/tests/test_monitor_creation_recovery.py server/tests/test_monitor_sms.py server/tests/test_agent_repeat.py -q --tb=short` → **265 passed, 1 warning (3.24s)**. 로그 `/tmp/edge-vlm-period-question-focused.log`.
- Chromium `.venv/bin/python server/tests/agent_ui_browser.py --timezone Asia/Seoul` → **1280/390 각각84 passed, failures=[] (168검사)**. 기간 질문 delta→clarification done이 추가정보필요이며 오류가 아님을 신규 흐름으로 검증했다. node --check web/app.js 및 server/tests/browser/agent_ui.js, git diff --check 통과. 로그 `/tmp/edge-vlm-period-question-ui.log`.
- 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **1058 passed, 6 failed, 1 warning (45.21s)**. 기존 test_llm_config bad값2건·runtime기본값/기존Job2건·SMS한도2건의 설정 기대 불일치로 앞선 회귀와 같으며 전체통과로 표시하지 않는다. 기존 Starlette/httpx deprecation 경고1건이다. 로그 `/tmp/edge-vlm-period-question-full.log`. 임시DB·모의LLM/API/SSE·합성소켓만 사용했다.
- docs/agent.md에 기존 기간필수/전체 요청 재입력과 표시 상태를 기록했다. 적용은 **서버 재시작 및 웹 새로고침**이다. 기존 운영설정/미커밋작업은 보존했다. **NOT RUN:** 실제모델의 오타/조건 이해·운영재시작/배포/Job·DB·실제Android/VLM/SMS/M5.

## 2026-11-09 — 사용자에게 표시하는 시각을 브라우저 로컬 시간대로 통일

- 사용자 요청으로 점검에서 찾은 UTC 원문 표시와 브라우저/서울 고정 혼용을 수정했다. E-13/34, WEB-001/002/003, SRV-004/006, NFR-002/007/008 관련이며 구현 전에 보완 결정/영향 시험을 기록했다. 기존 runtime-config.json 운영 조정과 별도 이미지 원본·다른 미커밋 작업은 보존했다.
- server/app/display_time.py에 공유 표시 변환을 추가하고 기존 Agent 촬영/부분 답변과 감시 등록/상태/목록·알림의 만료/관찰 시각에 적용했다. MonitorTools가 현재 요청 timezone을 받으며 원본 결과/출처는 변환하지 않는다. 감시 영수증의 보조 출처도 같은 기준이다. 본문에 명시된 날짜·시간대 포함 ISO는 표시용으로 변환하며 naive/날짜만/잘못된 날짜는 추측하지 않는다. DST의 반복 현지 시각은 오프셋으로 구분한다.
- 웹은 localTimezone()의 브라우저 IANA 시간대를 Agent와 기간 분석 요청에 전달한다. 조회근거·감시/사진·보고/장치 상세·툴팁/알림·기록정리 미리보기도 같은 기준으로 표시한다. 알림/모델/단말 본문의 명시 ISO 시각은 렌더링 때 변환하며 분할 SSE도 누적 원문을 기준으로 처리한다. 초를 생략한 ISO와 한글 조사에 붙은 시각도 처리한다. JSON 펼치기는 로컬 표시 복사본을 만들고 라벨을 바꿨으며 저장/전송 원본은 그대로다. HTML 실행 방지와 데이터 불변성을 유지했다. JS 캐시를20261109-local-all1로 갱신했다.
- DB/WS/API ISO 및 조회/보관 경계·중복/ACK·인가·사용자가 직접 지정한 SMS 인용 본문은 보존한다. 날짜 없는 자연어 시간/모델이 잘못 생성한 임의 시각을 정확히 해석했다고 주장하지 않는다. 브라우저 시간대를 확인할 수 없을 때만 Asia/Seoul을 기본으로 사용한다. 새 의존성/API/스키마는 없다.
- TDD: 신규7건을7실패/기존6통과로 재현했다. 최종 신규Python10건은 서울/뉴욕의 감시 등록·목록·알림, 원본 결과 불변/보조 영수증, 직접 등록 요청 timezone 전달/DB원본 보존, DST 반복 시각2건 및 본문ISO/naive·invalid·한글조사/초생략을 검증한다. 기존 native 영수증 기대1건은 로컬 표시 의미를 검사하도록 바꿨다. 기존 시험 삭제/skip 없음.
- 최종 집중 `.venv/bin/python -m pytest server/tests/test_agent_display_time.py server/tests/test_agent.py server/tests/test_agent_monitor.py server/tests/test_agent_multistep.py server/tests/test_agent_history_summary.py server/tests/test_agent_repeat.py server/tests/test_person_monitor_direct.py server/tests/test_person_monitor_targets.py server/tests/test_analysis.py -q --tb=short` → **300 passed, 1 warning (4.62s)**. 로그 `/tmp/edge-vlm-all-local-focused.log`.
- Chromium harness에 선택적 --timezone을 추가했다. 서울1280/390 각각82검사, 최종 뉴욕 각각84검사·다크 각각83검사, 뉴욕 감시 각각47검사·사진 각각23검사·대시보드1366/1920/1024/768/390에서80/80/76/77/77검사가 모두통과(failures=[]). 상세/장치/툴팁·JSON 복사본/원본 불변·본문 분할/초생략·브라우저timezone·DST/HTML비실행을 확인했다. 서울/다크/다른화면은 초생략 분기 추가 전 동일한 전체ISO형식으로 검증했고 최종 뉴욕 회귀는 초생략도 포함했다. 뉴욕 다크 모바일 focused 캡처를 검토했다. 로그 `/tmp/edge-vlm-all-local-{seoul,new-york,dark,monitor,dashboard,photos}.log`. node --check web/app.js·server/tests/browser/agent_ui.js·dashboard_ui.js, git diff --check 통과.
- 최종 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **1041 passed, 6 failed, 1 warning (44.75s)**. 실패는 기존 test_llm_config bad값2건·runtime기본값/기존Job2건·SMS한도2건의 설정 기대 불일치로 앞선 전체회귀와 동일하다. 전체통과로 표시하지 않는다. 기존 Starlette/httpx deprecation 경고1건. 로그 `/tmp/edge-vlm-all-local-full.log`. 첫 전체검사 뒤 초생략ISO 누락을 보완하여 관련검사·뉴욕브라우저·전체검사를 다시 수행했다.
- README·docs/agent.md·monitor-jobs.md의 시간대 정책/표시용 JSON을 갱신했다. 적용은 **서버 재시작 및 웹 새로고침**이다. **NOT RUN:** 운영재시작/배포·운영DB/실제모델의 자연어 시간표현·Android/VLM/SMS/M5. 모든 검증은 임시DB/모의LLM·API/SSE/합성소켓으로 수행했다.

## 2026-11-09 — 누적 서버·웹 변경 커밋 준비

- 사용자 커밋 요청에 따라 현재 서버/웹 구현과 관련 프롬프트·테스트·문서를 함께 커밋한다. 기존 runtime-config.json의 운영 조정값(confirmations/도구기한/VLM횟수/SMS한도)은 작업 트리에 보존하고, 새 agent_request 프롬프트 경로만 커밋에 포함한다. 별도 docs/design 이미지 원본은 포함하지 않는다. 웹에 실제 사용되는 안내 이미지는 HTML과 함께 포함한다.
- 기존 최종 검증은 전체1031통과/설정기대불일치6실패(44.18s), 관련175통과이다. 제품 코드를 바꾸지 않아 pytest/UI 검사를 반복하지 않는다. 커밋 대상 파일의 자격증명 패턴/실제 요청 수신번호 포함 여부 및 git diff --check를 확인했다. 실제 운영 적용/외부 인수는 계속 NOT RUN이다.

## 2026-11-09 — 1번 현장 등 명시 대상을 포함한 사람 출현 직접 등록

- 사용자 원문 `앞으로 3시간 동안 1번 현장에서 사람이 나타나면 알려줘`는 기존 직접 형식이 명시 장치 절을 제외해 모델 JSON 경로로 빠졌다. 같은 의미의 대상 명시 요청을 놓친 문제이며 WEB-003, SRV-004/006, E-19/26 보완이다. 결정/영향 시험을 먼저 기록하고 신규12건을12실패로 재현했다. 실제 운영 모델 응답 원문은 확인하지 않았다.
- 직접 형식에 기간 앞/뒤의 선택적 단일 대상 절을 연결하고 기존 기간/사람 조건/번호·한문장/두문장 처리를 재사용한다. PersonAlert 해석 결과에 원문의 대상 문자열을 포함하고 대상 전체가 실제 등록ID·이름·기존 번호별칭으로 유일하게 일치하는지 먼저 확인한다. 기존 inventory resolver와 원문 대상 검증을 함께 적용한다. 명시 대상은 해당 장치만 사용하며 미등록/모호/복수 대상을 온라인 장치로 대체하지 않는다. 생략한 경우에만 기존 현재연결 전체를 사용한다.
- 기존 MonitorTools/MonitorService의 기간/방식·인가/발송지원·SMS 단일번호/본문·중복키/한도·부분성공을 유지한다. 일반 native/JSON 경로를 보존하며, 기존 native 회귀의 기본 문장은 `발견되면` 변형으로 바꿔 여전히 native 호출/도구선택/실패/이벤트평가를 검증하도록 했다. 명시 대상 미지원 검사였던2개 회귀는 새 정책에 맞춰 대상이 해석 결과에 보존되는지 검증한다. 기존 시험 삭제/skip 없음.
- 신규13건: 사용자3시간원문, 대상 절 앞/뒤, 정확한ID/등록이름, SMS1/2문장6건의 모델503 환경에서 실제10800초 단일Job 등록·다른 연결장치 비선택·SMS설정/origin·등록시미발송; 미등록번호/없는이름/미등록ID/복수대상4건·중복이름/번호별칭충돌2건 거절; 등록된 오프라인 일반 감시 대상을 다른 온라인 장치로 바꾸지 않음1건. 기존 대상생략/반복/JSON복구도 함께 검증했다.
- 최종 `.venv/bin/python -m pytest server/tests/test_person_monitor_targets.py server/tests/test_person_monitor_direct.py server/tests/test_monitor_notify_number.py server/tests/test_monitor_creation_recovery.py server/tests/test_agent_monitor.py server/tests/test_agent_repeat.py -q --tb=short` → **175 passed, 1 warning (1.47s)**. 임시DB·모의LLM/합성소켓만 사용했다.
- 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **1031 passed, 6 failed, 1 warning (44.18s)**. 기존 test_llm_config bad값2건·runtime기본값/기존Job2건·SMS한도2건으로 이전 전체 회귀와 동일한 설정 기대 불일치이며 전체통과로 표시하지 않는다. 기존 Starlette/httpx deprecation 경고1건. 로그 `/tmp/edge-vlm-person-target-full.log`. 기존 설정과 미커밋 작업을 보존했다.
- docs/agent.md·monitor-jobs.md의 대상 명시/생략 안내를 보완하고 git diff --check 통과. **서버 재시작** 후 적용된다. **NOT RUN:** 실제 운영재시작/배포/Job·DB·실제Qwen/Android/VLM/SMS/M5. 웹변경이 없어 JS/Chromium은 NOT RUN. 모의 등록 검증을 실제 감지/현장 인수로 주장하지 않는다.

## 2026-11-09 — 조건 뒤에 번호를 바로 지정한 한 문장 사람 알림

- 사용자 재신고의 한 문장은 앞선 한정 문법이 요구한 첫 `알려줘`가 없어 일반 모델 경로로 빠졌다. WEB-003, SRV-004/006, E-19/26 보완이다. 가상 번호를 사용해 모델503을 강제한6실패/기존형식2통과로 재현했다. 결정과 영향 시험을 먼저 기록했다.
- `앞으로 N단위 동안 사람이 나타나면 [번호로] 알려줘` 및 기존 `…알려줘. 번호로 알려줘`를 동일한 직접등록 문법으로 받는다. 첫 알려줘는 번호 앞에서만 선택적으로 허용하며 마지막 알림 명령·전체 문장 일치를 유지한다. 기존 기간/단일번호 정규화·현재 연결 전체·권한/발송지원·요청키·도구한도·event_driven/확인횟수 정책은 변경하지 않았다. 부정/인용/복합/다중번호는 그대로 제외한다.
- 신규19건: 한문장 국내/국제정중형/번호공백×연결1/2대6건, 제외문장의 한문장형11건, 같은turn재시도/다시해줘2건. 기존20건과 함께39건이며 모델 장애를 강제해도600초 Job/번호/기본설정·origin과 모델호출없음·등록시미발송을 검증했다. 기존 시험 삭제/skip 없음.
- 최종 `.venv/bin/python -m pytest server/tests/test_person_monitor_direct.py server/tests/test_monitor_notify_number.py server/tests/test_monitor_creation_recovery.py server/tests/test_agent_monitor.py server/tests/test_agent_repeat.py -q --tb=short` → **162 passed, 1 warning (1.32s)**. 기존 Starlette/httpx deprecation 경고다. 모의 모델·임시DB·합성소켓만 사용했다. docs/agent.md·monitor-jobs.md를 보완하고 git diff --check 통과.
- **NOT RUN:** 전체pytest(독립 한정 문법 변경으로 관련 회귀 선택, 앞선999통과/6실패를 이번 결과로 재사용하지 않음), JS/Chromium(웹변경없음), 실제모델/운영재시작·Job/DB·실제Android/VLM/SMS/M5. 적용에는 **서버 재시작**이 필요하다. 사용자설정과 기존 미커밋작업은 보존했다.

## 2026-11-09 — 명확한 사람 출현 알림의 직접 등록·partial 오류 표시 수정

- 사용자가 같은10분 사람 출현+번호 알림 문장에서 생성 인자 확인 불가·부분답변이 계속 표시되는 증거를 제공했다. 이 메시지는 기존 CreateJobArgs JSON 검증 실패 분기이며, 실제 운영 모델이 어느 필드/형식으로 실패했는지는 미확인이다. 앞선 복구도 모델이 완전한 JSON을 반환한다는 가정에 의존했다. 추가로 웹이 partial=false라도 안내 본문이 있으면 부분답변으로 덮어쓰는 조건을 확인했다. 관련 E-19/26/27, WEB-003, SRV-004/006, NFR-002/007/008/011이다.
- 구현 전에 보완 결정/영향 시험을 기록했다. 원문 전체가 `앞으로 N시간/분/초 동안 사람이 나타나면 알려줘`와 선택적 단일 번호 알림인 경우만 fullmatch로 식별하고, 서버가 지정 기간·사람 존재 조건·번호와 기존 생략 정책의 SMS 본문을 구성한다. 모델 목록/완성 API를 호출하지 않고 현재 연결 장치 스냅샷에 기존 SMS등록 사전검증/MonitorTools/MonitorService를 적용한다. 기존 Agent 설정·인가 검증은 유지한다. origin=server_request로 구별하고 생성시 문자를 즉시 보내지 않는다.
- 부정/인용/추가조건·행위/명시 장치·주기/다른 조건/여러 번호/잘못된 번호는 한정 경로에 포함하지 않는다. 일반 native/JSON 해석 경로를 유지하고 기존 모델 복구 회귀의 입력만 `발견되면` 변형으로 바꿔 여전히 일반 경로를 검증하도록 했다. 해당 원문은 기간·번호를 다시 모델에 추출하도록 요구하지 않는다. 일반 JSON 검증 실패 안내도 사용자 입력 부족을 단정하지 않고 모델 반환 형식 오류로 표시한다.
- 기간/장치별 요청키/소유권·현재 인가/발송 지원·도구/전체/개별기한·기본 event_driven/확인횟수/cooldown·부분등록 영수증을 보존했다. 원문 전체를 일반 자연어 정규식 해석기로 대체하지 않는다. 기존 런타임 설정·미커밋작업을 보존하고 새 API/DB/WS/외부 구현체는 추가하지 않았다.
- 웹 error 상태는 서버 update.partial===true에만 부분답변 표시를 사용한다. 실패 설명 delta가 있어도 partial=false는 분석 실패로 표시한다. 기존 실제 부분 결과와 내용은 보존하며 JS 캐시를20261109-direct-monitor1로 갱신했다.
- TDD: 최초 신규8건을8실패로 재현했다. 최종 신규Python20건은 모델503을 강제로 반환하는 환경에서 연결1/2대 실제Job/SMS액션·기간600초/운영확인횟수 저장·모델호출없음/생성시미발송, 표현변형/같은turn 중복방지, 연결0대/미지원/도구한도/기간초과,11종 제외 문장·다시해줘의 새등록을 검증한다. 기존 통합 알림/SMS 시험은 서버 직접등록 후 합성 judge를 사용하여 알림→각장치 태그포함sms_send까지 검증했다. 기존 시험 삭제/skip 없음.
- 집중 `.venv/bin/python -m pytest server/tests/test_person_monitor_direct.py server/tests/test_monitor_notify_number.py server/tests/test_monitor_creation_recovery.py server/tests/test_agent_monitor.py server/tests/test_agent_repeat.py -q --tb=short` → **143 passed, 1 warning (1.33s)**. 직후 테스트의 datetime import 위치만 정리했으며 전체 회귀에 포함됐다.
- Chromium `.venv/bin/python server/tests/agent_ui_browser.py` → **1280/390 각각72 passed, failures=[] (144검사)**. 등록실패 설명delta+partial=false 신규 회귀를 추가했고 기존 partial=true 표시도 보존됐다. node --check web/app.js 및 server/tests/browser/agent_ui.js, git diff --check 통과. 로그 `/tmp/edge-vlm-direct-monitor-ui.log`.
- 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **999 passed, 6 failed, 1 warning (44.41s)**. 기존 test_llm_config bad값2건·runtime기본값/기존Job2건·SMS한도2건으로 직전회귀와 동일하며 전체통과로 표시하지 않는다. 기존 Starlette/httpx deprecation 경고1건이다. 로그 `/tmp/edge-vlm-direct-monitor-full.log`. 검증은 임시DB·모의LLM/합성소켓만 사용했다.
- docs/agent.md·monitor-jobs.md에 한정 형식/원문 검증/기본 동작을 기록했다. 적용은 **서버 재시작 및 웹 새로고침**이다. **NOT RUN:** 운영재시작/배포/Job·운영DB/실제Qwen·Android/VLM/SMS/M5. 명확한 해당 형식의 등록은 모델 오류를 강제한 합성 시험에서도 모델 API 없이 성공했으며, 이를 실제 단말 감지/수신 증거로 주장하지 않는다. 다크 검사는 NOT RUN(스타일/레이아웃 변경 없음).

## 2026-11-09 — 생성 도구를 무시한 일반 답변 종료 복구 (E-19/E-26)

- 사용자가 같은10분 조건부SMS 요청에 MONITOR_CHANGE_NOT_EXECUTED·미등록/부분답변이 계속 표시되는 증거를 제공했다. 이 문구는 서버가 create_monitor_job을 지정했지만 모델이 도구 호출 없이 일반 답변으로 종료한 분기다. 앞선 수정/테스트는 올바른 native 호출만 반환해 이 누락 경로를 놓쳤다. 실제 운영 모델의 반환 원문·배포 상태는 확인하지 않았으며 같은 제어 흐름을 합성 응답으로 재현했다. 관련 WEB-003, SRV-004/006, E-19/26/27, NFR-002/007/011이다.
- 구현 전에 보완 결정/영향 시험을 기록했다. 생성 의도·서버 대상이 확인되고 create 도구 지정에도 텍스트 종료가 반환되면 원문·확정 대상·기준시각·시간대·기존 생성 스키마만으로 JSON 인자를 요청당1회 추출한다. 모델의 이전 답변/장치목록/관찰 자료를 입력하지 않는다. JSON/종결/대상 검증 후 기존 execute_managed→SMS등록 사전검증→MonitorTools/MonitorService로 등록한다. native tool_call을 꾸미지 않고 sources.origin=server_recovery와 로그로 구별한다.
- 기존 전체/개별LLM/도구기한·입력/반복/도구한도를 공유한다. 원문 기간/간격·수신번호/인용본문·발송장치/지원·소유권·장치별 요청키 검증을 유지한다. 미등록 대상만 처리하고 일부 성공 후 오류는 실제 영수증/미등록대상을 보존한다. 등록시 SMS를 즉시 보내지 않는다. 등록0건이고 get_devices만 조회한 경우 partial=false와 구체적인 사유를 표시한다. 실제 확보한 관찰/등록 결과의 부분답변은 보존한다. 새 API/WS/DB/웹변경은 없다.
- TDD: 최초11건을11실패로 재현했다. 최종 신규22건은 텍스트단독/장치목록후 종료·장치1/2대·이미 일부등록/동일turn재시도, 원문전용입력·origin·등록시미발송, 불량JSON/기간·번호·대상·발송장치/인용본문·액션누락/빈조건 차단, 반복/도구/입력한도·잘린응답·권한철회·SMS미지원·부분등록, 부정/인용/설명 비복구를 검증했다. 최종 `.venv/bin/python -m pytest server/tests/test_monitor_creation_recovery.py -q --tb=short` → **22 passed, 1 warning (0.39s)**. 인용 입력은 실제 따옴표로 정정해 검증했다. 기존 시험 삭제/skip 없음.
- 집중 `.venv/bin/python -m pytest server/tests/test_monitor_creation_recovery.py server/tests/test_agent.py server/tests/test_agent_monitor.py server/tests/test_agent_multistep.py server/tests/test_agent_language.py server/tests/test_agent_history_summary.py server/tests/test_agent_repeat.py server/tests/test_agent_sms.py server/tests/test_sms.py server/tests/test_monitor_notify_number.py server/tests/test_monitor_sms.py -q --tb=short` → **382 passed, 2 failed, 1 warning (4.87s)**. 실패2건은 기존 SMS한도9/23과 시험기대5/20의 불일치다. 로그 `/tmp/edge-vlm-create-recovery-focused.log`.
- 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **979 passed, 6 failed, 1 warning (44.46s)**. 기존 test_llm_config bad값2건·runtime기본값/기존Job2건·SMS한도2건으로 직전회귀와 동일하다. 사용자설정/미커밋작업은 보존했으며 전체통과로 표시하지 않는다. 로그 `/tmp/edge-vlm-create-recovery-full.log`. 기존 Starlette/httpx deprecation 경고1건이다. 모의LLM·임시DB/합성소켓만 사용했다. git diff --check 통과.
- 적용: **서버 재시작 후 새 질의**. docs/agent.md에 복구 경로/제약을 기록했다. **NOT RUN:** 실제 운영 모델의native/JSON호환(현재실행환경의 설정키 미설정 여부만 확인, 값출력없음), 운영재시작/배포/Job/DB·실제Android/SMS·VLM/M5. 웹변경이 없어 JS/Chromium은 NOT RUN. 모의등록 통과를 실제 운영 성공으로 주장하지 않는다.

## 2026-11-09 — 다시 해줘/다시 해로 직전 질의 반복 (E-27 보완)

- 사용자 요청으로 같은 관리자 세션·conversation_id의 직전 사용자 질의를 반복 실행한다(WEB-003, SRV-004/006, NFR-002/007/011). 구현 전에 E-27 보완에 원문1건의 제한적 메모리 보관·실행/검증 정책과 영향 시험을 기록했다. 사용자 반복 요청은 이 기능의 구현/원문 일시 보관을 승인하며 일반 대화 전체 저장은 추가하지 않는다.
- 기존 MonitorContext에 repr에서 제외한 last_prompt1건을 추가했다. 기존 세션 해시+대화ID 격리,30분 비활성 만료/128대화 상한을 그대로 사용한다. 인가 재검증과 공용 실행 lock 획득 후 단독 `다시 해줘`/`다시 해`/정중형을 원래 질의로 확장하며 반복 토큰은 이전 질의를 덮어쓰지 않는다. 새 질의는 대상을 교체한다. 원래 request는 model_copy로 보존하며 모델 답변/관찰/도구 결과는 반복 지시로 보관하지 않는다.
- 현재 요청 시각과 timezone에서 상대 기간/오늘·어제 경계를 계산하고 대상·접속 상태/서비스 권한을 다시 검증한다. 새 turn은 새 실행, 같은 turn은 기존 SMS/감시 원장 중복 방지를 따른다. SMS unknown 재발송 차단과 감시 삭제 미리보기/확인을 유지하며 조회/감시/SMS에 별도 우회 실행기를 추가하지 않았다. 새로운 API/DB/WS/웹자산 변경은 없다.
- 이전 질의가 없거나 새 대화/세션·만료·상한초과/재시작이면 이전 질의 없음을 안내하고 모델/장치 호출을 하지 않는다. 기존 웹의 대화 지우기/새로고침/로그아웃은 새 conversation_id를 사용한다. 부정/인용/추가 조건·감시 재개 문장은 단독 반복으로 확장하지 않는다. 프롬프트와 docs/agent.md의 제한적 메모리/확장 정책을 보완했다. 기존 미커밋 작업·사용자 런타임 설정은 보존했다.
- TDD: 최초 신규15건 중11 failed/4 passed로 원문 확장/세션격리/원장 검증 부재를 재현했다. 최종 신규19건으로 반복4형식/연속 반복·최신 원문 교체, 새대화/새세션/TTL/대화ID 없음·상한, 부정/인용/추가조건/재개 비확장, SMS sent 명시 재발송/unknown 차단·같은turn 중복방지, 상대이력 시각 재계산, 감시 새turn등록/같은turn 재시도, 삭제 재요청의 확인 보존, 실제 REST/SSE 반복 흐름을 검증했다. 기존 시험 삭제/skip 없음.
- 최종 집중 `.venv/bin/python -m pytest server/tests/test_agent_repeat.py server/tests/test_agent.py server/tests/test_agent_monitor.py server/tests/test_agent_multistep.py server/tests/test_agent_language.py server/tests/test_agent_history_summary.py server/tests/test_agent_sms.py server/tests/test_sms.py server/tests/test_monitor_notify_number.py server/tests/test_monitor_sms.py -q --tb=short` → **360 passed, 2 failed, 1 warning (4.66s)**. 실패2건은 기존 SMS한도9/23과 기대5/20의 불일치다. 로그 `/tmp/edge-vlm-repeat-focused.log`.
- 최종 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **957 passed, 6 failed, 1 warning (44.39s)**. 기존 test_llm_config bad값2건·runtime기본값/기존Job2건·SMS한도2건으로 직전회귀와 동일하며 전체통과로 표시하지 않는다. 로그 `/tmp/edge-vlm-repeat-full.log`. sandbox 밖에서 임시DB/모의LLM·합성소켓만 사용했다. 기존 Starlette/httpx deprecation 경고1건. git diff --check 통과.
- 적용에는 **서버 재시작**이 필요하다. **NOT RUN:** 실제모델/운영재시작·배포/운영DB·실제SMS/Android/VLM/M5. 웹변경이 없어 JS/Chromium은 NOT RUN이며 REST/SSE 테스트로 기존 conversation_id 전달을 검증했다. 직전 질의가 포함된 전체 대화를 DB/로그/출처에 새로 기록하지 않는다.

## 2026-11-09 — 촬영 시각을 로컬 시간으로 표시 (E-13/E-34)

- 사용자 신고를 확인한 결과 웹 Agent 조회 근거는 서울 시간 변환을 하지만 서버가 붙이는 촬영/최신 관찰/부분 답변과 상세 팝업 capture_timestamp는 ISO 원문을 출력했다. 관련 WEB-003, SRV-004/006, E-13/34의 기존 요청 timezone 정책에 맞춰 표시를 보완했다. 결정과 영향 시험을 먼저 기록했다.
- Agent 답변의 촬영/최신 관찰·같은 근거의 수신/조회 기간·부분 답변 시각을 요청 timezone으로 변환하고 날짜·UTC오프셋·IANA 이름을 표기한다. 웹의 기존 요청 Asia/Seoul은 유지하므로 UTC00:30→서울09:30이다. 누락/invalid/naive 촬영 시각은 미확인으로 표시한다. 원본 sources·DB/wire 시각과 촬영/수신 구별·같은 프레임 판정은 보존한다. 모델이 생성한 자유 본문을 문자열 치환하지 않는다.
- 웹 상세 팝업의 capture_timestamp는 기존 fmtDT의 브라우저 로컬 형식을 사용한다. 원본 JSON 보기/기타 payload 필드는 보존하고 JS 캐시 버전을20261109-local-time1로 갱신했다. 기존 미커밋 작업과 사용자 런타임 설정을 보존했다.
- TDD: 신규6건을 먼저6실패로 재현했다. 서울/뉴욕 날짜 경계의 정상·부분 답변, 원본 출처 보존, 누락/invalid/naive 시각, 합성 API의 요청 timezone 전달을 검증했다. 기존 ISO 본문 기대2건은 로컬 표시 기대와 비교하도록 보완했다. 기존 시험 삭제/skip 없음.
- 최종 집중 `.venv/bin/python -m pytest server/tests/test_agent_display_time.py server/tests/test_agent.py server/tests/test_agent_multistep.py server/tests/test_agent_history_summary.py server/tests/test_agent_current_target.py -q --tb=short` → **152 passed, 1 warning (1.65s)**. 실제 SDK 모의 응답/임시DB·합성 소켓을 사용했다.
- Chromium `.venv/bin/python server/tests/agent_ui_browser.py` → **1280/390 각각71 passed, failures=[] (142검사)**. 상세 시각 UTC원문 비노출·fmtDT 변환 회귀1건 추가, 데스크톱 focused 캡처 검토. node --check web/app.js와 server/tests/browser/agent_ui.js 및 git diff --check 통과. 로그 `/tmp/edge-vlm-local-time-ui.log`.
- 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **938 passed, 6 failed, 1 warning (43.35s)**. 기존 test_llm_config bad값2건/runtime기본값·기존Job2건/SMS한도2건의 설정 기대 불일치로 직전회귀와 동일하다. 사용자 설정은 변경하지 않았고 전체통과로 표시하지 않는다. 로그 `/tmp/edge-vlm-local-time-full.log`. 경고는 기존 Starlette/httpx deprecation이다.
- 적용: **서버 재시작 및 웹 새로고침**. **NOT RUN:** 운영재시작/배포·운영DB/사용자브라우저·실제모델/Android/VLM/SMS/M5. 다크모드 검사는 NOT RUN(레이아웃/스타일 변경 없음). docs/agent.md에 표시/원본 구분을 기록했다.

## 2026-11-09 — 전화번호로 알려줘 조건부 SMS와 장치 생략 시 연결 장치 전체 감시

- 사용자가 보고한10분 감시+전화번호 알림 요청은 감시 의도 create로 인식했으나 SMS 판별의 문자/SMS·보내기 동사 요구로 SMS가 누락되고 감시 장치도 없어서 생성 도구를 지정하지 못했다. 가상 번호 원문으로 판별·등록·도구 지정 실패를6 failed/5 passed로 재현했다. 관련 E-19/26/27, WEB-003, SRV-004/006, NFR-002/007/011이다. 구현 전에 보완 결정/영향 시험을 기록했으며 실제 수신번호/본문은 기록하지 않는다.
- 후속 사용자 명시 지시: 감시 장치 생략 시 현재 연결된 모든 장치가 대상이다. 최초 대상 확인 시점 온라인 목록을 고정해 기존 create_monitor_job을 각장치에 지정한다. 완료한 장치를 제외한 다음 대상의 device_id enum으로 도구 선택을 유지한다. 등록 키를 turn+device별로 구분하고 SMS 등록 사전검증에도 같은 키를 사용한다. 새 접속은 대상에 추가하지 않고 명시한 대상은 다른 장치로 대체하지 않는다. DB 스키마/공개API/WS 변경은 없다.
- 조건부 전화번호 알림 표현도 기존 SMS 요청으로 인식한다. 단순 연락처·웹 알림·부정/설명/인용은 새 SMS 권한이 아니며 기존 단일 번호·본문/발송 장치 검증을 유지한다. 본문 생략은 기존 모델의 장치/조건 기반 작성, 별도 발송 장치 미지정은 각 감시 장치로 발송한다. 등록 때 즉시 발송하지 않으며 기존 event_driven 기본값·확인횟수/cooldown·sms_v1 지원/한도/중복 방지를 유지한다.
- 일부만 등록되면 영수증과 미등록 장치를 표시하며 도구 한도/오류로 종료되어도 partial과 누락 대상을 보존한다. 연결 장치가 없으면 구체적인 연결 안내를 제공한다. Agent/의미 해석 프롬프트와 docs/agent.md·monitor-jobs.md를 갱신했다. 사용자 런타임 설정과 기존 미커밋 변경은 보존했다.
- 신규17건: 전화번호 알림 변형3종/비SMS5종, 연결1·2대 실제 Job/SMS 액션 저장→합성 보고→감시 알림→각장치 태그 포함sms_send, 오프라인 제외/주기 미생성/등록시 미발송, 대상목록 고정·명시대상·같은키 중복방지, 연결0대/액션누락/다중번호/잘못된번호/대상 차단, 도구한도 부분 등록을 검증했다. 기존 장치 미지정 거절 회귀2건은 신규 사용자 정책에 맞춰 연결 장치가 없는 경우의 거절로 보완했다. 기존 시험 삭제/skip 없음. 개발중 집중166건 통과, 최종 신규17건 통과.
- 최종 집중 `.venv/bin/python -m pytest server/tests/test_monitor_notify_number.py server/tests/test_agent.py server/tests/test_agent_multistep.py server/tests/test_agent_language.py server/tests/test_agent_monitor.py server/tests/test_agent_current_target.py server/tests/test_agent_sms.py server/tests/test_sms.py server/tests/test_monitor_sms.py server/tests/test_agent_history_summary.py -q --tb=short` → **370 passed, 2 failed, 1 warning (4.44s)**. 실패2건은 기존 SMS한도9/23과 시험기대5/20 불일치다. 로그 `/tmp/edge-vlm-notify-focused.log`.
- 최종 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **932 passed, 6 failed, 1 warning (44.65s)**. 기존 test_llm_config의bad값2건·runtime기본값/기존Job2건·SMS한도2건이며 직전 전체회귀와 같은 설정 기대 불일치다. 전체통과로 표시하지 않는다. 로그 `/tmp/edge-vlm-notify-full.log`. 기존 Starlette/httpx deprecation 경고1건. 최초 sandbox 재현이 TestClient에서 대기해 해당 프로세스만 정리하고 sandbox 밖에서 임시DB/모의LLM/합성소켓으로 검증했다. git diff --check 통과.
- 적용은 **서버 재시작 후 새 요청부터**다. **NOT RUN:** 실제 로컬 모델의 문장 이해/도구 선택·운영 재시작/배포/Job등록·운영DB·실제 SMS/Android/VLM/M5. 웹자산 변경이 없어 JS/Chromium은 NOT RUN. 모의 통과를 실제 문자 수신 증거로 주장하지 않는다.

## 2026-11-06 — SMS 발신 태그 추가 (E-20/E-26 보완)

- 사용자 요청으로 즉시/감시 SMS의 공통 SmsService 전송 본문 앞에 `[AI 현장눈 알림] `을 추가했다(SRV-004/006). 관련 E-20/26과 SMS 계약을 확인하고 구현 전에 보완 결정·영향 시험을 기록했다. 동일 태그로 시작하는 본문은 중복 추가하지 않는다. 저장된 사용자 본문/감시 액션·기존 요청키/미확인 중복 차단은 보존하며 기존 요청 재조회는 재전송하지 않는다. 새 wire 필드/타입·DB 변경이나 Android 변경은 없다.
- wire의500자 한도는 태그 포함으로 검증한다. 초과하면 INVALID_ARGUMENT과 한국어 안내로 거절하며 본문 절단/원장 생성/전송을 하지 않는다. 기존 사용자 설정과 다른 미커밋 변경을 보존했다. SMS 프로토콜 문서에 서버 태그 정책을 반영했다.
- TDD: 일반 본문/500자 경계의 태그 누락·초과 미전송 실패를 먼저3 failed/1 passed로 확인했다. 신규4건으로 태그 추가·중복 방지·원문 원장 보존·같은 요청 재조회·500자 경계/초과 미전송을 검증하고 기존 감시 통합4건의 실제 sms_send 본문 기대를 갱신했다.
- 집중 `.venv/bin/python -m pytest server/tests/test_sms.py server/tests/test_agent_sms.py server/tests/test_monitor_sms.py -q --tb=short` → **109 passed, 2 failed, 1 warning (2.23s)**. 실패2건은 기존 사용자 SMS한도9/23과 시험기대5/20의 불일치다. 최초 sandbox 실행이 TestClient에서 대기해 해당 프로세스만 종료하고 sandbox 밖에서 임시DB/합성 소켓으로 검증했다.
- 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **915 passed, 6 failed, 1 warning (43.74s)**. 실패는 기존 기록과 같은 test_llm_config.py의bad값2건·runtime기본값/기존Job2건·SMS한도2건이다. 기존 설정을 변경하거나 시험을 삭제/skip하지 않았다. 전체통과로 표시하지 않는다. 로그: `/tmp/edge-vlm-sms-tag-pytest.log`. 기존 Starlette/httpx deprecation 경고1건. git diff --check 통과.
- 적용에는 **서버 재시작**이 필요하다. **NOT RUN:** 운영 재시작/배포·운영DB, 실제 Android/SIM 발송·외부 인수/M5, 실제 LLM. 웹 변경이 없어 JS/Chromium 검사는 NOT RUN이다.

## 2026-11-04 — ‘발생한 내역 정리’ 누락 및 구조화된 이력 조회 복구

- 사용자 원문 ‘2시간 동안 발생한 내역 정리해줘’도 근거 없음으로 끝났다. 앞선 수정의 ‘요약’ 전용 진입 조건과 ‘일’ 중심 전체문장 규칙이 같은 의미의 ‘발생한 내역 정리’를 누락한 원인이다. E-34 보완과 영향 시험을 코드 전에 기록했다. WEB-003, SRV-004/006, NFR-002/007/011 관련이다.
- calendar_period의 빠른 경로에 내역/기록/사건/상황/변화·요약/정리·정중한 종결 표현을 보완하고 Agent의 요약 단독 진입 조건을 제거했다. 기존 좁은 형식에 맞지 않는 과거 조회가 모델의 도구 없는 응답 또는 장치 목록 조회 후 종료로 끝나면, 기존 E-27 의미 해석의 선택적history_query를 사용해 서버 선조회로 복구한다. 서버 조회 부분은 공유 내부 함수로 추출해 동일한 인증/기간/건수·도구/시간/입력 한도를 두 경로에 적용한다.
- history_query는 오프셋 포함 시작/종료·대상 명시 여부를 구조화하고 역전/31일초과/미래 범위·감시/SMS/변경·확인/설명과 혼합된 해석을 거절한다. 명시 장치는 실제 원문/등록 목록과 대조하고 잘못된 대상은 실제 목록으로 되묻는다. 미등록 장치를 유일한 온라인 장치로 대체하지 않는다. 오늘/어제는 E-29의 서버 경계를 우선한다. 의미 해석은 원문·등록 목록·요청 시작 시각과 IANA 시간대만 사용하며 관찰 자료/모델 답변은 의도 해석에 넣지 않는다. 기존 최대1회 해석과 남은 반복·전체기한을 지킨다.
- 실제 보고/이벤트 결과와 원문을 최종 요약 입력으로 제공하고, 이전의 근거 없는 모델 응답·장치목록 도구 대화 대신 검증된 자료로 요약을 생성한다. 실제 sources는 보존하며 모델 native 호출을 꾸미지 않고 origin=server_history를 유지한다. 본문/출처/안전 안내 정책, 추가 도구 차단, 기존 write/SMS·WS/DB 정책은 유지한다. 새 공개API/도구/의존성·웹변경은 없고 사용자 런타임 설정과 기존 미커밋 변경을 보존했다.
- TDD: 두 시간 원문·변형3건과 규칙 밖 ‘지난 두 시간 사이 어떤 변화가 있었는지 간추려 줄래?’의 도구 없는 종료/목록 후 종료2건을 먼저 **5 failed**로 재현했다. 신규23건은 실제10~12시 보고·이벤트/경계·모델입력, 규칙 밖 구조화 복구·해석1회·원문/기준시각/시간대 전달, 의도혼합/역전/미래/naive/31일초과/미등록/잘못된장치/잘못된JSON, 부정/미래/인용/복합 비복구, 소진 도구한도·빈 자료·오늘 경계 보존을 검증한다. 기존 시험 삭제/skip 없음.
- 최종 집중 `.venv/bin/python -m pytest server/tests/test_agent_history_summary.py server/tests/test_agent.py server/tests/test_calendar_period.py server/tests/test_agent_multistep.py server/tests/test_agent_language.py server/tests/test_agent_monitor.py server/tests/test_agent_current_target.py server/tests/test_monitor_sms.py server/tests/test_analysis.py -q --tb=short` → **349 passed, 1 warning (6.49s)**. 임시/메모리DB·모의LLM으로 검증했으며 실제 모델의 자연어 이해·답변 성공 증거로 표시하지 않는다.
- 최종 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **911 passed, 6 failed, 1 warning (44.38s)**. 실패는 이전 두 최종회귀와 같은 LLM설정 bad값2건·runtime기본값/기존Job보존2건·SMS시간당/일일한도2건이다. 사용자 설정1/8/4/9·23과 기존 시험기대2/5/2/5·20의 불일치를 보존했다. 전체 통과로 표시하지 않으며 이전 임시 복사본860통과를 이번917건 결과로 재사용하지 않았다. 기존 Starlette/httpx deprecation 경고1건이다.
- docs/agent.md와 점검보고서에 후속 복구 범위를 기록했다. 프롬프트 로딩/변수 검증 및 git diff --check 통과. 최종검사 후 기록만 갱신하며 테스트를 반복하지 않는다. **NOT RUN:** 실제Qwen의 의미해석/최종요약·운영재시작/배포/브라우저·운영DB, Android/VLM/SMS·M5. 웹자산 변경이 없어 Chromium/JS검사는 NOT RUN. **서버 재시작 후 새 질문부터 적용**된다.

## 2026-11-04 — 실제 원문의 조회 도구 없는 정상 종료 수정 (E-34 보완)

- 사용자가 ‘1시간 동안 있었던 일 요약해줘’에 ‘조회 도구에서 확인한 근거가 없습니다. 장치와 조회 기간을 구체적으로 입력해 주세요.’가 분석 완료로 표시되는 실제 실패를 제공했다. 기존 회귀는 모델이 올바른 이력 도구를 선택한 뒤의 조회/범위만 검증해 이 경로를 놓쳤다. 프롬프트 지시만으로 조회를 보장하지 못하므로 E-34 보완/영향 시험을 코드 전에 기록했다. 관련 WEB-003, SRV-004/006, NFR-002/007/011이다.
- calendar_period.explicit_recent_summary는 문장 전체가 명확한 직전 시간/분/초의 순수 과거 요약인 좁은 경우만 식별한다. 숫자/한·두·세·네·반 표현, 요청 시작 시각·시간대와 UTC 기준 경과 시간 계산을 사용한다. 자정·DST를 반영하고31일 범위를 넘기지 않는다. 부정/복합/미래/설명/인용 본문/특정 날짜·시각/모호한 요청은 기존 자율 루프를 유지하며 일반 자연어 해석기를 교체하지 않는다.
- Agent는 해당 순수 요청의 등록된ID/이름/현장 번호 또는 기존 정책의 유일한 온라인 장치를 확인하고 AgentTools로 report/event를 각최대200건 선조회한다. 실제 조회 결과와 원문을 question/server_history_results의 단일user JSON으로 제공해 모델에 요약만 요청한다. 모델 native tool_call로 꾸미지 않고 origin=server_history 로그로 구별한다. tool_choice=none 및 실행 전 검사로 추가 VLM/감시/SMS 실행을 차단한다. 복수 후보는 실제 목록으로 장치 지정을 요청하며 명시한 오프라인 장치의 과거 이력도 조회한다. 실제 빈 조회는 기록 없음으로 끝내고 도구 미실행과 구별한다.
- 기존 인증을 조회 전후 재검증하고 장치 확인/보고/이벤트를 도구 횟수에 포함한다. 전체·개별기한·입력크기·조회기간/200건·잘림/partial/출처를 유지한다. 이미 확보한 자료의 장애 시 부분 답변과 권한 철회 시 추가 자료 비공개 정책도 유지한다. 새 API/WS/DB/외부서비스/설정·웹변경은 없으며 기존 미커밋 변경과 사용자 런타임 설정은 보존했다.
- TDD: 사용자 원문·유사 표현3건의 모델 텍스트 단독 종료, 빈 기록, 복수 장치 선택 누락을 먼저 **5 failed**로 재현했다. 신규34건은 실제 보고/이벤트 [시작,종료) 조회·단일모델요약, 빈 자료/실제목록 선택, 명시ID/별칭/이름의 오프라인 대상 보존, 추가VLM/SMS/감시 거절, 도구·입력한도·권한철회,10종 제외 문장, 자정/DST·요청시각 고정·201건잘림·미등록/중복이름을 검증한다. 기존 한 시간 회귀1건은 모델 도구 호출을 미리 정한 대신 서버 조회와 텍스트 단독 모델을 검증하도록 보완했다. DST 시험의 fold 시각은 UTC로 비교하도록 수정했다. 기존 시험 삭제/skip 없음.
- 최종 집중 `.venv/bin/python -m pytest server/tests/test_agent_history_summary.py server/tests/test_agent.py server/tests/test_calendar_period.py server/tests/test_agent_multistep.py server/tests/test_agent_language.py server/tests/test_agent_monitor.py server/tests/test_agent_current_target.py server/tests/test_monitor_sms.py server/tests/test_analysis.py -q --tb=short` → **326 passed, 1 warning (6.19s)**. 임시/메모리DB·모의LLM만 사용했다.
- 최종 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **888 passed, 6 failed, 1 warning (43.31s)**. 실패6건은 바로 앞 E-34 최종회귀와 같은 test_llm_config.py의bad값2건, runtime기본값/기존Job보존2건, SMS시간당/일일한도2건이다. 현재사용자설정1/8/4/9·23과 시험기대2/5/2/5·20의 기존 불일치를 보존했다. 새 회귀 실패는 없으나 전체통과로 표시하지 않는다. 앞선 별도기본값복사본860통과는 이전수정의 결과이며 이번894건의 전체통과로 재사용하지 않았다. 경고는 기존Starlette/httpx deprecation이다.
- docs/agent.md와 점검보고서의 후속 상태를 갱신하고 git diff --check 통과. 최종검사 후 기록만 갱신하며 테스트를 반복하지 않는다. **NOT RUN:** 실제로컬Qwen의 최종요약/서버호환(현재실행환경의 설정키 미설정, 값출력 없음), 운영 서버재시작/배포·DB/브라우저, Android/VLM/SIM/SMS·M5. 웹자산 변경이 없으므로 JS/Chromium은 NOT RUN. 적용에는 **서버 재시작**이 필요하다.

## 2026-11-04 — 프롬프트 점검 결과 수정 (E-34)

- 사용자가 전반 점검 결과의 수정을 요청해 E-34와 영향 시험을 코드 전에 기록했다. WEB-003, SRV-004/006, NFR-002/007/008/011, E-05/09/11/12/20/21/27/29/30 보완이다. 기존 미커밋 변경과 runtime-config.json의 사용자 설정을 보존했다. 새 API/WS/DB/외부 구성요소/의존성을 추가하지 않았다.
- prompts5종을 패치했다. Agent의 서울 고정 날짜 지침을 요청 timezone으로 통일하고 날짜/경과 기간·고정 예시·과거 보고/이벤트 조회/미래 감시·수신/촬영 시각·기록 식별 기준을 명확히 했다. 일반 조회/즉시SMS/조건부SMS 장치 선택, 사진 파일과 VLM 텍스트·이전 대화 미전달 경계, 감시 동작/기간·인용/불확실성 중복을 정리했다. agent_request의 monitor_action/기간·종료/주기/SMS/삭제범위/확인/null 기준과 평가기의 observation.text 직접 인용·문자열enum·한국어 reason/길이·JSON 단독 출력도 보완했다. 정의되지 않은 주 시작 요일 같은 새 기본값은 만들지 않는다.
- Agent 본문에서 기록별 수신/촬영 시각 행을 제거하고 장치·기간·건수·최신 촬영 시각·실패/독립성·안전 비보장 안내는 유지했다. 실제 sources.observations는 전부 보존하고, 웹의 기본 접힌 ‘조회 근거’를 펼쳐 전체 기록별 메타데이터를 확인한다. textContent로 기록ID/시각을 렌더링하고 JS 캐시 버전을20261104-prompt-audit1로 갱신했다. 별도 CSS 변경은 없다. 기존 감시/SMS 영수증과 장애 시 최대20건 원문 부분 답변은 유지하며 모델 답변/자료를500자에서 강제로 자르지 않는다.
- 잘린 이력은 시간순 앞부분/후반 미확인임을 서버에서 안내한다. 프롬프트는 기존limit=200을 활용하되 잘린 자료를 전체로 판단하지 않고 기간 축소를 요청하도록 했다. 호출/시간/입력 한도와 도구 기본50/최대200·시간순 계약은 유지하며 서버 자동 재조회/페이지 도구는 추가하지 않았다. 같은 도구·장치·정확한 범위·time_basis의 모든 이전 기록ID를 포함하는 완전한 재조회만 이전 잘림 출처를 교체한다. 여러 단계의 부분 조회도 함께 해소하되 다른 범위·종류·장치·기록이 사라진 결과로 기존 근거를 지우지 않는다.
- TDD: 출처50/200건 답변 길이와 잘림 안내 신규3건을 먼저3실패로 재현했다. 수정 전 본문은각3608/13760자였다. 추가 재조회 회귀로 같은 범위의 완전 조회 뒤에도 이전잘림이 남는 문제와 단계별50→60→200 재조회도 재현/수정했다. 신규Python8건은 간결한본문/전체메타데이터·잘림/partial·같은/다른범위·단계별재조회·이전기록ID유실보존을 검증한다. Chromium 신규7검사는 기본접힘·펼치기200건·촬영미확인·모바일폭·다시접기·HTML비실행·초기화를 확인한다. 기존 시험 삭제/skip 없음.
- 최초 집중187건 중1실패는 기존 test_third_visual_call_stops_with_partial_evidence가 로컬 max_visual_calls=4에도2회한도를 암묵적으로 기대한 문제였다. 해당 시험만 monkeypatch로 의도한2회한도를 명시해 경계 검증을 격리했다. 제품 설정/한도는 그대로다. 최종 `.venv/bin/python -m pytest server/tests/test_agent.py server/tests/test_agent_multistep.py server/tests/test_analysis.py server/tests/test_agent_language.py server/tests/test_monitor_evaluator.py server/tests/test_calendar_period.py -q --tb=short` → **192 passed, 1 warning (6.24s)**.
- Chromium `.venv/bin/python server/tests/agent_ui_browser.py`와`... --dark` → **라이트/다크1280/390 각각70 passed, failures=[](총280검사)**. 라이트 데스크톱·다크 모바일 focused 캡처를 직접 검토했다. 모든 API/SSE는 합성 응답이다. node --check web/app.js, node --check server/tests/browser/agent_ui.js 및 프롬프트5종 로딩/변수·UTC/서울/뉴욕 렌더링 검증 통과. 합성50/200건의 서버 출처 포함 본문은각271/272자이고 상세 메타데이터는50/200건 모두 보존됐다. 실제 모델의 답변 길이 검증은 아니다.
- 실제 작업 트리 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **854 passed, 6 failed, 1 warning (43.00s)**. 실패는 test_llm_config.py의bad값 환경변수2건, test_runtime_integration.py의기존Job기본값보존, test_runtime_settings.py의배포기본값, test_sms.py의시간당/일일한도2건이다. 현재JSON의 confirmations=1/도구timeout=8/VLM횟수=4/SMS한도9·23과 기존시험 기대2/5/2/5·20의 차이다. 이번 작업은 해당설정을 변경하지 않았으며 전체통과로 표기하지 않는다.
- 원인 분리를 위해 운영DB/키/캡처/비밀파일 없이 server/simulator/web/prompts와설정만 `/tmp/edge-vlm-prompt-fix-validation-8aiw8lra`로 복사했다. **복사본에만** 위5개설정값을 기존시험 기준2/5/2/5·20으로 맞추고 임시DB경로·LLM키공백으로 전체pytest → **860 passed, 1 warning (43.64s)**. 이는 실제 작업트리의6실패를 감추는 결과가 아니라 설정기대차이 분리 검증이다. 기존설정/시험정합성은 별도과제다. 경고는 기존Starlette/httpx deprecation이다.
- docs/agent.md와점검보고서의후속상태를 갱신했다. git diff --check 및 신규보고서 공백검사 통과. 최종검사 후 인수인계 기록만 갱신하며 테스트를 반복하지 않는다. **NOT RUN:** 실제Qwen의기간해석/도구선택/최종응답/프롬프트주입평가, 운영재시작/배포·운영DB/실제브라우저, Android/VLM/SIM/SMS·외부현장/M5. 적용은 **서버 재시작 및 웹 새로고침**이 필요하다.

## 2026-11-04 — 프롬프트 전반 중복·충돌·누락 점검

- 사용자 요청으로 Agent/요청 의미 해석/기간 추출/이력 분석/조건 평가 프롬프트5종과 실제 호출 코드·런타임 추가 지시·도구 스키마·서버 답변 후처리를 대조했다. E-05/09/11/12/20/21/27/29/30, WEB-003, SRV-004/006, NFR-002/007/008/011 관련이다. 상세 근거·위치·권고·영향 시험은 docs/prompt-audit-2026-11-04.md에 기록했다. 이번 점검에서 제품 프롬프트/코드/설정/운영 데이터를 변경하지 않았고 기존 미커밋 작업은 보존했다.
- 우선 문제3건: 서버가 모든 기록별 출처를 본문에 붙여500자 지침이 전체 응답에 적용되지 않음, 요청 시간대와 Agent의 서울 고정 날짜 지침 충돌, 이력 기본50건이 시간순 앞부분이라 최근 기간 후반을 누락할 수 있음. 나머지5건은 의미JSON 필드 적용 범위, 날짜/경과 기간 우선순위, 수신/촬영 시각 구분, 평가JSON 인용 필드/길이/언어, 장치 선택·사진/기억 기능 경계의 지침 보완이다. 실제 모델 실패로 재현하지 않은 항목은 정적 위험으로 구분했다.
- 중복은 Agent 내부의 장치/기간/동작/인용/불확실성 규칙을 묶는 방향으로 제안했다. 역할별 독립 호출에 필요한 답변 형식/신뢰 경계와 서버가 추가하는 검증 대상·도구 지시는 필요한 반복으로 구별했다. ‘한 시간 요약’ 기존 회귀는 모의 해석 이후 경계/조회 검증이며 실제 모델의 자연어 이해 증거가 아님을 명시했다.
- 합성 재현: `PYTHONPATH=. .venv/bin/python /tmp/edge_vlm_prompt_audit_20261104.py` PASS. 메모리DB65건 중 기본조회50건/끝15건 제외·truncated=true, 모델 본문17자→서버 최종3625자/기록별50행, UTC 프롬프트에서울고정지침 동시 존재, 현재설정의5개 프롬프트 로딩/변수 검증을 확인했다. 운영 DB/모델/네트워크는 사용하지 않았다.
- 관련 `.venv/bin/python -m pytest server/tests/test_agent.py server/tests/test_analysis.py server/tests/test_agent_language.py server/tests/test_monitor_evaluator.py server/tests/test_calendar_period.py -q --tb=short` → **169 passed, 1 warning (5.59s)**. sandbox 밖에서 임시DB·모의LLM으로 확인했다. 기존 Starlette/httpx deprecation 경고1건이다. 보고서 내용 검토 및 git diff --check 통과. 테스트 삭제/skip 없음.
- **NOT RUN:** 실제 Qwen 해석/도구 선택/최종 출력·프롬프트 주입 평가, 운영 서버/DB·재시작/배포, 브라우저, 전체pytest(점검 기록만 변경), Android/VLM/SMS 및 M5. 이번 점검 자체에는 서버 재시작이 필요 없다. 발견한 문제의 제품 수정은 아직 수행하지 않았다.

## 2026-11-04 — 최근 표현 없는 한 시간 이력 요약

- 사용자 요청 ‘1시간 동안 일어난 일을 요약해줘’를 기존 과거 기록 요약 기능으로 처리하도록 prompts/agent_system.md, period_parser.md, agent_request.md를 보완했다(E-05/09/11/21/27, WEB-003). 별도 날짜·시작/종료 시각 없는 과거 요약은 질문 기준 직전 기간으로 해석한다. 1시간/한 시간/30분 예시와 자정 경계·명시 시각 우선·현재 시각 기반 계산을 안내하며, 미래 감시 등록/새 프레임 확인과 구분한다.
- Agent는 같은 기간의 보고·이벤트를 함께 조회해 반복 기록을 묶고 짧게 요약하도록 명시했다. 기존 장치 선택·권한·도구/조회 한도와 기록 부족·잘림·불확실성 안내는 유지한다. 서버의 기간 정규화 코드/스키마/WS/DB/API/운영 데이터를 변경하지 않았다. 이전 답변 간결화와 다른 미커밋 변경을 보존했다.
- 신규 회귀2건은 사용자 원문을 넣고 모의 기간 해석/native 도구 호출 이후 실제 메모리·임시 DB의 [시작,종료) 경계, 보고·이벤트 요약 입력/출처, 신규 현장 질의·감시 생성 없음 등을 검증했다. 모델이 자연어를 실제로 올바르게 해석했다는 증거로 보지 않는다. 프롬프트 문구 고정 시험은 추가하지 않았다.
- 검증: `.venv/bin/python -m pytest server/tests/test_agent.py server/tests/test_analysis.py server/tests/test_calendar_period.py -q --tb=short` → **85 passed, 1 warning (3.42s)**. sandbox 밖에서 임시 DB·모의 LLM만 사용했다. 기존 Starlette/httpx deprecation 경고1건. 프롬프트 내용 검토 및 git diff --check 통과.
- 적용: 서버 재시작 후 새 질문부터 반영된다. **NOT RUN:** 실제 Qwen 자연어 기간 해석/도구 선택/최종 답변, 운영 재시작/배포, 브라우저, 전체 pytest(프롬프트 지침 조정), 실제 단말/VLM·M5.

## 2026-11-04 — 질의 분석 답변 길이 조정

- 사용자 요청에 따라 prompts/agent_system.md와 prompts/history_analysis.md의 답변 형식만 보완했다(E-05/09/11/21, WEB-003). 결론부터 기본3~5문장·500자 이내 목표, 단순 질문1~2문장, 필요시 핵심 목록3개 이내로 답하고 반복 관찰·긴 서론·중복 결론·요청하지 않은 권고를 줄인다. 상세 설명/전체 목록을 명시적으로 요청하면 범위에 맞춰 확장한다.
- 기존 조회/실행 지시와 필수 장치·기간·관찰 시각, 상반된 관찰·자료 부족·실패·불확실성·안전 비보장 지침은 유지했다. 길이는 모델 지침이며 강제 절단이 아니다. 사용자 승인 범위의 표현 조정으로 API/WS/DB/도구/모델 토큰 한도/설정을 변경하지 않았고 기존 미커밋 변경은 보존했다. 문구만 고정하는 테스트는 추가하지 않았다.
- 검증: `.venv/bin/python -m pytest server/tests/test_agent.py server/tests/test_analysis.py -q --tb=short` → **66 passed, 1 warning (2.99s)**. 기존 Starlette/httpx deprecation 경고다. 최초 sandbox 실행이 출력 없이 대기해 해당 프로세스를 정리하고 sandbox 밖에서 임시 DB·모의 LLM으로 완료했다. 프롬프트 내용 검토 및 git diff --check 통과.
- 적용: 프롬프트는 시작 시 캐시되므로 서버 재시작 후 새 질의부터 적용된다. **NOT RUN:** 실제 로컬 Qwen의 답변 길이/내용, 운영 재시작/배포, 브라우저, 전체 pytest(프롬프트 표현만 변경), 외부 단말/VLM/M5.
## 2026-11-04 — 공개용 README 분리 및 개발 문서 이동

- 공개 배포를 위해 기존 `README.md`(M2 개발 문서)를 `docs/development.md`로 `git mv`하고, 별도로 작성한 공개용 문서를 루트 `README.md`로 이동했다. 코드·API·설정·DB는 변경하지 않았다.
- `docs/development.md`의 제목과 상단 안내를 개발 문서 기준으로 수정하고, 이동으로 깨지는 상대 링크를 보정했다. `docs/*` 링크는 같은 디렉터리 기준으로, `prompts/*`·`config.json`·`runtime-config.json`은 `../` 경로로 바꿨다. 외부 링크는 유지했다.
- `AGENTS.md`의 Source of truth에 `docs/development.md`를 추가하고, 루트 `README.md`는 공개용 개요/설치 문서이며 내부 개발 상세는 `docs/development.md`에 둔다는 규칙을 명시했다. 루트 README의 관련 문서 표에도 `docs/development.md` 링크를 추가했다.
- 검증: 두 문서의 상대 링크 대상 존재 확인, 비밀정보(토큰·실서버 도메인) 미포함 확인, `git diff --check` 통과. pytest/브라우저/Android 검증은 NOT RUN(문서만 변경). 운영 반영·배포 NOT RUN.
- 남은 공개 정리(별도 작업): `AGENTS.md`/`PROGRESS.md`/`TASKS.md`/`.idea/`/APK·mapping.txt 노출, 하드코딩된 장치 토큰·실서버 도메인, `README_gitlab.md` 템플릿.

## 2026-11-04 — 라이트모드 콘텐츠 공통 배경 조정

- 사용자 요청에 따라 web/styles.css의 최종 body 배경값만#F3F6FB에서#E2E8F0으로 변경했다(WEB-001/003, NFR-008). 패널 흰색/기존 배경·테두리·그림자, 네이비 헤더, 패널 크기/위치/간격, 다크모드 body 배경#0B1220과 기능은 유지했다. web/index.html의 CSS 캐시 버전만20261104-background1로 갱신했으며 기존 미커밋 변경은 보존했다.
- 검증: `.venv/bin/python server/tests/agent_ui_browser.py --dashboard` 및 `--dashboard --dark`, 각각1366/1920/1024/768/390에서80/80/76/77/77검사 통과(총780, failures=[]). 라이트/다크 데스크톱 캡처에서 공통 배경 변경과 다크모드 유지를 직접 확인했다. git diff --check 통과. 색상만 고정하는 테스트는 추가하지 않았다.
- NOT RUN: pytest/제품JS 구문 검사(CSS값/HTML 주소만 변경), 운영 브라우저 반영·배포, 실제 모델/단말/M5. 적용은 웹 새로고침이며 서버 재시작은 필요 없다.

## 2026-11-04 — 기존 UI 가독성·패널 경계·타임라인 본문 폭 보완

- 사용자 요청 범위는 WEB-001/002/003, NFR-008, E-12 화면 보완이다. web/styles.css의 기존 규칙만 패치했다. 기존3열 비율/패널 위치·크기·간격/반응형 규칙/중앙 개념도 이미지·스타일을 유지하고 제품 JavaScript/서버/API/데이터·이벤트 처리 코드는 변경하지 않았다. 기존 미커밋 변경을 보존했다.
- 타임라인은 grid-column:1/-1이어도 이전 표용 `.timeline-card td:last-child { width:56%; }`가 더 구체적인 선택자로 width:auto를 덮어써 본문을 좁혔다. 해당 잔존 규칙을 제거하고 행 오른쪽에10px만 남겼다. 장치ID 왼쪽·report/event 태그 오른쪽·점/연결선·3줄 말줄임·상세 보기 동작을 유지했다. 본문13px, 날짜/태그11px, 작은 패널 제목16px/700, 장치 보고13px·상태12px·수신시각/배지11px, 대화 추천/안내12px로 보완했다. 원래 큰 제목/본문은 유지했다.
- 주요 텍스트#172B4D·일반 본문#334155, 입력 안내#64748B, 패널/카드 테두리#CBD5E1·그림자0 2px 8px rgba(15,23,42,.06), 배지·추천 질문 테두리 대비를 보완했다. 다크모드 별도 색상/기존 배경 및 중앙 패널 강조는 유지했다. 장치 행간을 조정해 기존260px 패널 안의2개 카드 표시를 유지하고, 추천 버튼 가로 패딩을2px 줄여1366px에서 기존 한 줄 배치를 유지했다. 이미지 크기·위치 관련 규칙은 수정하지 않았다. web/index.html의 CSS 캐시만20261104-readability1로 갱신했다.
- 재현: server/tests/browser/dashboard_ui.js에 report/event별 본문 가용 폭·태그 헤더 우측 배치·3줄 높이 유지6개 검사를 추가했다. 수정 전1366px에서 폭/태그 관련4개 실패를 확인했다. 첫 가독성 변경 후 발견한 장치2개 표시 실패는 행간 보정으로 해결했으며 기존 시험 삭제/skip 없음. sandbox Chromium 실행 제한 후 승인된 실행 경로에서 합성 API/SSE만 사용했다.
- 최종 검증: `.venv/bin/python server/tests/agent_ui_browser.py --dashboard` 및 `--dashboard --dark` 각각1366/1920/1024/768/390에서80/80/76/77/77검사 통과(총780). 기본 대화 및 `--dark` 각각1280/390에서63/63(총252), `--monitor` 및 `--monitor --dark` 각각47/47(총188), 합계1220검사·failures=[]이다. `node --check server/tests/browser/dashboard_ui.js`, `git diff --check` 통과. 라이트/다크 데스크톱과 다크 모바일 캡처를 직접 검토했다. 최종 결과 후 인수인계 기록만 추가하며 브라우저 검사를 반복하지 않는다.
- NOT RUN: pytest/전체 회귀·제품JS 구문 검사(CSS/HTML 주소만 변경), 운영 브라우저 반영/배포·운영 DB/실제 모델·Android/VLM/SMS/M5. 적용은 웹 새로고침이며 이번 CSS 변경 자체에 서버 재시작은 필요 없다.

## 2026-11-03 — 알람·타임라인·입력 UI 변경 커밋 검증

- 사용자 커밋 요청에 따라 E-32/33, Enter 전송, 미확인 감시 알림 분홍색, 주기 스케줄러 정상 INFO 억제 및 관련 문서/시험만 인덱스에 분리했다. 기존 SMS/자연어 확장·날짜/감시 질의 보완·이미지·runtime 설정 등 나머지 미커밋 변경은 작업 트리에 보존한다. 공유 파일은 필요한 부분만 스테이징하고 원본 파일은 되돌리지 않았다.
- 커밋 대상만 git checkout-index로 /tmp/edge-vlm-staged-vsavsfxf에 추출하여 임시 DB/모의 모델로 전체 pytest → 698 passed, 1 warning (39.02s). 별도 미커밋 시험을 삭제/skip한 것이 아니라 커밋된 기반과 이번 인덱스만 검증했다. 이 복사본은 커밋 기준 runtime 설정을 사용하므로 작업 트리 confirmations=1의 기존2실패와 구분한다.
- 같은 복사본 node --check web/app.js, 실제 임시 서버/독립 브라우저2개/별도 관리자 로그인·확인 공유·재시작 인수 PASS. Chromium 대시보드1366/1920/1024/768/390 각각74/74/70/71/71, Agent1280/390 각63, 감시1280/390 각42 검사 통과. git diff --cached --check 통과. 검증 후 기록만 추가했다.
- NOT RUN: 운영 DB/서버 재시작·배포, 실제 모델/단말/SMS/M5. 별도 confirmations 설정 변경은 이번 커밋에 포함하지 않는다.


## 2026-11-02 — 이벤트 알람 확인 서버 영속·전 관리자 공유 구현 (E-33)

- 사용자가 E-33 제안을 승인한 뒤 구현했다. 관련 WEB-001/003, SRV-004/005/006, NFR-002/007/008, E-28/32. 기존 미커밋 변경/운영 설정은 보존했다. SQLite event_alarm_acknowledgements에 장치/메시지 키·확인 시각만 저장한다. 원본 FK/기한/500개 제한이 없어 기록 정리·동일 UUID 재전송·DB 재개방 뒤에도 확인 표식을 유지한다. 보고·이벤트 원문/감시·SMS·사진은 확인 동작으로 삭제하지 않는다.
- 관리자 GET /api/v1/event-alarms는 최근50개/전체 수/50개 밖의 최신 critical/알림음 기준 최신 id를 제공한다. POST /api/v1/event-alarms/acknowledge는 등록 장치·UUIDv4 검증 후 개별 목록(최대1000개) 또는 당시 전체를 원자적으로 확인한다. 반복 확인은 멱등이며 DB COMMIT 실패는 롤백한다. 환경변수 관리자/추가 DB 관리자/인증 비활성 로컬 설정의 기존 의미를 유지한다.
- 상단 확인·카드 X는 같은 이벤트를 전역 확인한다. API 성공 뒤에만 두 표시에서 제거하고 실패하면 알람과 오류를 표시한다. 다른 브라우저는 기존5초 갱신 또는 탭 복귀에 반영한다. 중복 클릭·확인 전 조회의 늦은 응답·로그아웃/재로그인 뒤 이전403 응답을 처리한다. 초기 복원에는 경고음을 내지 않고 새 이벤트만 알린다. 브라우저 로컬 원문 캐시는 제거했다.
- 이전 두 로컬 해제 키 목록은 인증 후 등록 장치와 대조해 서버로 이관하고 성공한 뒤 로컬 키/원문 캐시를 지운다. 실패 시 키를 보존하고 다음 갱신에 재시도한다. 이미 유실된 과거 클릭은 복원할 수 없다. 적용 순서: 서버 재시작 → 예전에 해제한 브라우저부터 새로고침/로그인 → 다른 브라우저 새로고침. CSS/JS 캐시 버전을20261102-event-alarms1로 갱신했다. README/요구사항/결정에 동작과 한계를 반영했다.
- TDD: 신규 API가404로 실패함을 먼저 확인했다. 신규15개 pytest는 독립 세션/DB 재개방, 원본 보존/삭제 후 재전송·새 UUID, 50개 초과/오래된 critical/전체 확인 후 새 도착, 권한·엄격 입력·등록 장치·혼합 요청 원자성, 대문자 UUID·다중 관리자, SQL 실패 롤백·601개 표식 보존, 개발 인증 스위치를 검증한다. 기존 시험 삭제/skip 없음.
- 최종 집중 `.venv/bin/python -m pytest server/tests/test_event_alarms.py server/tests/test_m2_dashboard.py server/tests/test_m2_admin_history.py server/tests/test_history_cleanup.py server/tests/test_m1_protocol.py -q --tb=short` → **63 passed, 1 warning (14.04s)**. Chromium `agent_ui_browser.py --dashboard` 및 `--dashboard --dark` 각각1366/1920/1024/768/390에서 **74/74/70/71/71, failures=[](각360·총720검사)**. 기본 Agent1280/390 각63건(126), 감시 각47건(94) 통과. API 실패/COMMIT 대기·새 저장소·이관·늦은 조회/이전 인증 응답·복원 경고음·탭 복귀 동기화를 포함한다.
- `.venv/bin/python server/tests/event_alarm_browser.py` → **PASS**. 모의 API가 아닌 실제 임시 FastAPI/Uvicorn·SQLite에 Chromium 독립 컨텍스트2개(1280/390), 환경변수 관리자와 추가 DB 관리자로 실제 웹 로그인했다. 확인/X/전체 공유·임시 서버 실제 재시작 후 재로그인/무재등장·동일 내용 새 UUID 재표시를 검증했다. 합성 이벤트만 사용했다.
- 현재 작업 트리 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **848 passed, 2 failed, 1 warning (42.93s)**. 실패는 test_runtime_integration.py::test_new_defaults_explicit_values_existing_job_preserved와 test_runtime_settings.py::test_shipped_defaults_and_cwd_independence이며, 앞선 E-32 검증과 동일하게 별도 수정된 runtime-config.json confirmations=1을 기존 시험이2로 기대한다. 해당 설정/시험을 임의로 되돌리거나 수정하지 않았다. 전체 통과로 표기하지 않는다.
- 실패 원인 분리: `/tmp/edge_vlm_cleanup_snapshot.py`로 비밀/운영 데이터 없는 소스 복사본 `/tmp/edge-vlm-cleanup-validation-zluqwx65`에서 confirmations만 기존 기준2로 설정하고 전체 회귀 → **850 passed, 1 warning (43.80s)**. 실제 작업 트리/설정은 변경하지 않았으며 현재 트리의2실패는 별도 설정·시험 정합성 과제로 남는다. 최종 실행 출력 보관 실패로 pytest/기본 Agent/감시/독립 프로필 검증을 로그에 한 번 더 수집했으며, 위 결과는 수집된 최종 실행 기준이다. 검증 결과 기록만 수정한 뒤 테스트는 반복하지 않는다.
- `node --check web/app.js` 및 browser/agent_ui.js·dashboard_ui.js·monitor_ui.js 구문 검사, `git diff --check` 통과. **NOT RUN:** 운영 DB 적용·운영 서버 재시작/배포/운영 브라우저, 실제 Android/VLM/SMS/모델·외부 현장/M5. 임시 서버 재시작/실제 브라우저 검증과 운영 적용을 구분한다.

## 2026-11-02 — 다른 브라우저에서 해제 알람 재등장 진단·E-33 제안

- 사용자가 상단 빨간 배너와 ‘알람 현황’ 분홍 카드가 다른 브라우저에서 다시 보인다고 신고했다. WEB-001/003, NFR-008 경로를 확인했다. 현재 dismissAlarmBanner/dismissAlert/clearAlerts는 localStorage의 edge_alarm_banner_dismissed/edge_alert_dismissed를 기록하며 서버 API를 호출하지 않는다. activeAlerts도 edge_alerts로 브라우저에만 캐시된다. 각각 해제 키는 최근500개만 남긴다. 쿠키가 아니라 localStorage이며 브라우저 간 공유/서버 영구 확인은 구현돼 있지 않았다.
- pollTimeline은 서버의 report/event를 읽어 로컬 dismissed 키가 없는 warning/critical을 다시 복원한다. 새 브라우저의 로컬 키가 비어 있으므로 재등장한다. 기존 브라우저 검사는 같은 저장소를 유지한 새로고침 유사 복원만 검증했고 독립 프로필 간 동기화를 검증하지 않았다. 별도 ‘최근 감시 알림’의 DB 읽음 기능과는 다른 경로다.
- 기대 동작을 제공하려면 DB 확인 상태와 전 관리자 공유/확인·X의 일관된 의미가 필요하다. AGENTS.md의 명세 변경 선기록/확인 규칙에 따라 E-33 제안·영향 시험을 먼저 기록했다. (device_id,message_id)의 영구 확인 표식, 서버 미확인 목록/확인 API·5초 동기화, 기존 해제 키 이관, 원본 보존 및 새 이벤트 표시를 제안한다. 승인 대기이며 제품 코드/운영 알람·DB는 변경하지 않았다.
- 검증은 코드/저장·조회 경로 내용 검토 및 git diff --check. pytest/브라우저·독립 실제 프로필/운영 데이터/서버 재시작·외부 단말/M5는 NOT RUN(진단·제안만 있음). 기존 작업 트리 변경을 보존했다.

## 2026-11-02 — PeriodicMonitor.tick 반복 실행 로그 정리

- 사용자가 콘솔의 PeriodicMonitor.tick 반복 로그가 신경 쓰인다고 문의했다. 코드와 설치된 APScheduler 소스를 확인했다. dispatcher는0.5초마다 실행할 Job 유무를 확인하고, 라이브러리 apscheduler.executors.default가 Running job/실행 성공을 매번 INFO로 기록한다. main의 INFO 기본 설정으로 콘솔에 전달된다. 실제 스마트폰/VLM 호출은 각 Job의 next_run_at/interval_seconds를 따르며0.5초마다 전송하는 의미가 아니다. 사용자 실제 행/로그 등급은 별도 미확인이다.
- PeriodicMonitor.start에서 해당 executor 로거만 WARNING 수준으로 설정했다. 타이머/작업/실제 질의 주기·기한·상태는 바꾸지 않았고 APScheduler WARNING/ERROR 및 edge-vlm 장치/질의 INFO는 유지한다. docs/monitor-jobs.md에 차이를 안내했다. 기존 미커밋 변경과 runtime 설정은 보존했다.
- TDD: 설치된 run_coroutine_job으로 무작업 tick을 실제 실행하는 새 회귀1건에서 반복 INFO가 캡처되어 실패함을 먼저 확인했다. 수정 뒤 정상 실행 EVENT_JOB_EXECUTED, executor INFO 미출력, executor WARNING/ERROR와 애플리케이션 INFO 출력 보존을 검증했다. 기존 테스트 삭제/skip 없음.
- `.venv/bin/python -m pytest server/tests/test_monitor_periodic.py server/tests/test_monitor_events.py -q --tb=short` → **52 passed, 1 warning (4.82s)**. 기존 Starlette/httpx 경고1건이다. 임시 DB·모의 서비스/가짜 소켓만 사용했고 운영 장치/모델/SMS를 호출하지 않았다. git diff --check 통과. 로그 수준의 독립 값 변경으로 관련 스케줄러·시작/복구·보고 처리 회귀를 수행했다. 전체 pytest/브라우저/실제 운영 로그 반영은 NOT RUN. 최종 검증 후 기록만 갱신하며 검사를 반복하지 않는다.
- 적용은 서버 재시작 후 이루어진다. 실제 WARNING/ERROR인 반복 로그가 있다면 이 변경으로 숨기지 않는다.

## 2026-11-02 — 타임라인 기간 정리 조작부 우측 배치

- 사용자가 기간 선택/삭제 UI를 타임라인 제목 아래 대신 오른쪽 끝에 배치해 관찰 기록을 더 보여 달라고 요청했다. 관련 E-32 UI, WEB-001/003, NFR-008. 영문 표시와 제목을 timeline-heading으로 묶어 왼쪽에 두고 조작부는 오른쪽에 배치했다. 좁은 카드에서는 조작부만 세로로 정렬하고 넓은 카드에서는 가로로 표시하는 container query를 사용했다. 비어 있는 삭제 결과 안내는 display:none으로 공간을 차지하지 않도록 했다.
- HTML/CSS와 배치 브라우저 검사를 패치하고 CSS 캐시 버전을20261102-history-head2로 갱신했다. JS 제품 코드/API/삭제 조건은 변경하지 않았다. 기존 미커밋 변경은 보존했다. 제목 오른쪽 배치/빈 안내 공간을 검사하는 의미 있는 레이아웃 회귀2건을 추가했고 문구·색상 고정 시험은 추가하지 않았다.
- 변경 전 Chromium1366에서 기존 배치의 두 검사 실패를 확인했다. 변경 후 `.venv/bin/python server/tests/agent_ui_browser.py --dashboard`와 `... --dashboard --dark` 각각1366/1920/1024/768/390에서 **65/65/61/62/62 passed, failures=[](각315·총630검사)**. 직접 입력/미리보기/취소·확정·만료/로그아웃과 기존 대시보드 흐름도 유지됐다. 라이트 데스크톱과 별도 렌더링한 다크 모바일의 실제 타임라인 영역 캡처를 검토했다.
- node --check server/tests/browser/dashboard_ui.js, git diff --check 통과. API/SSE/기록은 모의 응답이며 운영 데이터/실제 삭제를 사용하지 않았다. Python/전체 회귀·node --check web/app.js는 NOT RUN(제품 HTML/CSS만 변경). 운영 브라우저 반영/실기기 인수도 NOT RUN. 최종 검증 후 기록만 갱신하며 검사를 반복하지 않는다.
- 적용은 웹 새로고침으로 가능하며 이번 배치 수정 자체에는 서버 재시작이 필요 없다.

## 2026-11-02 — 타임라인 기간 보관 수동 기록 정리 (E-32)

- 사용자가 ‘최근N일 보관·그 이전 삭제’ 제안을 승인했다. E-32에 API/범위/미리보기·확인·호환/영향 시험을 코드 전에 기록했다. 관련 E-02/16/22, WEB-001/003, SRV-004/005/006, NFR-002/007/008. 기존 미커밋 변경을 보존했다. 기간 정리는 타임라인 전용이며 하단 전체 삭제 버튼/API·타이핑 확인은 별도로 유지한다.
- 타임라인에 최근1/3/5(기본)/7/30일 및 직접 정수1~3650일 선택과 ‘이전 기록 삭제’를 추가했다. 1일은24시간이다. 서버 수신 received_at 기준 now-N×24시간 이전만 정리하며 cutoff와 같은 시각은 보관한다. 화면에는 한국시간 경계·보고/이벤트 각각의 삭제 건수와 예상 잔여를 표시하고 명시 확인 뒤 실행한다. 완료 후 실제 삭제/잔여 건수를 알리고 타임라인/장치 최근 관찰을 갱신한다. 0건/잘못된 입력/조회·삭제 실패/기한 만료/중복 클릭/취소/로그아웃·늦은 응답을 처리한다. CSS/JS 캐시 버전은20261102-history-cleanup1이다.
- HistoryCleanup의 관리자 인증 GET /api/v1/messages/cleanup-preview?keep_days=N은 기준 시각과 최대 message id를 고정한다. POST /api/v1/messages/cleanup은 UUID preview_id만 받아 같은 세션/120초 안에 확정한다. 최대100개 메모리 계획·만료/세션 해시·권한 재검증·고정 cutoff/id 상한으로 미리보기 후 새 기록은 제외한다. 재요청은 같은 영수증을 돌려주며 DB 실패는 계획을 소비하지 않는다. 서버 재시작 때 계획은 초기화된다. 새 의존성/스키마/자동 Scheduler·WS 변경은 없다.
- Database는 report/event 원본에만 julianday(received_at)<cutoff 및 id<=미리보기 상한 조건으로 카운트/삭제한다. queries/장치/토큰/감시·평가·알림/SMS/사진 원장은 건드리지 않는다. 삭제와 감시 평가가 경합하면 기존 SOURCE_MISSING/유효성 재검증으로 새 알림 생성을 막는다. 원본에서 분리해 저장한 기존 알림 근거는 보존한다. 타임라인 초기화 세대를 추가해 삭제 전 시작된 장치/타임라인/이전 페이지 응답이 삭제 후 캐시/행을 복원하지 못하게 했다.
- TDD: 새 API가404로 실패하는 것을 먼저 확인했다. 신규13건(기간 API12건+감시 경합1건)은 UTC/KST 경계·동일 cutoff 보존·촬영/수신 구분, 타입별/실제 잔여 건수·신규 ID 보존·중복 실행, 입력/인증/다른 세션·기한/계획 상한·토큰 폐기, 다른 원장 보존·DB 실패 롤백/재확인, 감시 평가 중 원본 정리의 무알림/Job 보존을 검증한다. 운영 DB/기기/모델은 사용하지 않았다. 기존 테스트 삭제/skip 없음. 상단 버튼의 기존 전체삭제 공유창 브라우저 검사는 새 기간 미리보기/확정 및 하단 별도 타이핑 확인 동작 검사로 갱신했다.
- 최종 관련 `.venv/bin/python -m pytest server/tests/test_history_cleanup.py server/tests/test_m2_admin_history.py server/tests/test_m2_dashboard.py server/tests/test_monitor_events.py server/tests/test_monitor_jobs.py -q --tb=short` → **120 passed, 1 warning (7.47s)**. Chromium `agent_ui_browser.py --dashboard` 및 `--dashboard --dark` 각각1366/1920/1024/768/390 폭 **63/63/59/60/60, failures=[](각305·총610검사)**. 기존 Agent1280/390 각각63건(126), 총736검사 통과. 초기 브라우저 모의 UUID의 data: 페이지 randomUUID 미지원은 기존 agentUUID fallback을 쓰도록 검사 환경에서 보완했다. 실제 라이트 데스크톱 및 별도 렌더링한 다크 모바일 기간 선택·확인창 캡처를 직접 검토했다.
- 실제 작업 트리 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **832 passed, 2 failed, 1 warning (39.64s)**. 실패는 test_runtime_integration.py::test_new_defaults_explicit_values_existing_job_preserved와 test_runtime_settings.py::test_shipped_defaults_and_cwd_independence다. 이번 작업에서 수정하지 않은 runtime-config.json의 confirmations가1이고 두 기존 시험은2를 기대한다. 해당 파일은17:46:00 KST 수정 상태이며 별도 변경을 되돌리지 않았다. 이 결과를 전체 통과로 표기하지 않는다.
- 설정 불일치를 분리 검증하기 위해 운영 데이터/비밀 파일을 제외한 현재 소스를 `/tmp/edge-vlm-cleanup-validation-33i26zzw`로 복사하고 그 복사본의 confirmations만 기존 시험 기준2로 설정했다. 운영 DB 대신 임시 경로·모델 키 공백을 사용하고 `/tmp/edge_vlm_cleanup_snapshot.py`로 전체 pytest를 실행 → **834 passed, 1 warning (40.46s)**. 실제 소스/설정/시험은 이 검증을 위해 수정하지 않았다. 재실행은 최초 전체 실패 원인을 분리 확인하기 위한 것이며, 현재 작업 트리의2실패는 별도 설정/시험 정합성 과제로 남는다. 경고는 기존 Starlette/httpx deprecation이다.
- node --check web/app.js, node --check server/tests/browser/agent_ui.js, node --check server/tests/browser/dashboard_ui.js, git diff --check 통과. 승인된 sandbox 밖에서 Chromium/임시 DB·모의 LLM·합성 서비스만 사용했다. 최종 결과 뒤 기록만 갱신하며 검사를 반복하지 않는다. README/SRV-006에 수동 정리 범위/사용법을 반영했다.
- 적용: 새 코드/API를 위해 서버 재시작, CSS/JS 반영을 위해 웹 새로고침이 필요하다. **NOT RUN:** 운영 DB·실제 기록 정리/배포·서버 재시작·운영 브라우저, 실제 Android/VLM/SMS/모델·외부 현장/M5. 수동 삭제 기능이며 자동 보관 정리는 추가하지 않았다.

## 2026-11-02 — 최근 감시 알림 배경 분홍색 강조

- 사용자 요청에 따라 최근 감시 알림의 미확인 카드(.monitor-alert.unread)를 파란색에서 분홍색 계열로 변경했다. 라이트는 배경 #ffe4ee/왼쪽 테두리 #d94f8c, 다크는 배경 #422337/테두리 #f78fbd를 적용했다. 읽음 상태와 감시 Job 카드의 기존 표현/알림 동작은 유지한다. 관련 E-18 UI, WEB-001/003, NFR-008이다.
- index.html의 styles.css 캐시 버전을 20261102-monitor-pink1로 갱신했다. CSS/HTML 주소만 변경했고 JS/API/서버·운영 데이터는 변경하지 않았다. 기존 미커밋 변경을 보존했다. 문구/색상만 고정하는 신규 테스트는 추가하지 않았다.
- `.venv/bin/python server/tests/agent_ui_browser.py --monitor`, `... --monitor --dark` → **라이트/다크1280/390 각47 passed, failures=[](총188건)**. 모의 API/SSE를 사용했고 라이트 데스크톱·다크 모바일의 실제 Chromium 캡처에서 분홍색 카드와 텍스트 가독성을 직접 검토했다. git diff --check 통과.
- 웹 새로고침으로 적용 가능하며 서버 재시작은 필요 없다. **NOT RUN:** 운영 브라우저 반영, pytest/전체 회귀·node --check(CSS만 변경), 실제 단말/LLM·운영 데이터·M5. 최종 검사 뒤 기록만 갱신하고 검사를 반복하지 않는다.

## 2026-11-02 — 일반 감시 등록의 생성 도구 지정 보완 (E-19 보완)

- 사용자 원문 ‘앞으로 3시간 동안 1번 현장에서 사람이 나타나면 알려줘.’의 응답은 장치 목록(phone001 online, phone002 offline)까지만 확보하고 AGENT_TIMEOUT으로 끝났다. 감시3시간 동안 서버가 대기하는 기능이 아니라 등록 Agent 단계의 시간 초과다. 실제 Qwen의 어느 호출이 얼마나 지연됐는지는 로그 없이 확정하지 않았다.
- required_change가 조건부 SMS 등록만 create_monitor_job으로 지정하고 일반 감시 등록은 auto로 두는 차이를 확인했다. E-19 보완/영향 시험을 코드 전에 기록하고 WEB-003, SRV-004/006, NFR-002/007로 수정했다. 일반 create 의도에서 원문/기존 구조화 해석의 명시 기간과 유일한 장치를 확인하면 create_monitor_job을 지정하고 해당 device_id만 스키마 enum으로 제공한다. 목록 조회를 먼저 반환하더라도 실제 생성 호출까지 지정을 유지한다.
- 일반 등록과 조건부 SMS 등록의 강제 지시를 분리했다. 일반 요청에 SMS 번호/액션을 요구하지 않으며, 조건부 SMS인 경우에만 기존 본문/번호 지시를 추가한다. 기존 _create의 원문 장치/기간/간격·권한/정책/중복키 검증, event_driven 기본값·실제 등록 영수증, 전체/모델/도구 한도를 유지한다. 모델 자유 텍스트나 조회된 장치를 토대로 임의 Job을 생성하는 fallback은 추가하지 않았다. 생성 Tool이 없으면 기존 ‘감시가 등록되지 않았습니다’ 안내를 유지하고 미실행 오류로 종료한다.
- TDD: 생성 도구 미지정과 모의 모델의 목록 조회 후 auto 응답 지연2건을 먼저 **2 failed**로 확인했다. 모의 지연 모델은 get_devices 이후 tool_choice가 create_monitor_job이 아닐 때 기한을 넘도록 구성했고 수정 뒤 실제 메모리 DB에 phone001/10800초/event_driven/SMS없음 Job이 생성됐다. 장치 enum과 실제 VLM query 생성0건도 확인했다. 신규 총10건에는 대상/기간 누락·다중/미등록 대상·부정·설명/인용·이름 충돌의 비강제/무생성8건을 포함한다. 실제 모델 재현이라는 의미는 아니다.
- 초 집중 검사에서 기존 ‘도구 미실행 시 미등록 안내·거짓 성공 차단’ 시험1건이 안내 delta 누락을 발견해 서버 안내를 유지하도록 코드에서 보완했다. 기존 시험을 수정/삭제/skip하지 않았다. 최종 집중 `.venv/bin/python -m pytest server/tests/test_agent_monitor.py server/tests/test_agent.py server/tests/test_agent_language.py server/tests/test_monitor_sms.py server/tests/test_monitor_delete.py -q --tb=short` → **243 passed, 1 warning (3.49s)**.
- 최종 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **821 passed, 1 warning (37.47s)**, 전체 실행1회. 경고는 기존 Starlette/httpx deprecation이다. 승인된 sandbox 밖에서 임시/메모리 DB·모의 LLM·합성 장치만 사용했다. git diff --check 통과. 최종 검증 후 기록만 갱신하며 검사를 반복하지 않는다. 기존 미커밋 변경은 보존했다.
- docs/monitor-jobs.md에 일반 등록의 도구 지정·검증/지연 한도를 추가했다. 적용에는 서버 재시작이 필요하다. **NOT RUN:** 운영 서버 재시작/배포·실제 Job 등록/운영 DB, 실제 Qwen의 단계별 지연·도구 선택/생성 인자, 실제 브라우저·node --check(웹 자산 변경 없음), Android/VLM/SMS/외부 현장·M5. 도구 지정을 보완해도 실제 모델/네트워크 자체가 지연되면 기존 실행 기한은 적용된다. E-31 cancelled 삭제 범위는 승인 대기 그대로다.

## 2026-11-02 — 현장눈 대화 Enter 전송 (E-12 보완)

- 사용자 요청에 따라 대화 질문 textarea(agent-prompt)에 keydown 처리를 추가했다. Enter는 requestSubmit(agent-send)로 기존 버튼의 폼 검증/전송 흐름을 재사용한다. Shift+Enter와 한글 조합 중 isComposing/keyCode229는 기본 입력을 유지한다. 일반 Enter의 기본 줄바꿈은 막고, 키 반복/진행 중 요청은 추가 submit을 만들지 않는다. 공백은 기존 검증으로 전송하지 않는다. 보조 기간 분석/장치 직접 질의와 API/서버 동작은 바꾸지 않았다.
- 안내 문구에 Enter/Shift+Enter 사용법을 추가하고 index.html의 app.js 캐시 버전을 20261102-enter1로 갱신했다. 기존 미커밋 변경은 보존했다. 새 키보드 브라우저9개 검사는 한글 조합·229·Shift/다른 키·공백, Enter 전송/여러 줄 본문, 진행 중/반복 중복 방지를 확인한다. 단순 문구 고정 시험은 추가하지 않았다.
- TDD: 수정 전 Chromium1280에서 Enter 전송/본문/중복 검사4건 실패(59 passed)를 먼저 확인했다. 수정 후 `.venv/bin/python server/tests/agent_ui_browser.py` → **1280/390 각각63 passed, failures=[]**. 데스크톱·모바일 캡처를 직접 검토했다. API/SSE는 모의 응답이며 브라우저 합성 KeyboardEvent를 사용한다.
- `.venv/bin/python -m pytest server/tests/test_agent.py -q --tb=short` → **36 passed, 1 warning (0.78s)**. 기존 Starlette/httpx 경고1건이다. node --check web/app.js, node --check server/tests/browser/agent_ui.js, git diff --check 통과. 승인된 sandbox 밖에서 Chromium·임시 DB/모의 LLM만 사용했다. 최종 검증 후 기록만 갱신하며 검사를 반복하지 않는다.
- 적용은 웹 새로고침으로 가능하며 서버 재시작은 필요 없다. **NOT RUN:** 실제 OS/하드웨어 한글 IME·운영 브라우저 입력, 실제 LLM/스마트폰·운영 DB, 전체 pytest(독립 UI 입력 변경이라 관련 API/브라우저로 검증), 외부 현장/M5.

## 2026-11-02 — 전체 감시 삭제의 목록 조회 후 Tool 누락 실패 수정 (E-24 보완)

- 사용자가 첫 문장의 실제 실패 응답(MONITOR_CHANGE_NOT_EXECUTED, 부분 결과 list_monitor_jobs1건)을 제공했다. 삭제 확인 대기가 아니라 실행 실패임이 확인됐다. 앞선 진단은 모의 모델이 delete_monitor_jobs를 반환하는 정상 경로만 검증해 이 실패 경로를 놓쳤다. 기존 동작 보장을 위한 버그 수정으로 E-24 보완/영향 시험을 코드 전에 기록했다. E-31 cancelled 범위 추가는 별도 승인 대기를 유지했다.
- 기존 Agent는 지정 tool_choice를 모델이 무시하고 list_monitor_jobs 후 일반 텍스트로 종료하면 바로 MONITOR_CHANGE_NOT_EXECUTED를 반환했다. 이제 원문에서 삭제 도구가 지정됐고 실제 목록 조회가 성공한 뒤 정상 stop 텍스트가 왔지만 삭제 도구를 실행하지 않은 경우에만 서버가 동일 execute_managed→MonitorTools.execute→기존 삭제 서비스를 빈 인자로 호출한다. 모델의 텍스트/조회한 Job ID를 대상이나 승인으로 사용하지 않는다. 모델 native 호출을 생성한 것처럼 꾸미지 않으며 origin=server_recovery 로그와 상태로 구분한다.
- 미확인 요청은 미리보기만 반환하고, 동일 인증·대화/120초/고정 ID 확인이 있는 경우에만 실제 제거한다. 원문 범위/장치·소유자/1000건/도구 횟수 및 기한을 재검증하고 실패하면 기존 안전한 오류로 종료한다. 실제 삭제 서비스 결과만 출처/서버 영수증으로 반환해 추가 LLM 호출 없이 끝낸다. 단순 조회·미지원 cancelled·기한 초과/새 대화·목록 조회 없는 모델 성공 문장을 삭제로 확대하지 않는다. 생성/SMS/실시간 도구의 일반 실행 대행은 추가하지 않았다. 운영 Job/DB를 수정하지 않았고 기존 미커밋 변경은 보존했다.
- TDD: 사용자 원문/만료/장치범위의 list_monitor_jobs→stop 및 빈 목록4건을 먼저 **4 failed**로 재현했다. 신규 총11건은 이4건, 단순 조회·미지원 상태·기억 없는 확인3건, 도구 한도1건, 확인 기한/새 대화2건, 실제 목록 조회 없는 응답1건이다. 미리보기 전 무변경, 후속 확인 뒤 고정 대상만 제거하고 새 Job 보존까지 실제 메모리 DB 서비스로 검증했다. 기존 시험 삭제/skip 없음. docs/monitor-jobs.md에 해당 복구 경로를 추가했다. 웹 자산 변경은 없다.
- 최종 집중 `.venv/bin/python -m pytest server/tests/test_monitor_delete.py server/tests/test_agent.py server/tests/test_agent_monitor.py server/tests/test_agent_language.py -q --tb=short` → **176 passed, 1 warning (1.84s)**. 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **811 passed, 1 warning (39.00s)**, 전체1회. 경고는 기존 Starlette/httpx deprecation이다. 승인된 sandbox 밖에서 메모리/임시 DB·모의 LLM·합성 소켓만 사용했다. git diff --check 통과. 통과 후 기록만 갱신하며 검사를 반복하지 않는다.
- 적용: 서버 재시작 뒤 최초 삭제 요청부터 다시 진행한다. ‘감시목록에 모든 감시 지워’→대상 건수 질문→같은 대화에서 ‘네, 삭제해줘’ 순서다. **NOT RUN:** 운영 서버 재시작/배포·실제 감시 삭제/DB, 실제 Qwen의 해당 응답 재검증, 실제 브라우저·node --check(웹 변경 없음), 외부 단말/M5. 취소된 감시만 삭제하는 E-31은 구현하지 않았다.

## 2026-11-02 — 감시 목록 삭제 세 문장 진단·E-31 제안

- 사용자 세 문장을 E-24/27, WEB-003, SRV-004/006 경로에서 확인했다. 세 문장 모두 intent='delete'로 인식된다. 전체 삭제 원문은 현재 코드의 required_change/delete_monitor_jobs 및 범위 all로 미리보기/확인/삭제가 동작한다. 반면 ‘취소된 감시’와 ‘취소된 모든 감시’는 _delete가 ‘취소된’을 명시적으로 차단하고 prepare_delete도 all/expired만 허용해 MONITOR_CLARIFY가 발생한다. 단순 지워/지우기 동사 미인식 문제가 아니다.
- `PYTHONPATH=. .venv/bin/python -m pytest /tmp/test_edge_vlm_delete_phrases_diagnosis.py -q --tb=short` → **3 passed (0.33s)**. 두 취소된 문장은 미지원 거절을 검증하는 진단이며 동작 수락 시험이 아니다. 전체 문장은 cancelled Job을 포함한 메모리 DB에서 실제 MonitorService를 통해 미리보기 시 보존·같은 대화 후속 ‘네, 삭제해줘’ 시 목록 제거를 확인했다. 모의 LLM/메모리 DB만 사용했고 운영 감시는 삭제하지 않았다.
- 첫 문장의 실제 실패는 사용자 응답/실행 중 코드 버전을 확보하지 않아 확정하지 않았다. 삭제 전 확인이 필요한 정상 동작과 실제 오류를 구분한다. 운영 서버를 임의 재시작하거나 DB에 접근하지 않았다.
- 취소된 감시 삭제는 기존 E-24의 전체/만료 지원 범위를 바꾸므로 AGENTS.md 규칙에 따라 E-31 제안과 영향 시험을 먼저 기록했다. cancelled 우선 필터와 상태 재검증·기존 인증/소유자/대화120초/고정 대상/이력 보존을 유지하는 안이며 승인 대기다. 제품 코드는 수정하지 않았다.
- git diff --check 통과. **NOT RUN:** 실제 Qwen/native 인자/브라우저·운영 서버 버전 및 DB, 실제 감시 삭제, 전체 pytest(진단·제안만 있음), 외부 단말/M5.

## 2026-11-02 — 주기 감시의 관찰 질문과 알림 조건 분리 (E-30)

- 사용자가 E-30 분리 방식을 승인했다. 먼저 decisions의 승인 상태/구체적 입력·호환 정책을 갱신하고 SRV-003/004/005/006, WEB-003, NFR-007로 구현했다. 기존 미커밋 변경을 보존하고 원래 DB/감시/스케줄러/QueryService 경로에 패치했다. 새로운 서비스/의존성/WS 메시지나 Android/VLM 구현은 추가하지 않았다.
- MonitorCreate와 이를 상속하는 create_monitor_job에 query_prompt(선택적·공백 아닌1~2000자)를 추가했다. event_driven에 지정하면 거부하며 periodic_query만 지원한다. query_prompt에 해당 SMS 액션의 정규화 수신번호 또는 문자 본문이 들어가면 등록을 거부한다. Agent 시스템 프롬프트와 Tool 설명은 단말 관찰 질문과 서버 알림 조건을 구분해 작성하도록 했다. 사용자 예시의 물체 종류/위치 설명 요청을 질문으로 구성하도록 예시를 포함하고 주기/기간/번호·본문/예약·발송 지시는 제외한다.
- db.py의 additive MONITOR_EVALUATOR_COLUMNS에 nullable query_prompt를 추가했다. MonitorService는 질문을 저장·조회하고 등록 해시에 포함한다. 미지정/null은 해시에서 제외해 기존 Job의 등록 키 재시도와 호환되며, 같은 키의 질문 변경은409다. 기존 데이터/owner/Job/알림/이력/조건은 재해석하거나 이동하지 않는다.
- PeriodicMonitor.tick은 Job의 질문을 회차에 전달하고 _execute는 query_prompt 또는 기존 condition_text fallback으로 기존 fresh_frame query를 보낸다. 서버 ConditionEvaluator는 기존 condition_text를 계속 평가한다. 기존 busy/시간제한/상태·세대 검증/중지/기한/재시작·증거 재처리 경로는 유지한다. 질문은 Job/API 및 Agent의 결정적 등록 영수증에 표시해 실제 등록 내용을 확인할 수 있다. 웹 자산 변경은 없다.
- TDD: 별도 질문의 모델/저장 미지원으로 신규2건이 실패하고6건이 통과하는 것을 먼저 확인했다. 신규 총15건은 질문 저장·공백 제거/재개방·키 재시도/변경 충돌, 빈값/초과/잘못된 타입/event_driven 거부, 레거시 컬럼 없는 DB·이전 요청 해시의 additive 복구/null 호환, 국내/국제/공백 번호·본문 비전달, 실제 QueryService→가짜 WS의 질문과 ConditionEvaluator의 조건 분리를 포함한다. 원문 '5분 주기로3시간 동안 통로에 물체가 뭐가 있는지 알려줘'는 모의 native/구조화 해석→실제 Job(300초/10800초)→등록 영수증→가짜 소켓의 설명형 질문 전송까지 확인했다. 실제 Qwen의 해석 결과라는 의미는 아니다. 기존 시험 삭제/skip 없음.
- 최종 집중 `.venv/bin/python -m pytest server/tests/test_monitor_jobs.py server/tests/test_monitor_periodic.py server/tests/test_agent_monitor.py server/tests/test_monitor_evaluator.py server/tests/test_monitor_sms.py server/tests/test_runtime_integration.py -q --tb=short` → **264 passed, 1 warning (10.80s)**. 이후 이전 형식 해시 복원을 독립적으로 구성한 migration 회귀1건을 보강하고 해당 시험 **1 passed (0.17s)**를 확인했다.
- 최종 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **800 passed, 1 warning (39.28s)**, 전체 실행1회. 경고는 기존 Starlette/httpx deprecation이다. 승인된 sandbox 밖에서 임시 DB/모의 LLM·평가기/합성 소켓만 사용했다. git diff --check 통과. 통과 후 기록만 갱신하며 테스트는 반복하지 않는다.
- 적용: 서버 코드와 prompts/agent_system.md를 배포하고 서버를 재시작한다(프롬프트 캐시). 기존 감시는 원래 질문이 저장돼 있지 않으므로 자동 변환하지 않는다. 기존 감시를 취소하고 query_prompt를 포함한 새 감시를 등록하면 적용된다. 이번 작업에서 운영 Job을 생성/취소/수정하지 않았다. 알림은 기존 연속확인·false_to_true/cooldown 정책을 따르며 매 회차 보고 기능은 추가하지 않았다.
- **NOT RUN:** 운영 DB 마이그레이션/서버 재시작·배포/운영 감시 재등록, 실제 Qwen의 새 query_prompt 생성·누락률/의미 보존, 실제 Android/VLM의 질문 수신·답변, SMS/현장·M5, 브라우저·node --check(웹 자산 변경 없음). 모의 native/서비스 통과와 외부 인수 완료는 구분한다.

## 2026-11-02 — 주기 감시 조건이 VLM 질의로 전달되는 문제 진단·E-30 제안

- 사용자가 5분/3시간 통로 물체 설명 요청이 ‘통로에 물체가 감지됨’으로 등록되고 단말 질문도 같다고 신고했다. E-17/19/27, SRV-003/004/006으로 확인했다. PeriodicMonitor._execute가 QueryService.submit의 prompt로 check['condition_text']를 직접 전달한다. MonitorCreate에는 별도 관찰 질문 필드가 없고 docs/monitor-jobs.md J4도 조건 전체 전송을 명시한다. 서버에서 단정문을 보내는 경로가 확인됐으며 실제 최초 모델 등록 인자는 확보하지 않았다.
- `PYTHONPATH=. .venv/bin/python -m pytest /tmp/test_edge_vlm_monitor_prompt_diagnosis.py -q --tb=short` → **1 passed (0.25s)**. 임시 DB의 condition_text='통로에 물체가 감지됨'/300초/10800초 Job을 가짜 소켓으로 실행하여 기존 WS query.payload.prompt가 같은 문장임을 검증했다. 기존 소비/질의 서비스를 사용하고 실제 단말/모델/SMS/운영 DB는 호출하지 않았다.
- 현재 명세 변경이 필요하므로 AGENTS.md의 ‘Need a spec change? Do not edit code first: append a proposal + affected tests to docs/decisions.md and ask the user.’에 따라 E-30 제안을 먼저 기록했다. 관찰 질문 query_prompt와 알림 condition_text를 분리하고 기존 Job은 fallback 유지·새 등록에 적용하는 안이다. 매회 보고 기능과 조건부 알림은 별개임을 명시했다. 제품 구현/운영 Job 변경은 하지 않았다.
- git diff --check 통과. **NOT RUN:** 실제 Qwen의 원문 해석/native 등록, 실스마트폰 VLM 질문/답변, 운영 Job/DB 변경·배포, 전체 pytest/브라우저(진단·제안만 있음), 외부 현장/M5. 제안은 승인 대기다.

## 2026-11-02 — 오늘/어제 하루 조회의 로컬 날짜 경계 수정 (E-29)

- 사용자가 로컬 시간 고려 여부 확인과 수정을 요청했다. E-05/09/11/27, WEB-003, SRV-004/006, NFR-007로 매핑하고 코드 전에 E-29를 기록했다. 기존 local_now(ZoneInfo)와 DB julianday 비교는 시간대를 고려하지만, LLM이 오늘 조회를 어제 시작/UTC자정으로 잘못 계산해도 허용하던 것이 확인된 누락이다. 실제 운영 응답의 도구 인자 확보와는 구분한다.
- calendar_period.py의 explicit_calendar_day는 세부 시각/상대 기간/다른 날짜·복합 범위 없는 오늘 또는 어제 하루 요청만 요청 시간대의 자정~다음 자정으로 확정한다. 인용 내용은 제외한다. 세부기간·최근24시간·여러 날짜 비교는 기존 모델 해석을 유지한다. 호스트 날짜나 UTC 날짜 문자열로 필터링하지 않으며 ZoneInfo 달력 연산으로 DST도 반영한다. 웹 Agent는 기존 Asia/Seoul, 직접 API/기존 분석은 요청 timezone을 사용한다.
- Agent는 요청 시작 시각을 한 번 고정해 시스템 프롬프트와 모든 이력 호출에 재사용한다. 해당 하루 요청의 report/event Tool 인자·실제 SQL 조회·다음 모델 요청의 호출 이력·도구 결과/출처를 동일 경계로 보정했다. 기존 분석도 동일 도우미로 명시적 하루 경계를 계산하며 이 경우 기간 추출 LLM 호출을 생략한다. 일반 기간 해석에는 고정된 요청 시작 시각을 전달한다.
- 서버 수신 시각 received_at 기준과 촬영 시각 표시를 유지했다. 어제 촬영하고 오늘 수신된 기록은 오늘 조회에 포함되는 기존 계약이다. 50자 출력/출처·불확실성 표시 정책, auth/DB 스키마/소유자/WS/감시/SMS/사진/웹 자산은 수정하지 않았다. 기존 미커밋 작업은 보존했다. 사용자 문서 docs/agent.md에 날짜 경계/수신 기준을 반영했다.
- TDD: 신규 native Agent report/event4건과 기존 분석1건에서 어제 자료 포함 또는 UTC자정으로 인한 새벽 누락을 먼저 재현해 **5 failed**를 확인했다. 신규 총26건은 로컬 자정 직전/직후 및 [start,end) 경계, UTC 전날15시 포함, 어제·UTC/한국/뉴욕 요청 시간대, DST25시간, 인용/세부기간·복합 범위 보존, 요청 중 자정 경과에도 기준 고정, 실제 다음 모델 입력의 기간/기록 일치를 검증한다. 운영 DB/실제 모델은 사용하지 않았다.
- 최종 집중 `.venv/bin/python -m pytest server/tests/test_calendar_period.py server/tests/test_agent.py server/tests/test_analysis.py server/tests/test_agent_multistep.py server/tests/test_agent_tools.py -q --tb=short` → **129 passed, 1 warning (3.16s)**. 첫 전체는 **784 passed/1 failed (39.22s)**: 기존 test_general_event_alert_question_preserves_existing_answer가 어제 질문에 기준일 오늘 자료를 넣어 잘못된 기간에 의존하던 시험이었다. 합성 자료를 실제 어제로 맞추고 원래 답변 assertion을 유지·실제 어제 경계 assertion을 추가했다. 삭제/skip 없음. 해당1건 **1 passed (0.22s)** 확인 후 변경된 시험을 포함해 전체를 재실행했다.
- 최종 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **785 passed, 1 warning (38.29s)**. 경고는 기존 Starlette/httpx deprecation. 승인된 sandbox 밖에서 임시/메모리 DB·모의 LLM·합성 소켓만 사용했다. git diff --check 통과. 최종 통과 후 결과 기록만 갱신하며 검사를 반복하지 않는다.
- 적용에는 서버 재시작이 필요하다. **NOT RUN:** 운영 서버 재시작/배포·운영 DB, 실제 Qwen의 도구 선택/최종 답변, 실제 브라우저/UI·node --check(웹 변경 없음), 외부 Android/VLM/SMS·M5. 이번 수정은 명확한 하루 요청의 범위 보정이며 복합 자연어 전체의 날짜 해석 정확성을 보장하지 않는다.

## 2026-11-02 — 오늘 요약 요청의 어제 기록 포함 가능성 진단

- 사용자 신고에 따라 E-09/11/27, WEB-003, SRV-004/006의 기간 해석·조회·출처를 읽기 전용으로 검토했다. Agent 시스템 프롬프트는 오늘/어제를 Asia/Seoul 자정 기준으로 지시하지만 실제 start_at/end_at은 모델이 생성한다. HistoryArgs는 시간대/순서/최대31일만 검증하고 원문의 오늘과 대조하지 않는다. resolve_relative_period의 오늘/어제 보조함수는 런타임 호출 경로에 연결되지 않았다. DB reports_between은 전달된 기간을 julianday(received_at)의 [start,end)로 정확히 필터링한다.
- `/tmp/test_edge_vlm_today_diagnosis.py`에서 기준2026-10-29·메모리DB의 어제/오늘 합성 이벤트와 모의 native tool call로 재현했다. 동일한 오늘 요약 요청에서 모델 인자가 어제자정~내일자정이면2건, 오늘자정~내일자정이면1건이 실제 도구 결과로 다음 모델 요청에 전달된다. 두 경우 모두 done 완료되어 원문 대비 기간 확대를 차단하지 않음을 확인했다. 이는 취약 경로 재현이며 실제 사용자 실행의 모델 인자를 확보한 것은 아니다.
- 검증: `PYTHONPATH=. .venv/bin/python -m pytest /tmp/test_edge_vlm_today_diagnosis.py -q --tb=short` → **2 passed (0.29s)**. 첫 sandbox 내 실행은 정지하여 중단한 뒤 승인된 sandbox 밖에서 메모리 DB·MockTransport만 사용했다. 제품 코드/운영 데이터 변경 없음. git diff --check 통과. 전체 pytest/브라우저/실제 LLM/운영 로그·사용자 실제 출처 검증은 NOT RUN.
- 실제 원인 판단 시 UTC 전날15시가 KST 오늘자정인 표시와, 서버 수신 기준 오늘이나 촬영은 어제인 재전송 기록을 구분해야 한다. 실제 응답의 start_at/end_at·오프셋·received_at/capture_timestamp 없이 어느 경우인지 단정하지 않는다. 수정은 이번 진단에서 수행하지 않았다.

## 2026-11-02 — 동일 권한 관리자 추가 계정 (E-28)

- 사용자 명확화 및 구현 승인에 따라 코드 전에 E-28 설계/영향 시험을 기록했다. 관련 SRV-006, WEB-001/003, NFR-002/007. 기존 env 계정은 유지하고 SQLite admin_accounts에 추가 계정 username + 솔트/scrypt 해시만 저장한다. 새 의존성 없이 표준 라이브러리를 사용했다. 기존 미커밋 변경은 보존했다.
- admin_accounts.py는 생성/재설정/검증을 제공한다. username은 대소문자 구분 1~64자(앞뒤 공백·제어문자 금지), 비밀번호는 1~1024자다. scrypt N=16384/r=8/p=1, 솔트16바이트/해시32바이트를 사용한다. 중복 계정은 덮어쓰지 않으며 env 계정명 중복 등록은 거부하고 로그인도 env 자격증명을 우선한다. 미등록 계정은 동일 해시 비용을 사용하고 손상된 해시는 인증 실패로 처리한다.
- admin_accounts_cli.py의 create/reset-password는 getpass 확인 입력을 사용한다. 숨김 입력이 불가능하면 거부하며 원문 비밀번호를 명령 인자/DB/파일/로그/출력에 넣지 않는다. 운영자가 직접 정하도록 선택한 근거와 사용법은 E-28/README에 기록했다. 비밀번호 재설정은 다음 로그인에 반영되지만 기존 메모리 토큰은 서버 재시작까지 유효하다.
- main의 기존 POST /api/v1/auth/login은 현재 서버 DB를 auth.login에 전달한다. 기존 직접 호출/monkeypatch 테스트를 위해 DB 인자는 선택적이며 env 로그인 경로를 유지한다. 추가 계정은 기존 owner 판정을 그대로 사용하므로 감시/사진의 admin:{기존 ADMIN_USERNAME}, 즉시 SMS의 기존 관리자 이름, 알림 읽음을 공유한다. 기존 owner_id/데이터를 변경하거나 이동하지 않는다. REQUIRE_ADMIN_AUTH=false의 local-dev 의미도 유지한다. 계정별 승인 제약이나 계정 간 대화 공유 기능은 추가하지 않고 기존 토큰·대화·120초·고정 대상 검증을 유지했다.
- 스키마는 CREATE TABLE IF NOT EXISTS로 테이블만 추가했다. 기존 DB 재개방 후 장치 데이터 보존, 추가 계정의 기존 감시 조회·일시정지/공유 알림 읽음·합성 JPEG 열람·합성 SMS 이력 조회를 회귀로 확인했다. CLI/다른 DB 연결의 생성·재설정이 서버 재시작 없이 반영되고 기존 토큰이 유지되는 것도 검증했다. README/SRV-006에 확장과 운영 절차를 반영했다. 웹 자산은 수정하지 않았다.
- TDD: 신규 모듈이 없는 ImportError로 신규 시험이 실패하는 것을 먼저 확인했다. 신규15건은 솔트/원문 비저장/재개방, 오인증/미등록/한글, 중복/env 충돌/재설정, 계정명/비밀번호 유효성, 인증 해제, REST 공통 접근, CLI 확인 불일치/숨김 불가, 손상 해시/기존 DB additive 생성/토큰 폐기를 포함한다. 기존 시험 수정·삭제·skip은 없다.
- 최종 집중 `.venv/bin/python -m pytest server/tests/test_admin_accounts.py server/tests/test_monitor_jobs.py server/tests/test_monitor_alerts.py server/tests/test_photos.py server/tests/test_sms.py server/tests/test_agent_tools.py -q --tb=short` → **172 passed, 1 warning (12.11s)**. 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **759 passed, 1 warning (38.41s)**, 최종 전체 실행1회. 경고는 기존 Starlette/httpx deprecation이다. 첫 sandbox 내 신규 검사는 TestClient에서 정지해 중단했고 승인된 sandbox 밖에서 임시 DB/모의 서비스/합성 WS·JPEG/가상 SMS 원장만 사용해 완료했다. git diff --check 통과. 결과 기록만 갱신한 뒤 테스트는 반복하지 않는다.
- 적용: 이번 코드 배포에는 서버 재시작이 필요하다. 서버와 동일 DB/EDGE_VLM_ADMIN_USERNAME 설정으로 `.venv/bin/python -m server.app.admin_accounts_cli create --username operator`를 실행하고 숨김 비밀번호를 입력한다(운영 실행은 사용자가 수행). 기존 관리자 이름은 데이터 범위 기준이므로 추가 계정 이름으로 바꾸지 않는다. 운영 계정을 이번 작업에서 생성하지 않았다.
- **NOT RUN:** 운영 DB/실제 서버 재시작·배포, 실제 터미널 수동 입력 및 브라우저 로그인, 실제 Qwen/Android/SIM/SMS·외부 HTTPS/WSS/M5. node --check/브라우저 UI 검사는 이번 웹 자산 변경이 없어 NOT RUN. TestClient/CLI 입력 모의 검증과 실제 운영 인수를 구분한다.

## 2026-11-01 — AGENTS.md 검증·보완

- 기존 AGENTS.md 명세를 현재 코드와 대조해 검증했다: 브라우저 검사 플래그(`--monitor|--dashboard|--photos|--dark`), REST/WS 경로, `MONITOR_EVALUATOR_COLUMNS`, `CREATE TABLE IF NOT EXISTS` 스키마, `web/index.html` `?v=` 관례는 모두 확인했고 744 pytest·E-27 기준선은 PROGRESS/README 2026-11-01 기록과 일치했다(테스트 재실행 없음).
- 유일한 보완은 참조 문서 목록에 `docs/agent-tools.md`(도구 스키마)와 `docs/monitor-acceptance.md`(J7 결과·외부 인수)를 추가한 것이다. 그 외 내용은 수정하지 않았다. README·decisions.md 등 명시되지 않은 문서도 여전히 존재한다.
- 검사: `git diff --check` 통과. 제품 코드·운영 데이터 변경 없음. 전체 pytest/브라우저 NOT RUN(문서 변경만 있음).

## 2026-11-01 — Agent 자연어 해석·복합 도구 실행 개선 (E-27)

- 사용자가 점검 보고서의 개선을 승인했다. E-27 보완안과 영향 시험을 코드 전에 기록하고 WEB-003, SRV-004/006, NFR-002/007/011로 구현했다. 기존 미커밋 변경/이미지/브라우저 검사 파일·운영 데이터는 보존했다. WS/REST/DB 스키마·Android/VLM·일반 대화 보관 정책은 바꾸지 않았다.
- agent_language.py에 원문 전용 구조화 해석을 추가했다. 기존 검증이 거절한 관리/SMS 도구 요청, 미해석 확인 응답 및 개념 설명 판정에 요청당 최대1회 사용한다. 현재 사용자 원문/등록 장치/시각/확인 대기 종류만 입력하고 관찰/도구 결과/선택된 도구 인자는 전달하지 않는다. 기존 로컬 client·공유 슬롯·기한/입력 제한 안에서 처리하며 JSON/미등록 장치/값 불일치 시 기존 거절을 유지한다. 구조화한 작업/대상/기간·시각/주기/SMS 종류를 도구 인자와 대조하고, 명시한 작업을 다른 작업으로 변경할 수 없다.
- 명령 판정/기간/대상/부정 검사에서 인용 데이터를 분리했다. 문자/조건 인용을 구분하고 명시 문자 본문·단일 번호 보호를 유지한다. 국내 번호 공백 표기를 동일 번호로 정규화하고 '1번 폰' 별칭을 등록 장치에 대조한다. 새 프롬프트 agent_request.md를 runtime-config.json 및 기존 시작 검증/해시 로더의 다섯 번째 역할로 추가했다. 기존 JSON은 역할 생략 시 기본 경로를 사용한다.
- 현재 조회를 먼저 강제한 뒤 후속 SMS를 동시에 강제/금지하던 충돌을 해소했다. 첫 현재 조회/정확한 대상과 기존 VLM/도구 한도를 유지하며 후속 도구는 auto로 선택하고 각각 권한을 재검증한다. '지금부터 한 시간 뒤까지 감시'가 현재 화면 조회로 오인되는 충돌도 보완했다. 기존 단일 현재 조회 테스트2건의 후속 tool_choice 기대를 승인된 동작 변경에 맞춰 none→auto로 갱신했다. 테스트 삭제/skip은 없다.
- 자연스러운 '네, 진행해줘' 확인은 동일 대화/120초/고정 대상에서만 수행한다. 불명확한 답변은 계획을 보존·재질문하며 거절/다른 작업·범위 변경은 승인으로 쓰지 않는다. 설명형 질문은 원문 해석으로 사실 조회와 구분한다. 인증·소유권·실제 누락/다중 후보·본문 길이/한도/중복/unknown은 유지한다.
- TDD: 인용 본문의 요약/취소 오분류3건, 조건 인용을 문자로 강제1건, 현재 확인→SMS1건을 먼저 실패시켰다. 신규33건은 자연어 기간3·주기3·절대 종료/동작·SMS 표현·설명·번호/폰 표기·자연어 확인, 잘못된 JSON/미등록 장치/정규화 불일치/누락 기간·1회 제한, 고정 삭제의 새 대화/만료/범위·대상 변경·불명확 응답 재확인, 관찰의 취소 지시 차단을 포함한다. MockTransport는 해석 요청을 별도 meanings/interpretation_bodies로 기록하고 기존 native 응답 큐와 분리했다. 실제 모델을 호출하거나 운영 문자/Job을 변경하지 않았다.
- 최종 집중 `.venv/bin/python -m pytest server/tests/test_agent_language.py server/tests/test_agent.py server/tests/test_agent_monitor.py server/tests/test_agent_sms.py server/tests/test_agent_current_target.py server/tests/test_monitor_delete.py server/tests/test_monitor_sms.py server/tests/test_runtime_settings.py server/tests/test_runtime_integration.py -q --tb=short` → **303 passed, 1 warning (3.81s)**. 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **744 passed, 1 warning (37.96s)**. 경고는 기존 Starlette/httpx deprecation이다. 승인된 sandbox 밖에서 임시 DB·모의 LLM·합성 소켓·가상 번호만 사용했다.
- Chromium 기본 Agent1280/390 각54건(108), --monitor 각47건(94), failures=[]. 모바일 Agent 캡처를 직접 검토했다. node --check web/app.js, git diff --check 통과. 이번 턴에는 웹 자산 수정이 없으므로 캐시 버전 추가 변경은 없다. 통과 후 기록만 갱신하며 검사를 반복하지 않는다.
- 적용: 새 prompts/agent_request.md 및 runtime-config.json을 포함해 서버를 재시작한다(프롬프트는 시작 시 캐시). 기존 Job/문자 본문은 유지한다. **NOT RUN:** 실제 Qwen의 해석 정확성/추가 지연·복합 도구 선택, Android/SIM·실제 SMS/수신, 운영 배포/재시작·Job 등록, 외부 HTTPS/WSS/M5. 새33건은 모의 모델과 실제 서비스 경로 회귀이며 외부 인수 통과가 아니다.

## 2026-11-01 — Agent 전반 자연어 처리 제한 점검

- 사용자 요청은 다른 경로에서도 LLM을 너무 좁게 사용하는지 확인하는 것이다. TASKS/PROGRESS와 Agent 도구 선택·생성/변경·SMS·대기 확인·답변 처리, E-09/11/12/13/19/20/24~26을 검토했다. 제품 코드는 수정하지 않고 docs/agent-language-audit-2026-11-01.md에 사례/근거/개선 방향/유지할 검증을 정리했다.
- 가장 중요한 재현은 인용 SMS 본문의 '요약/취소'가 전체 명령 의도에 섞이는 것이다. '감시 취소 요청이 접수되었습니다.'라는 본문을 포함한 새 감시 등록 요청에서 단일 기존 Job의 required_change가 cancel_monitor_job으로 지정되고, 실제 서비스가 임시 Job을 취소했다. 운영 Job이나 실제 문자는 건드리지 않았다. '취소 안내'는 별도 부정 정규식 때문에 None으로 오인됐다.
- 현재 확인 후 SMS 요청에서는 합성 visual query가 완료된 뒤 Loop가 send_sms를 강제하면서 동시에 두 번째 tool call을 LLM_BAD_RESPONSE로 거절한다. 언어 표현만의 한계가 아닌 내부 실행 규칙 충돌이다. 이외 명시된 기간/주기의 자연어 표기, 종료/쉬게 해줘·1번 폰, 보내줄래/전해줘·번호 공백·조건 인용, '네 진행해줘' 확인 뒤 계획 소실, 개념 설명 덮어쓰기를 확인했다.
- 재현: `PYTHONPATH=/home/westadmin/project/edge-vlm .venv/bin/python -m pytest /tmp/test_edge_vlm_language_audit.py -q --tb=short` →21 passed,1 warning(0.39s). 이는 현재 제한/오동작을 재현하는 진단 assertion이며 정상 동작 수락 시험이 아니다. 승인된 sandbox 밖에서 메모리 DB·모의 LLM·합성 소켓·가상 번호만 사용했다. 보고서/작업 기록의 git diff --check 통과.
- 인증·소유권·실제 누락/다중 후보·삭제 확인/고정 대상·한도/중복/unknown 정책은 유지할 검증으로 분리했다. 일반 대화 이력 미전달·이전 turn 번호 재사용 제한은 기존 정책이며 별도 설계 대상이다. 기록 분석 기간/자유 텍스트 감시 판정에는 이미 LLM 경로가 있고 오늘/어제 전용 보조함수는 현재 호출되지 않아 차단 원인으로 세지 않았다.
- NOT RUN: 실제 Qwen/Android/SIM·운영 데이터·실제 SMS, 전체 pytest/브라우저(제품 변경 없는 진단). 기존 미커밋 변경은 보존했다. 새 동작 명세 채택/수정은 하지 않았으며 우선순위별 제안을 점검 보고서에 남겼다.

## 2026-11-01 — 조건부 SMS 자연어 본문 구성 지원 (E-26 보완)

- 사용자가 두 자연어 질의의 본문 해석을 LLM에 맡기도록 구현을 요청했다. E-26 보완안·영향 시험을 먼저 기록하고 기존 승인 범위 안에서 수정했다. 감시/기간 인식이나 SMS wire·DB 스키마·정책을 바꾸지 않았다. 기존 미커밋 작업과 운영 데이터는 보존했다.
- monitor_sms.validate_instruction의 인용 본문 필수 조건을 제거했다. 비인용 본문은 기존 Agent LLM이 의미를 보존해 작성하고, 생략된 본문은 사용자가 요청한 장치·감시 조건에 기반한 짧은 알림 문장으로 작성한다. 명시한 인용 본문은 정확히 보존하며 빈 인용을 모델 문장으로 대체하는 것도 차단한다. 번호/장치/조건부 지시·본문 길이/공백·액션 누락 검증은 유지했다. 의미 해석을 별도 정규식으로 구현하지 않았다.
- prompts/agent_system.md, Agent의 강제 create 호출 안내 및 도구 설명에 남아 있던 인용 필수/누락 시 질문 지시를 함께 수정했다. 본문은 등록 시 고정 저장하고 알림 때 다시 생성하지 않는다. 문자의 미래 조건 표현과 현재 관찰 사실을 구분하고, 관찰 자료가 발송 내용을 지시하지 않도록 안내한다. 인용 본문/번호/장치 조작과 부정·설명 요청은 기존대로 차단된다.
- TDD: 가상 번호로 바꾼 사용자 두 문장에서 직접 검증2건 및 모의 native Agent→실제 Job 저장2건이 모두 실패하는 것을 먼저 확인했다. 수정 후 신규17건에서 두 원문의 LLM 구성 본문→Job 저장→합성 periodic query 2회→웹 알림/동일 SMS 명령 전송을 확인했다. 번호/다중 번호/장치 변경·액션 누락·빈/초과 본문·SMS 미지시·부정/설명 요청9건과 빈/다른 인용 본문4건의 거절도 검증했다.
- 최종 집중 `.venv/bin/python -m pytest server/tests/test_monitor_sms.py server/tests/test_agent_monitor.py server/tests/test_agent_sms.py server/tests/test_sms.py -q --tb=short` → **161 passed, 1 warning (2.48s)**. 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **711 passed, 1 warning (36.65s)**. 경고는 기존 Starlette/httpx deprecation이다. 임시 DB·모의 LLM·합성 소켓만 사용했고 가상 번호 외 실제 SMS는 발송하지 않았다. git diff --check 통과. 통과 후 기록만 갱신하며 테스트를 반복하지 않는다.
- 적용: 서버 재시작 후 두 자연어 질의를 다시 제출한다(프롬프트는 시작 시 캐시). 기존 Job의 고정 본문은 바꾸지 않는다. 이번 수정에서 웹 자산/레이아웃 변경은 없다. **NOT RUN:** 실제 Qwen의 자연어 본문 작성·도구 선택, Android/SIM/실제 수신, 운영 서버 재시작·Job 등록, 브라우저 검사(웹 변경 없음), M5. 합성 native 테스트가 실제 모델/단말 인수 통과를 뜻하지 않는다.

## 2026-11-01 — 조건부 SMS 자연어 두 문장 실패 원인 확인

- 사용자 제공 두 문장의 번호를 가상 번호로 대체하고 intent/explicit_period/conditional_sms/validate_instruction을 직접 호출했다. 두 문장 모두 create/1800초/conditional_sms=True였고 SmsAction을 제공해도 MONITOR_CLARIFY(단일 번호·인용 본문 검증)로 거절됐다. 감시 의도·기간 해석 실패가 아니라 E-26에서 구현한 인용 본문 필수 조건의 한계다.
- 질의1은 '사람이 발견되었다는 문자'로 의미상 본문을 지정했지만 비인용 본문을 받지 못한다. 질의2는 문자 내용이 없고 감시 알림 내용으로 자동 작성하는 경로도 없다. 두 요청 모두 SMS 설정 없이 감시만 등록하는 부분 성공은 차단되어 있다. 코드/운영 데이터/실제 발송은 변경하지 않았다.
- 검증: 가상 번호·고정 후보 본문으로 순수 검증 함수 직접 실행 및 git diff --check. 전체 pytest/브라우저/실제 Qwen/당시 실제 도구 호출 로그/Android·SIM은 NOT RUN(읽기 전용 진단). 현재 지원 문법은 단일 인용 본문이며 자연어 비인용 본문·자동 작성은 미지원이다.

## 2026-11-01 — 감시 조건 충족 시 SMS 자동 액션 구현 (E-26)

- 사용자가 제안을 승인하고 연속 감지 횟수는 기존 설정, 문자 시점은 웹 감시 알림과 같게 지정했다. 실제 설정 경로는 config.json이 아니라 runtime-config.json의 monitoring.defaults.confirmations이며 env override와 기존 Job 저장값을 유지한다. SRV-004/005/006, WEB-003, NFR-002/007/008/011에 매핑했다.
- MonitorCreate/create_monitor_job에 선택적 sms_action을 추가하고 사용자 지시의 단일 번호·인용 본문·발송 장치를 검증한다. 기본 발송 장치는 감시 장치이며 '발송 장치: phone002'처럼 명시하면 별도로 고정한다. Agent가 문자 설정을 누락/변조하면 부분 등록하지 않으며 조건부 지시를 즉시 send_sms로 대체하지 않는다. 원래 '감지해서, 있으면 … 문자 보내'도 create로 분류하고 조건부 등록 native 호출을 지정한다. 등록 전 sms_v1 연결을 검증하며 기존 중복키 재시도는 오프라인이어도 저장 결과를 재사용한다.
- db.py의 additive sms_action_json 및 monitor_sms_actions를 추가했다. J3/J4의 동일 알림 COMMIT에서 유일 액션을 기록하고 별도 비동기 소비자가 기존 SmsService 원장/한도를 사용한다. 신규 브로커/서비스/의존성/WS 타입이나 Android/VLM 코드는 없다. 알림당 고정 키·영속 선점/요청ID, 중지/삭제/만료/세대 재검증, 알림+60초와 Job 종료 중 빠른 발송 기한, unknown 자동 재시도 금지·늦은 결과 대조를 구현했다. SMS 실패로 웹 알림을 롤백하지 않으며, 사람이 계속 있는 동안 반복 발송하지 않는다.
- 감시 목록에 고정 장치/마스킹 번호, 최근 감시 알림에 문자 처리 상태·안전한 코드·요청 ID를 표시하고 SMS 상태 변화도 소유자 SSE 갱신에 반영한다. 전체 번호/본문은 도구 결과·로그·SSE 신호로 반환하지 않는다. JS 캐시 버전은 20261101-monitor-sms다. 상단 알람/배너/소리 연결은 변경하지 않았다. 기존 미커밋 안내 이미지·index의 이미지 변경·agent_ui.js·미추적 디자인 파일은 보존했다.
- TDD: 신규 첫3건에서 원문 의도 None, SMS 없는 감시 부분 등록, 액션 모듈 부재를 먼저 확인했다. 초기 구현의 DB 잠금 재진입과 잘못된 패치 위치는 집중 시험 중 확인해 수정했다. 최종 신규40건에는 설정된 확인3/4회·모델 임의1회 차단/재시도 스냅샷, 원문/새 문장의 native 등록, 실제 FastAPI+합성 WS 보고→알림→SMS→결과, periodic query→동일 알림/액션, 원자 롤백, 소비 경합, 중지/취소/삭제/만료/세대·기한/오프라인/미지원/busy/한도/unknown, 재시작/늦은 결과, 구DB 보존을 포함했다. 실제 번호에는 발송하지 않았다.
- 최종 집중: `.venv/bin/python -m pytest server/tests/test_monitor_sms.py server/tests/test_monitor_jobs.py server/tests/test_monitor_events.py server/tests/test_monitor_periodic.py server/tests/test_monitor_alerts.py server/tests/test_agent_monitor.py server/tests/test_agent_sms.py server/tests/test_sms.py -q --tb=short` → **253 passed, 1 warning (14.48s)**. 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **694 passed, 1 warning (36.74s)**, 기존 Starlette/httpx deprecation이다. 샌드박스 TestClient/스레드 무출력 정지는 중단하고 승인된 sandbox 밖에서 임시 DB/모의 LLM/합성 소켓만으로 검증했다.
- Chromium `.venv/bin/python server/tests/agent_ui_browser.py --monitor` 및 `--monitor --dark` → 각각1280/390 각47건(총188), 기본 Agent1280/390 각54건(108), failures=[]. 문자 대기/unknown/늦은 sent의 SSE 상태 갱신·고정 설정/마스킹·요청ID와 기존 UI를 확인했다. `/tmp/edge-vlm-monitor-ui-focused-1280.png` 및390을 직접 검토했다. node --check web/app.js 및 browser/monitor_ui.js, py_compile, git diff --check 통과. 전체 통과 후 기록만 갱신하며 테스트를 반복하지 않는다.
- 적용: 서버 재시작(시작 시 DB additive 변경·프롬프트 로딩), 웹 새로고침, SMS 기능이 승인된 장치로 조건부 지시를 포함해 새 감시를 등록한다. 기존 감시/운영 데이터/실서버는 변경하지 않았다. **NOT RUN:** 실제 로컬 Qwen의 신규 액션 인자 생성, 외부 Android/SIM·실제 SMS/수신자 도착, 운영DB 적용/재시작·외부 HTTPS/WSS/M5. 등록 성공은 발송 성공이 아니며 sent도 수신/열람 보장이 아니다.

## 2026-11-01 — 감시 조건부 SMS 액션 확장 제안 (E-26)

- 사용자 요청에 따라 E-14~20/21/25 및 MonitorCreate/Agent 의도·판정/알림 COMMIT/SmsService의 중복키·unknown·한도 정책을 확인했다. 기존 sms_v1 재사용, 사용자 지시에서 고정한 액션, 기본 연속2회/300초·발생 잠금 보존, 알림별 유일 발송과 기한/재시작·상태 표시를 E-26에 제안했다.
- AGENTS.md의 명세 변경 전 제안+영향 시험 작성 후 사용자 확인 규칙에 따라 설계 확인 대기다. 제품 코드/운영 Job/실제 SMS 변경 없음. 기존 미커밋 변경은 보존했다. 검증: 내용 검토 및 git diff --check. Python/Chromium/실제 Qwen·Android/SIM/M5는 NOT RUN(제안 단계).

## 2026-11-01 — 감시 웹 알림 미표시 읽기 전용 진단

- 사용자가 감시 등록 후 웹 알림이 없다고 신고했다. WEB-001/003, E-18 관련으로 Agent 등록·평가기·웹 표시를 확인했다. 로컬 설정 DB를 SQLite mode=ro로 열고 원문/인증정보 없이 Job 정책·판정 집계·알림 시각/읽음 상태만 조회했다.
- phone001 최신 Job은 21:40:14 KST 생성, periodic_query/60초/1800초, confirmations=2/cooldown=300이다. false→true→true 판정 후 21:43:44 KST에 미확인 monitor_alerts 1건이 저장되어 있다. 이 로컬 DB 결과만으로 사용자 브라우저의 수신/표시 성공을 단정하지 않는다.
- web/app.js의 connectMonitor는 monitor_refresh 수신 시 감시 목록/최근 감시 알림만 갱신한다. 상단 알람 현황과 배너/소리는 pollTimeline의 warning/critical event 경로에만 연결되어 있어 감시 알림으로는 작동하지 않는다. 따라서 이전 대화의 포괄적인 웹 알림 보장은 부정확하며, 목록 표시와 능동 알람을 구분해야 한다.
- 재현 확인: SQLite 읽기 전용 집계 및 web/app.js의 renderMonitorAlerts/connectMonitor/pollTimeline 정적 검토. 제품 코드·운영 Job 변경 없음. Python/브라우저 테스트, 실제 운영 SSE/DOM 표시는 NOT RUN(읽기 전용 진단). 문서 변경은 git diff --check로 확인한다.

## 2026-11-01 — 알람 해제·상단 배너 확인 상태 새로고침 유지

- 사용자 신고: 알람 현황에서 ✕/모두 해제로 지우거나 상단 [확인]으로 배너를 닫아도 새로고침하면 같은 알람/배너가 다시 나타난다. 원인은 첫 로드 때 최근 50개 보고를 다시 훑어 warning/critical 이벤트를 무조건 `addAlert`/`raiseAlarm`하고, 해제 상태를 저장하지 않은 것이다.
- 수정: `edge_alert_dismissed`(패널 해제 키)와 `edge_alarm_banner_dismissed`(배너 확인 키)를 localStorage에 최대 500개까지 저장한다. `addAlert`/`raiseAlarm`은 해제된 키를 건너뛰고, ✕/모두 해제/[확인]이 각각 키를 기록한다. 모두 해제는 상단 배너도 함께 닫는다. 첫 로드의 배너는 무음으로 복원하고, 새로고침 시 최신 critical 하나만 판단한다. 새 message_id의 알람은 계속 표시된다.
- 검증: `node --check web/app.js`·`node --check server/tests/browser/dashboard_ui.js`, 집중 pytest 16 passed, 전체 654 passed(34.26s). Chromium dashboard 라이트/다크 각 5개 크기 45/45/41/42/42 → 각 215건, failures=[]. 신규 체크는 ✕/배너 확인/모두 해제 후 새로고침 유사 재수화에서 재표시되지 않고 새 알람은 표시되는지다. **NOT RUN:** 실제 운영 브라우저/서버.

## 2026-11-01 — 타임라인 헤더 “기록 삭제” 버튼

- 사용자 요청: 보고·이벤트 타임라인 옆에 “기록 삭제” 버튼. 기존 하단 “모든 기록 삭제”와 같은 typed-confirmation 삭제 흐름을 재사용하도록 `#timeline-delete-btn`을 `.timeline-head`에 추가하고, `openDeleteDialog()`로 두 진입점을 공유했다. 기존 `#delete-btn`/dialog/`DELETE /api/v1/messages` 동작과 문구는 유지했다.
- UI: 데스크톱/태블릿/모바일 그리드와 다크 테마에서 제목과 버튼이 한 줄에 들어가도록 `.timeline-head` flex/축소 방지/아웃라인 위험 색상을 추가했다. `styles.css`/`app.js` 캐시 버전을 `20261101-timeline-delete`로 갱신했다.
- 검증: `node --check web/app.js`·`node --check server/tests/browser/dashboard_ui.js`, 집중 pytest 16 passed, 전체 654 passed(34.54s). Chromium dashboard 라이트/다크 각 5개 크기 40/40/36/37/37 → 각 190건, failures=[]. 신규 체크는 버튼 클릭→공유 dialog 열림/입력 비움/확인 비활성이다. **NOT RUN:** 실제 운영 브라우저/운영 DB 삭제.

## 2026-11-01 — 감시목록 장치 지정 삭제 누락 수정 (E-24 보완)

- 사용자 신고: “감시목록에 있는 phone001 감시는 삭제해줘”라고 하면 삭제되지 않는다. 재현 결과 `intent`는 `delete`로 맞게 분류하고 `delete_monitor_jobs`도 강제 호출됐지만, `_delete()`가 삭제 범위를 `모든/만료` 단어에서만 정하고 장치만 지정된 요청은 `MONITOR_CLARIFY`로 거절했다. E-24의 “장치 명시 시 해당 장치” 범위가 장치 지정 목록 삭제에는 연결되지 않은 누락이다.
- 수정: 확인된 장치가 하나이고 범위 단어가 없으면 해당 장치의 `scope='all'` 목록 삭제로 제안한다. 다른 장치나 전체 범위로 확대하지 않고, 기존처럼 같은 인증·대화에서 120초 내 “네, 삭제해줘” 확인 후 고정 UUID 스냅샷만 삭제한다. 미리보기 문구에 `phone001의 모든 감시 N건`처럼 장치 ID를 표시한다.
- 추가 신고 확인: 사용자 화면 출력에서 `list_monitor_jobs` 뒤 `delete_monitor_jobs`가 반복되어 삭제 미리보기만 두 번 만들고 `AGENT_TIMEOUT`으로 끝난 것을 확인했다. 모의 LLM으로 같은 반복 호출을 재현했다. `delete_monitor_jobs` 결과(미리보기·빈 목록·삭제·오류)는 서버가 즉시 결정적 답변으로 종료하고 같은 요청에서 추가 LLM/도구 호출을 하지 않도록 고쳤다. 확인 답변은 별도 턴에서만 적용한다.
- 검증: 신규 3건 — 장치 지정 미리보기→확인→실제 삭제, native Agent 두 턴(미리보기 문구/무변경→확인 후 삭제), list→delete→delete 반복 응답에서도 두 번째 LLM 호출 뒤 미리보기로 종료(추가 호출 없음). 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **654 passed, 1 warning**(34.08s, 기존 Starlette/httpx deprecation). 기존 전체/만료 삭제·취소·부정·소유권/스냅샷 회귀 유지. **NOT RUN:** 실제 Qwen의 삭제 도구 선택·운영 DB 삭제·웹 목록 갱신. 적용에는 서버 재시작이 필요하다.

## 2026-11-01 — Agent “말귀” 의도·SMS 실패 복구·현재 확인 보완 (E-25)

- 사용자가 Agent Loop/tool 호출 점검과 “말귀를 알아듣게” 수정을 요청했다. 기존 614건은 성공 경로만 검증해 아래 실패를 잡지 못했다. 모의 LLM으로 5개를 재현했다: ① “감시가 뭐야?”의 모델 설명이 “실제 감시 조회가 수행되지 않았습니다”로 덮어써짐, ② “감시 시작해줘”가 read로 분류돼 create_monitor_job이 “등록 지시가 없습니다”로 거절됨, ③ “감시 알림과 현재 상황 알려줘”의 get_devices 답변이 감시 오류로 덮어써짐, ④ SMS 수신번호 오류 시 send_sms가 6회 강제돼 SMS 0건·AGENT_LIMIT, ⑤ device_id 누락 시 설명과 달리 스키마 필수라 같은 한도 실패. 추가로 “1번 현장 현재 확인해줘/상황 어때/사람 있어?” 등이 현재 확인 강제에서 빠지고, “전송해줘”만 있는 명시 번호가 SMS 의도에서 빠지는 것을 확인했다.
- E-25를 먼저 기록하고 TDD로 신규 회귀를 작성했다. 감시 intent는 시작/걸어/설정/감시해줘=create, 다시 시작=resume, 그만/멈춰=pause, 해제/취소=cancel로 확장하되 시작한/설정된/걸어둔 과거 표현과 “할 수 있어?” 가능성 질문은 제외했다. 감시 read는 실제 감시 결과가 있거나 쓰기 결과가 있으면 서버 영수증을 쓰고, 결과 없이 다른 조회 근거가 있으면 조회 출처 답변을 유지한다. 감시 개념/방법처럼 사실 조회가 없는 설명형 질문만 모델 설명을 허용해, 근거 없는 사실 답변 차단은 유지했다.
- SMS는 send_sms.device_id를 선택 인자로 바꾸고 생략 시 서버 resolve 결과를 주입한다. send_sms 강제는 요청당 첫 시도 1회로 제한해 실패 후 모델이 수신번호를 되묻거나 오류를 설명하게 했고, 실패는 AGENT_LIMIT 대신 SMS_NOT_EXECUTED+실제 사유로 끝난다. 명시 수신번호+발송 동사면 “문자/SMS” 단어가 없어도 즉시 발송 의도로 인정하며 조건부/예약/부정은 계속 차단한다. SMS와 다른 조회가 함께 있으면 SMS 원장 영수증과 조회 근거를 모두 표시한다.
- 현재 확인은 현재/지금/실시간+상황·상태·사람·확인·어때·있어와 “1번 현장 봐줘/확인해줘”를 포함하고, 어제/지난/기록/동안·부정·다중 비교/차이는 제외한다. 이름이 있으면 번호 관례보다 우선하며 여러 후보는 추측하지 않는다. prompts/agent_system.md도 새 해석과 SMS 장치 생략을 반영했다.
- 검증: 집중 `.venv/bin/python -m pytest server/tests/test_agent_monitor.py server/tests/test_agent_current_target.py server/tests/test_agent_sms.py -q --tb=short` →113 passed. 최종 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` →**651 passed, 1 warning**(34.39s, 기존 Starlette/httpx deprecation). 신규37건은 감시 의도/실제 변경, 개념·혼합 답변, 시작 상세 누락, 현재 확인 7종+기존 부정/이력/비교, SMS 생략/실패 1회/번호만 발송/혼합 답변을 포함한다. WS/DB/REST/Android 계약은 변경하지 않았다. **NOT RUN:** 실제 Qwen의 새 의도 선택·운영 SMS/감시 변경·실단말/브라우저. 적용에는 서버/프롬프트 재시작이 필요하다.

## 2026-11-01 — AGENTS.md를 현재 저장소 기준으로 정리

- 오래된 기준(110 tests, 2026-10-29)과 결정 문서와 중복되던 E-20/E-23/E-24 요약을 제거하고, 소스 오브 트루스·레이아웃·명령·변경 영향별 검증·설정 함정·wire 계약·보안·인수인계 흐름으로 재구성했다.
- 코드/설정에서 확인한 내용을 반영했다: Chromium CDP 브라우저 검사와 `--monitor/--dashboard/--photos/--dark`, opt-in live 스크립트와 getpass 키 입력, `web/index.html`의 `?v=` 캐시 갱신, `db.py`의 additive 컬럼 맵, runtime-config/프롬프트 시작 검증, 테스트의 `importlib.reload(main)` 패턴, 614 tests 기준.
- 검증: `git diff --check` 통과. `.venv/bin/python -m pytest server/tests/ -q` → 614 passed, 1 warning(33.40s, 기존 Starlette/httpx deprecation). 코드·설정·DB·UI는 변경하지 않았다.

## 2026-10-31 — “그래, 지워” 삭제 확인 누락 수정 (E-24)

- 사용자가 “만료된 감시 목록 지워줘” 후 “그래, 지워”를 입력해도 완료되지 않는다고 신고했다. TASKS/PROGRESS, MonitorTools의 pending_delete/확인정규식·native강제선택과 기존 회귀를 읽었다. 관련 SRV-004/006, WEB-003, NFR-002/007. 확인 접두어에 그래가 빠져 이 입력의kind가None으로 남고 저장된 확인 대상을 사용하지 못하는 실패를 재현했다. 신규 자연동의6건과 정확한 두 턴 native1건이 수정 전 모두 실패했다.
- 삭제 확인 접두어에 그래/그래요/응/좋아요만 추가했다. 쉼표/공백 뒤 지워·삭제해줘와 기존 단독 긍정도 같은 고정 대상에 적용한다. 새 대화·확인 없는 요청으로 삭제할 수 없고, 기존 같은 인증/대화·120초·스냅샷·권한/최종상태 규칙은 유지한다. 부정/취소 동의4건과 범위 변경1건을 보완해 “그래, 모든 감시를 지워”는 만료목록 확인의 실행이 아닌 새 전체 미리보기만 반환하는 것을 확인했다. 운영데이터·UI제품코드/DB/WS는 변경하지 않았다.
- 집중 `.venv/bin/python -m pytest server/tests/test_monitor_delete.py server/tests/test_agent_monitor.py server/tests/test_agent.py -q --tb=short` →103 passed,1 warning(1.30s). 최종 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` →**614 passed,1 warning(34.59s)**, 기존 Starlette/httpx deprecation이다. 기존602건에 신규12건을 추가했다. SDK MockTransport로 실제 삭제질의→같은conversation의그래지워→native삭제→DB표식을 검증했고 활성Job 보존과 확인 없는 새 대화 차단을 확인했다.
- Chromium `.venv/bin/python server/tests/agent_ui_browser.py` →1280/390 각각54건(108), failures=[]. 삭제 후속 입력을 “그래, 지워”로 바꿔 기존 완료 영수증·목록 갱신과 나머지Agent 흐름을 유지했다. testJS문법·py_compile·git diff --check 통과. 테스트는 승인된sandbox밖 합성API/임시DB·모의LLM이며 실운영 삭제/실제Qwen/서버 재시작은 NOT RUN. README/운영가이드/결정에 동의 표현을 반영했다. 적용 시 서버를 재시작하고 첫 삭제 요청부터 다시 시작해야 한다(재시작 시 이전 확인은 복원하지 않음).

## 2026-10-31 — “모든/만료된 감시 목록을 지워” 실제 목록 제거 (E-24)

- 두 원문이 intent=read였고 실제 삭제 도구가 없음을 신규4검사의 실패로 확인했다. TASKS/PROGRESS, MonitorService/AgentRegistry·대화확인·평가기/주기실행·프런트 목록갱신을 읽고 E-24에 요청/안전한 목록 제거 방식·영향 시험을 먼저 기록했다. 관련 SRV-004/005/006, WEB-003, NFR-002/007/008/011. 이번 구현은 목록 제거이며 운영Job을 직접 지우거나 WS/Android 계약을 변경하지 않았다.
- Agent에 delete_monitor_jobs(빈 인자)를 등록하고 지워/삭제를 취소·조회와 분리했다. 서버가 사용자 요청의 전체/만료·선택장치 범위를 확인해 최대1000건 UUID스냅샷/종료건수를 만들고, 같은 인증·대화의120초 내 확인만 적용한다. 새로 추가/만료된 항목은 확장하지 않는다. 모델 범위인자/거절·취소확인·새 대화·확인만료는 삭제할 수 없다. 조회 후 끝내지 못하도록 native tool_choice를 유지하며, preview와 실제deleted의 operation/count/stopped_count를 구분한다. 모델의 성공 문구만으로 완료하지 않는다.
- monitor_jobs.deleted_at additive migration과 서비스의 원자적 delete_many를 추가했다. 활성/일시정지는cancelled, next_run_at=null, evaluation_generation 증가로 실행/늦은판정을 막는다. 종결 상태는 그대로 보존하고 목록/상세/상태변경에서 제외한다. 내부 Job/등록 중복키·기존 알림/보고/질의/평가는 유지한다. 삭제된 키 생성 재시도는409로 차단해 재생성되지 않는다. 직접 삭제 REST 경로는 추가하지 않았다. Agent 완료 영수증으로 웹 목록을 자동 갱신하며 프롬프트/운영 가이드/요구사항/AGENTS/README도 맞췄다. JS캐시는job-delete다.
- 신규 `.venv/bin/python -m pytest server/tests/test_monitor_delete.py -q --tb=short` 첫 보완 단계25건 통과(0.40s); 초기에 테스트 데이터의 필수mode 누락2건은 시험준비 오류로 수정했다. 최종 집중 `.venv/bin/python -m pytest server/tests/test_monitor_delete.py server/tests/test_agent_monitor.py server/tests/test_monitor_jobs.py server/tests/test_monitor_periodic.py server/tests/test_monitor_events.py server/tests/test_agent.py -q --tb=short` →192 passed,1 warning(8.53s). 최종 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` →**602 passed,1 warning(34.15s)**, 기존 Starlette/httpx deprecation이다. E-24 신규26건: 원문/native 실제 실행, 확인 전 보존/부정·새대화·시간, 소유권/대상/1000건·원자성, 반복/삭제키, 기존DB/재시작, 이력보존·늦은평가/주기실행 중단을 포함한다.
- Chromium `.venv/bin/python server/tests/agent_ui_browser.py` →1280/390 각각54건(108), failures=[]. 삭제 확인 전 목록 유지·확인대기 출처, 실제deleted 영수증/목록갱신 및 기존Agent 흐름을 확인했다. 임시DB/합성자료·모의SDK와 승인된sandbox밖 Chromium/합성API를 사용했다. JS구문(app/agent_ui)·py_compile·git diff --check 통과. 전체 통과 후 기록만 변경했으며 검사를 불필요하게 반복하지 않았다. **NOT RUN:** 실제Qwen의 신규도구 선택/실운영 목록 삭제·운영DB 마이그레이션/서버 재시작·Android/M5. 적용은 서버/프롬프트 재시작·웹 새로고침 후 원문 질의→건수 확인→“네, 삭제해줘” 순서다. 사용자의 기존 변경과 운영 자료는 보존했다.

## 2026-10-31 — 감시 취소 버튼을 상단으로 이동·긴 Job ID 접기

- 사용자가 Job UUID 입력이 어렵고 취소 버튼도 없다고 신고했다. TASKS/PROGRESS, 감시 렌더링/제한 높이·API상태전이·Agent 대상 해석 및 기존 시험을 확인했다. 관련 WEB-001/003, NFR-008, E-18/19. 로컬DB는mode=ro로 상태/시각/장치만 조회했고 expired1건(phone001,12:30~13:00KST)이라 변경 버튼이 없는 것이 정상인 상태였다. 실제 배포화면은 직접 접속하지 않았으며 운영Job을 취소/삭제하지 않았다.
- 별도로 기존 Chromium에 가시성 검사를 추가해 실행 Job의 취소 버튼이 목록clip 밖으로 밀려 내부 스크롤 없이는 보이지 않는 실패와 ID접기 부재를 재현했다. web/app.js/styles.css에서 일시정지/재개/감시취소를 카드 상단에 배치하고 장치명은 필요시말줄임/전체title, 긴UUID는 Job ID details로 접었다. 기존 취소 확인/서버성공 후 반영/중복 클릭·권한 처리는 재사용한다. 만료/취소는 변경 버튼 대신 종료 안내를 표시한다. “실행 중 감시”라는 전체 목록 제목을 “감시 목록”으로 바꾸고 ID 없는 버튼 관리 안내를 추가했다. 캐시job-actions.
- 기존 Agent는 변경 가능한 대상이1개일 때 “1번 현장 감시를 취소해 줘”, 동일 대화에서 “방금 등록한 감시를 취소해 줘”로 긴ID 없이 처리한다. 여러 대상은 임의선택하지 않으며 웹 개별버튼으로 관리할 수 있다. Backend/도구 스키마/상태전이/인증·DB/WS·삭제 정책은 변경하지 않았다. 영구삭제나 만료Job 취소 기능은 추가하지 않았다.
- 검증: `.venv/bin/python server/tests/agent_ui_browser.py --monitor` →1280/390 각각42건(84), failures=[]. 새 가시성/ID접기 및 확인창 거절 시POST없음, 기존 일시정지/재개/취소/종결·실패/필터/페이징·SSE/읽음·로그아웃/다른 기능을 포함한다. `/tmp/edge-vlm-monitor-ui-focused-1280.png`·390을 직접 확인해 상단 취소 버튼을 검토했다. `.venv/bin/python -m pytest server/tests/test_monitor_jobs.py server/tests/test_agent_monitor.py server/tests/test_m2_web.py -q --tb=short` →97 passed,1 warning(3.79s), 기존 Starlette/httpx deprecation이다. JS문법(app/monitor_ui)·git diff --check 통과. 모든 실행은 승인된sandbox밖 합성 API/SSE/임시DB·모의LLM이다. 전체Python/실제Qwen·Android·운영브라우저는 NOT RUN(UI 변경에 따른 집중 검증). 웹 새로고침 필요.

## 2026-10-31 — 사진을 상세 팝업에서 분리해 큰 이미지 창으로 표시

- 사용자 요청은 장치 상세 안의 작은 사진을 별도 큰 창에서 보는 것이다. TASKS/PROGRESS와 기존 팝업·사진 수명/브라우저 검증을 읽었다. 관련 WEB-001/002, NFR-008, E-23 UI이며 backend/DB/WS·이미지 한도·인증/권한/보존 정책은 유지했다.
- web/index.html에 이미지와 닫기 버튼만 있는 전용photo-dialog를 추가했다. 사진을 받으면 기존 상세 위로 이 창을 열며, 장치 상태/촬영시각·보존 안내는 뒤쪽 상세에 남긴다. CSS는 화면 가장자리12px를 제외한 전체 크기, object-fit:contain으로 종횡비 유지·잘림 없는 확대를 적용했다. 모바일dvh/가로모드에도 대응한다. 캐시 버전은photo-large다.
- web/app.js는 고정 이미지 요소를 재사용하고 대형창 닫기/ESC에서 즉시object URL을 회수한다. 상세 닫기/다른 상세/로그아웃/단절/만료/오류에서도 대형창을 닫고 사진을 지운다. 닫으면 기존 상세로 돌아와 새 사진을 요청할 수 있다. 별도 새 탭이나 브라우저팝업 허용 설정은 필요하지 않다.
- TDD: 수정 전 Chromium에서 별도창/화면크기 검사 실패와 새 닫기버튼 부재를 확인했다. 첫 구현에서는 nativeclose의 지연 이벤트 전에 URL회수를 확인하는 검사가 실패했고, 닫기버튼/ESC가 동기적으로 정리하도록 보완했다. 최종 `.venv/bin/python server/tests/agent_ui_browser.py --photos` →1280/390 각각23건(46), failures=[]. 별도창/넓은표시/비율유지 방식·닫기복귀/재요청/ESC/만료 및 기존 오류·늦은응답/상세전환/단절/인증만료를 포함한다. `/tmp/edge-vlm-photo-ui-1280.png`·390을 직접 검토해 이미지 전용 큰 창을 확인했다.
- 관련 `.venv/bin/python -m pytest server/tests/test_photos.py server/tests/test_m2_web.py -q --tb=short` →52 passed,1 warning(3.28s), 기존 Starlette/httpx deprecation이다. node --check web/app.js 및 photo_ui.js, git diff --check 통과. 승인된sandbox밖 Chromium/합성API·JPEG 및 임시DB를 사용했다. 전체Python/실Android/운영브라우저는 NOT RUN(UI 변경에 따른 집중 검증). 적용에는 웹 새로고침이 필요하다.

## 2026-10-31 — 사진 오류를 단일 원인으로 구분하고 일반 실패 덮어쓰기 방지 (E-23)

- 사용자가 여러 원인을 묶은 오류 대신 명확한 원인을 요청했다. TASKS/PROGRESS, JPEG 검증·HTTP/WS 오류·웹 표시를 확인하고 E-23에 원인별 코드 확장/영향 시험을 기록했다. 관련 SRV-002/003/004/005/006, WEB-002, NFR-002/007. 계약을1.0.1로 갱신했으며 기존photo_v1/envelope/한도/권한/재시도·최종상태 불변은 유지한다.
- PHOTO_RESOLUTION_EXCEEDED/PHOTO_METADATA_FORBIDDEN/PHOTO_TRAILING_DATA/PHOTO_EMPTY_IMAGE 등으로 해상도·메타데이터·JPEG종료 후 데이터·빈파일을 구분하고 PHOTO_INVALID_IMAGE는 JPEG손상 전용으로 좁혔다. Content-Type과 실제형식, Content-Length 누락/형식/실체불일치, 촬영시각·해시헤더 형식, 실제해시 불일치, 본문15초대기와 요청60초만료도 분리했다. 원인을 나열하지 않고 처음 검증에서 확인된 한 가지 코드/안전문구만 반환한다.
- photo_requests.upload_error_code를 additive migration으로 추가했다. 인증/장치/발행연결을 검증한 PUT 거절 코드만 저장하고, 단말이 나중에 PHOTO_UPLOAD_FAILED로 일반 보고하면 저장된 원인을 최종오류로 사용한다. 잘못된 인증/다른요청의 실패는 진단을 덮지 못하고, 유효한 재업로드 성공 시 진단을 지운다. PUT 거절만으로 요청을 종료하지 않는다. 원문 헤더/사진/단말오류문구를 저장·노출하지 않는다. 서버에 도달하지 않은 실패는 상세원인 미전달이라고 표시하며, 과거 오류는 소급 추정하지 않는다. 기존 웹이 서버message를 그대로 안전 표시하므로 제품JS/CSS 변경은 없다.
- TDD: 신규6검사에서 기존 통합코드/일반실패 때문에5건 실패·손상1건 통과를 먼저 확인했다. 이후 집중 `.venv/bin/python -m pytest server/tests/test_photos.py server/tests/test_m1_protocol.py server/tests/test_payload_diagnostics.py -q --tb=short` →87 passed,1 warning(13.04s). 최초 사진집중44건 통과도 확인했다. 최종 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` →**576 passed,1 warning(33.96s)**. 추가11건을 포함하며 기존 Starlette/httpx deprecation이다. 구체적원인→구형단말 일반실패→조회, 실패뒤성공/진단초기화/늦은결과, 새 WS코드/안전문구/재열기, 기존테이블·오류 보존 마이그레이션, 본문시간초과 및 증거 없는 실패의 추측 금지를 검증했다.
- Chromium `.venv/bin/python server/tests/agent_ui_browser.py --photos` →1280/390 각각18건(총36), failures=[]다. 해상도/메타데이터 각각 한 문구·사진숨김·재요청허용을 추가하고 기존사진 흐름16개를 유지했다. JS구문·py_compile·문서JSON9개/envelope4개/링크·git diff --check 통과. 모든시험은 승인된sandbox밖의 임시DB/합성JPEG/모의API·WS다. 실Android/실사진/운영DB 마이그레이션·서버재시작 및 과거오류의 실제원인 판별은 NOT RUN. 적용은 서버재시작 후 새 사진 요청으로 확인해야 한다. Android는 가능한 한 원래 HTTP error_code를 반환하도록 공유 스펙에 명시했으며 외부 Android 코드는 변경하지 않았다.

## 2026-10-31 — 사진 요청 오류·이미지 크기 관련성 진단 (E-23)

- 사용자가 웹 사진 요청 오류가 이미지 크기 때문인지 질문했다. TASKS/PROGRESS, PhotoService의 크기/형식/해상도·메타데이터 검사와 오류 매핑을 확인했다. 관련 SRV-003/004/006, WEB-002. 로컬 설정 DB는 SQLite mode=ro로만 읽고 최근 요청의 시각/상태/오류/바이트수·치수만 확인했다. 이미지/토큰/요청 원문은 읽거나 출력하지 않았다.
- 최근5건은 PHOTO_UPLOAD_FAILED4건, PHOTO_SHARING_DISABLED1건이다. 최신 생성18:19:14 KST(09:19:14 UTC)는failed/PHOTO_UPLOAD_FAILED, byte_length/width/height는null이다. 서버는 검증 성공 시에만 사진 메타데이터를 저장하고 단말의 업로드실패 결과는 원래HTTP 응답을 포함하지 않으므로 이 기록만으로 크기/포맷/인증/연결 중 어느 원인인지 확정할 수 없다. 실행환경에서 uvicorn프로세스/저장된로그를 확인하지 못했으며 배포서버 상태를 추정하지 않았다.
- 제한은 파일2MiB(2097152bytes)/긴변1280px/JPEG다. 바이트초과는HTTP413/PHOTO_TOO_LARGE, 해상도초과·손상·EXIF/XMP/IPTC/COM 등 금지메타데이터는HTTP422/PHOTO_INVALID_IMAGE다. 사용자에게 웹 문구 또는 Android PUT의HTTP상태/응답error_code를 요청했다. 실제 크기·사진·네트워크 재현은 NOT RUN이며 한도 완화나 코드/운영 데이터 변경을 하지 않았다.
- 검증: 내용 및 git diff --check 통과. Python/브라우저 테스트는 NOT RUN(읽기 전용 진단·기록만 변경). 외부 사진/M5 인수는 미완료 유지.

## 2026-10-31 — 현장 사진 보기 서버·웹 구현 (E-23)

- 사용자가 draft.2 계획 후 구현을 지시해 E-23을 채택했다. AGENTS/TASKS/PROGRESS, WS/SMS·인증/연결·DB/팝업/기존 브라우저 검증을 읽고 SRV-001/003/004/005/006, WEB-001/002, AND-001/003 및 NFR-001/002/007/008에 매핑했다. 기존 규범/AGENTS의 이미지 금지에 photo_v1 요청 한정 HTTPS JPEG/임시 보존·device token PUT 인증 예외를 연결했다. Android/Agent/감시 자동 촬영/운영 데이터는 변경하지 않았다.
- 서버: photo_requests additive 테이블과 PhotoService를 추가했다. 양방향 photo_v1 협상, 사진 생성202/상태/요청자별JPEG GET, WS photo_capture/수락ACK/photo_result, 장치토큰·발행연결·요청/기한에 묶인 raw PUT을 구현했다. 공유 체크박스는 서버로 통지/캐시하지 않으며 OFF 응답은 해당 요청만 실패시킨다. WS 성공만으로 완료하지 않고 검증된 HTTP 저장이 기준이다. 응답 유실의 동일JPEG 재PUT은200/duplicate, 다른 사진은409이며 완료/실패는 불변이다.
- JPEG는 Pillow13으로 실제 디코딩하고 마커/실체/2MiB·1280px/EXIF·XMP·IPTC·COM/다중사진·해시를 검사한다. [Pillow 공식 Image 문서](https://pillow.readthedocs.io/en/stable/reference/Image.html)와 설치 문서를 확인했다. 의존성1개만 requirements에 추가하고 .venv에 Pillow13.0.0을 설치했다. 사진은 `<DB파일명>.photos/`(0700/0600)에 저장하며 gitignore/백업 제외다. 임시파일→검증→최종파일→COMMIT, 실패 시 삭제/재시도, 완료5분TTL·단절/교체/시작복구 삭제, 메타24시간/장치1·전체4진행/64보존예약·128MiB를 적용했다. 삭제 실패 시 조회를 차단하고 신규 저장을503으로 막아 잔류 파일 증가를 방지한다. 파일I/O/디코딩은 threadpool이다.
- 웹: 장치 상세에 현장 사진 보기 버튼과 로딩·촬영시각·사진·보존기한·오류를 표시한다. 미지원/오프라인만 사전 차단하고 OFF 거절 뒤 재요청을 허용한다. 관리자Bearer fetch→Blob URL, 1초폴링, 요청키, 기한·닫기/상세전환/로그아웃/단절의 중지·URL회수, 늦은 응답 방어를 적용했다. CSS/JS 캐시는photo1. 공유OFF는 완료 사진을 소급 회수하지 않으며 기존5분TTL을 유지한다.
- TDD: 최초 사진경로404/협상필드누락으로2건 실패 후 구현했다. 최종 `.venv/bin/python -m pytest server/tests/test_photos.py -q --tb=short` →34 passed,1 warning(2.40s). 정상raw PUT/GET, 거절 뒤 새 요청, 악성메타/치수·형식·길이·해시, 인증/타소유자/타장치/옛연결, 중복·응답유실/WS성공만거절, ACK/전체/느린body기한, 진행 중OFF 경합, DB/파일/삭제 실패, 장치간4진행/저장예약·TTL/24시간/시작복구를 포함한다. 이전 관련 사진/SMS/WS/장치조회 집중84건도 통과(13.12s). 최종 `.venv/bin/python -m pytest server/tests/ -q --tb=short` →**565 passed,1 warning(32.75s)**. 기존 Starlette/httpx deprecation이다.
- Chromium `.venv/bin/python server/tests/agent_ui_browser.py --photos` →1280/390 각각16건(32), 기본Agent 각52건(104), --monitor 각39건(78), --dashboard1366/1920/1024/768/390에서39/39/35/36/36건(185), 합계399건 통과. 사진 닫기/늦은 생성·콘텐츠/재요청/인증만료/단절·미지원/실제JPEG 디코딩·모바일 폭을 검사하고 `/tmp/edge-vlm-photo-ui-1280.png` 및390 캡처를 직접 검토했다. 최초dashboard는 기존 “상세에img없음” 검사2건 실패: 새 정상photo-image는 허용하면서 원문이 주입한img/onerror 및window.unsafe를 계속 검사하도록 수정해5개 크기를 재검증했다. 테스트 삭제/skip 없다. JS문법·py_compile·문서JSON9개/envelope4개/링크·git diff --check 통과.
- 환경: sandbox TestClient는 무출력 정지, pip는DNS제한으로 실패해 동일 집중/전체/Chromium 및 .venv 설치를 승인된 sandbox 밖에서 실행했다. 운영DB·실기기·실제LLM은 사용하지 않았다. **NOT RUN:** 실제Android/카메라/모바일망·화면OFF·외부HTTPS/WSS/프록시·트래픽 캡처, 운영DB 적용/실서버 재시작·5분 운영 실측. 서버배포/재시작·photo_v1 단말 재접속·웹 새로고침 필요. 외부PHOTO-P-15/M5 미완료를 유지한다. README/공유계약/결정/요구사항/계획에 기능·운영절차·예외를 반영했다. 기존 사용자 변경은 보존했다.

## 2026-10-31 — 현장 사진 권한을 단말 내부·요청 시 검사로 수정 (E-23)

- 사용자가 체크박스ON/OFF를 서버에 통지하지 않고 사진 요청 시OFF 거절하도록 지시했다. 공유용 초안을1.0.0-draft.2로 수정하고 상태 통지/권한revision/상태ACK/업로드 권한헤더를 제거했다. hello/status에는 권한을 넣지 않고 photo_v1 기능 지원만 협상한다.
- 요청 시OFF는5초 내 photo_result(error)/PHOTO_SHARING_DISABLED, ON이면ACK→촬영/업로드다. 서버는 해당 요청 실패만 기록하고 이전 결과를 현재 권한으로 캐시하지 않는다. 웹 사전권한 차단을 제거해 OFF거절 후ON 재요청이 가능하도록 했다. 진행 중OFF는 로컬 취소와 해당 요청 오류로 처리하며, 완료 사진은 로컬OFF만으로 회수하지 않고 기존5분TTL을 따른다. 관련 SRV-001/003/004/005/006, WEB-001/002, NFR-001/002/007/008. E-23/TASKS와시퀀스/인수 기준도 맞췄다. 앞의 최초 초안 진행 기록은 당시 설계 이력이다.
- 검증: `.venv/bin/python /tmp/edge-vlm-photo-doc-check.py` 문서JSON/envelope·로컬링크·인수ID 검사, 권한통지/권한헤더/서버권한캐시 잔존 검토 및 git diff --check 통과. 제품 코드/기존 규범/Android/운영 데이터 변경 없음. 애플리케이션Python/브라우저/실기기·사진전송은 NOT RUN(문서 수정). 구현 채택/외부 M5 인수 대기 유지.

## 2026-10-31 — Android 공유용 현장 사진 프로토콜 초안 (E-23)

- 사용자 요청은 장치 상세의 현장 사진 보기 버튼과 단말 공유 체크박스를 위한 프로토콜 설계다. AGENTS/TASKS/PROGRESS, 기존WS/SMS 계약·요구사항/구현 계획의 이미지 금지·협상/인증 구현을 확인했다. 관련 SRV-001/003/004/005/006, WEB-001/002 및 NFR-001/002/007/008 확장이다.
- docs/edge_vlm_photo_protocol_v1.0.md에 photo_v1, 공유 상태/revision/반영ACK, 촬영명령/수락ACK/결과 전체JSON, 요청별HTTPS PUT raw JPEG와 관리자 생성/조회/사진GET, 권한철회·동일JPEG재PUT·만료/단절/재시작·자원한도·보존/삭제·PHOTO-P-01~15를 작성했다. HTTP 검증·저장이 완료 기준이며 WS성공만으로 완료하지 않는다. base64/multipart/WS이미지는 사용하지 않는 제안이다.
- E-23에 기존 텍스트 전용/이미지 금지 및 장치WS전용/토큰 사용 규칙의 예외와 영향 시험을 기록했다. 2MiB/1280px/60초/5분 등은 제안값이며 구현 채택 대기다. 기존 규범/제품 코드/Android/운영 데이터는 수정하지 않았다. 서버의 기존FastAPI에 신규PUT 경로가 필요하며 현재 업로드 지원이 있다는 뜻이 아니다.
- 검증: `.venv/bin/python /tmp/edge-vlm-photo-doc-check.py`로 JSON11개/envelope6개 UUID·시간·필드, 로컬Markdown 링크와 인수ID15개 검사 통과. 초기 링크 검사에서 기존PROGRESS의 일반 괄호 문장을 링크로 오인해 실패했으며 Markdown 파일 링크만 검사하도록 검증기를 보정했다. 한글 본문 검토와 git diff --check 통과. 애플리케이션Python/브라우저/실Android·사진업로드 PHOTO-P 시험은 NOT RUN(문서만 작성). 외부 M5 미완료 유지.

## 2026-10-31 — 장치 현황의 최근 관찰에 감시 분석 포함 (E-22)

- 사용자가 report/event와 감시 분석 중 최신 결과를 장치 카드에 표시하는 보완에 동의했다. AGENTS/TASKS/PROGRESS, 장치 카드/상세·타임라인 캐시·주기 질의/평가 저장 경로를 읽고 E-22에 선택적 API 읽기 필드/영향 시험을 기록했다. 관련 SRV-004/005/006, WEB-001/002/003, NFR-002/007/008. 사용자 운영 DB/Job·Android·WS 계약/알림 정책은 변경하지 않았다.
- GET /api/v1/devices에 latest_observation(null 또는 최근 관찰)을 추가했다. Database.latest_device_observations는 report/event와 현재 관리자 소유 감시의 completed query+저장된 check 답변을 서버 수신 시각순으로 비교한다. q.prompt/owner/token은 반환하지 않고 수동·실패·미완료 질의/다른 관리자 감시는 제외한다. 원래 query_result message_id는 저장하지 않으므로 임의 ID를 만들지 않고 request_id/Job ID를 표시한다. 기존 테이블/조회 API를 사용하고 가짜 report/event를 저장하지 않는다. 알림 전·조건 불충족/판정 대기에도 수신된 분석은 표시한다.
- web/app.js는 장치 API 결과를 기존 보고 캐시와 합쳐 마이크로초 수신 시각으로 비교한다. 카드의 주기 보고/이벤트/감시 분석 출처와 한 줄 원문, 상세의 전체 answer·촬영 시각·수신 시각·Job/요청 ID를 안전 렌더링한다. 오래된 timeline/device 응답이 최신 결과를 덮지 않으며 기존5초 갱신을 사용한다. 로그인 변경의 늦은 응답을 버리고 로그아웃 시 감시 원문 캐시/장치 DOM/상세를 제거한다. 알람은 기존 report/event 경로만 사용하며 CSS/레이아웃은 바꾸지 않았다. JS 캐시는 device-observations다.
- TDD: 새 API 필드 부재로 신규4건 실패, Chromium에서 카드/전체 answer/늦은 보고/후속 최신 이벤트4개 실패를 확인한 후 수정했다. 실제 PeriodicMonitor→합성 query 완료→confirmations2/알림0에서도 투영되는5번째 API/서비스 회귀를 추가했다. 집중 `.venv/bin/python -m pytest server/tests/test_device_observations.py server/tests/test_m2_dashboard.py server/tests/test_m2_web.py server/tests/test_monitor_periodic.py server/tests/test_agent_tools.py -q --tb=short` →73 passed,1 warning(4.16s). 최종 검토에서 저장되지 않은 결과 envelope 시각을 촬영 시각으로 채우는 오류를 테스트 실패로 확인해 device_timestamp는null, capture_timestamp는 실제 촬영값으로 분리했다. 보완 후 관찰/장치 집중13건 통과(0.80s). 최종 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` →531 passed,1 warning(29.72s), 기존 Starlette/httpx deprecation이다.
- Chromium `agent_ui_browser.py --dashboard`는1366/1920/1024/768/390에서39/39/35/36/36건(185), 기본 Agent1280/390 각각52건(104), --monitor 각각39건(78) 통과했다(총367). 신규 감시 원문·식별자/알림 없음·HTML 실행 차단·이전 보고와 후속 이벤트 최신순, Agent 로그아웃 원문 제거를 포함한다. Node 문법(app/agent_ui/dashboard_ui)·git diff --check 통과. 합성 API/SSE·임시 DB/모의 LLM이며 실제 운영 DB/LLM/Android/배포 서버 재시작·실제5초 반영 실측은 NOT RUN. 적용에는 서버 재시작·웹 새로고침이 필요하다. 기존 사용자 변경은 보존했다.

## 2026-10-31 — 운영 설정·LLM 프롬프트 파일 분리 (E-21)

- 사용자가 조건/한도와 프롬프트 외부 파일 분리 설명 후 구현을 요청했다. AGENTS/TASKS/PROGRESS와 기존 config/LLM loader·MonitorCreate/Agent/Scheduler/SMS를 확인하고 E-21을 승인된 구현 결정으로 기록했다. 관련 SRV-004/005/006, WEB-003, NFR-002/004/007/011. 기존 config.json의 모델/연결/heartbeat와 운영 DB/Job, Android/WS 계약은 변경하지 않았다.
- runtime-config.json에 monitoring.defaults/limits, scheduler, agent, sms, prompts를 추가했다. runtime_settings.py는 정수/boolean 구분·범위/상호 한도·미지원 키/정책·파일/UTF-8/64KiB·변수를 검증하며 잘못된 설정은 값/원문을 노출하지 않고 import/startup에서 실패한다. 기본 경로는 cwd에 독립적이고 EDGE_VLM_RUNTIME_CONFIG_PATH로 교체한다. 기존 MONITOR/AGENT 환경변수 우선·파싱/보정은 유지했다. 예시 env의 선택적 override는 주석 처리해 JSON 값을 뜻하지 않게 가리지 않도록 했다.
- prompts/agent_system.md, history_analysis.md, period_parser.md, monitor_evaluator.md로 기존4종 정적 system 지시를 이동했다. 문장 사이 줄바꿈만 정리하고 역할/안전/출력 규칙을 보존했다. 시각·시간대 {{now}}/{{timezone}}만 허용하며 JSON 예시 중괄호는 그대로 둔다. 사용자/관찰 자료는 별도 user/tool 메시지이고 검증된 장치/Job·현재 기본값은 코드에서 추가한다. 시작 로그는 역할별SHA256만 남긴다. 파일 내용/해시는 시작 시 스냅샷이며 파일 수정만으로 실행 중 요청은 바뀌지 않는다.
- 확인 횟수2/cooldown300과 기존 실행/발송 한도를 기본으로 유지했다. 신규 MonitorCreate 기본값과 native schema는 설정을 반영하며 명시 인자는 우선한다. 기존 Job 값은 유지한다. 재시작 후 새 기본값 때문에 같은 키의 생략 인자 재시도가409가 되는 실패도 재현해, 기존 Job 기본값 스냅샷으로 중복 비교하도록 수정했다. 실제 Scheduler 동시 한도/주기 질의 timeout·SMS 한도/장치 선택 설정을 서비스에 연결했다. 인증/재발송 금지/상태 전이/도구·증거 검증은 코드에 유지한다.
- TDD 최초 신규 테스트는 runtime_settings 모듈 부재로 수집 실패했다. 신규/기존 Job 보존·명시 override·같은 키 재시도, 경로/cwd·캐시/해시·미지원/누락/빈 파일/템플릿·비밀값 오류 비노출·시작 차단,4종 프롬프트의 실제 SDK 요청 반영, 설정된 Scheduler/SMS 한도 및 정적 경로404를 검증했다. 집중 `.venv/bin/python -m pytest server/tests/test_runtime_settings.py server/tests/test_runtime_integration.py server/tests/test_llm_config.py server/tests/test_monitor_jobs.py server/tests/test_monitor_periodic.py server/tests/test_agent.py server/tests/test_analysis.py server/tests/test_monitor_evaluator.py server/tests/test_sms.py server/tests/test_agent_sms.py -q --tb=short` →288 passed,1 warning(10.59s). 최종 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` →526 passed,1 warning(29.28s), 기존 Starlette/httpx deprecation이다. 신규31건을 포함한다.
- docs/runtime-configuration.md에 필드/범위·파일·변수·우선순위/재시작/배포·기존Job정책을 기록하고 README/AGENTS/.env.example을 연결했다. 프런트엔드 변경 없음. git diff --check와 shipped runtime/prompt 파싱 검증 통과. 실제 로컬 Qwen/Android/SMS·운영 서버 재시작/DB 반영은 NOT RUN. 매회 감시 결과 웹 표시·조건부 SMS 액션은 이번 작업 범위에서 추가하지 않았다. 기존 사용자 변경은 보존했다.

## 2026-10-31 — 주기 감시 실행 후 웹 무변화 원인 진단

- 사용자 질문은 3분 간격/30분 phone001 감시가 등록되고 단말 촬영·추론까지 했는데 웹 변화가 없는 이유다. TASKS/PROGRESS, PeriodicMonitor→QueryService→ConditionEvaluator→MonitorAlerts 및 웹 타임라인/감시 렌더링을 확인했다. 관련 E-17/18, SRV-004/005/006, WEB-001/002/003. 설정된 로컬 DB는 SQLite URI mode=ro로만 읽었으며 원문 답변/조건/전화번호/키는 출력하지 않았다.
- 해당 Job은 12:30:44~13:00:44 KST, interval180/confirmations2. 12:33:55 KST 평가는true,12:37:09 평가는false, should_alert는 둘 다0, 생성 알림0건이다. 두 check는done/error_code없음이며 답변 및 촬영시각이 있다. 따라서 확인한 기록에서 통신 결과 수신이나 주기 실행 실패가 아니라 연속2회 조건을 충족하지 않은 상태다. 로컬 DB 외의 배포/실기기 상태는 별도 확인하지 않았다.
- 주기 질의 답변은 queries/monitor_checks/monitor_runs에 저장하며 report/event messages에는 추가하지 않는다. 웹 장치 최근 분석/타임라인은 reports API만 사용한다. 감시 카드도 상태/주기/시작·만료/다음 확인만 렌더링하고 last_condition_state/last_evaluated_at/확인횟수/매회 답변을 표시하지 않는다. 알림 SSE 역시 알림 변경 신호이며 매회 실행 결과를 나타내지 않는다. 따라서 알림이 없는 검사도 사용자가 관찰할 수 있도록 별도 가시성 보완이 필요하지만 알림 기본값을 임의 변경하거나 query_result를 가짜 report로 저장하지 않았다.
- 변경은 진단 인수인계 문서만이다. 내용 검토·git diff --check 통과. Python/브라우저/실제 LLM·장치 재실행은 NOT RUN(읽기 전용 진단). 운영 DB/감시 상태·정책·제품 코드는 수정하지 않았다.

## 2026-10-31 — 주기 확인형 감시 등록 의도 판별 누락 수정

- 사용자 질문 '3분 마다 phone001에서 사람이 감지되는지 확인해서 알려줘. 종료는 30분 동안만.'의 TOOL_NOT_ALLOWED를 재현했다. intent가 명시 감시 등록 또는 '~면/때 알려줘'만 create로 인식해 '감지되는지 확인해서 알려줘'는 None이었다. MonitorTools가 실제 등록 도구를 거절하고 monitor.active가 false라 모델의 권한/설정 추측이 일반 조회 답변으로 노출됐다. 실제 인증 오류라는 근거는 없다. 관련 E-19, SRV-004/006, WEB-003, NFR-002/007.
- TDD: get_devices→native create_monitor_job→실제 MonitorService 저장을 사용자 문장으로 검사해 변경 전 DB0건 실패를 확인했다. 명시 시간 주기와 확인/관찰/감시/분석+알려줘/해줘 지시를 create로 분류하도록 최소 수정했다. 기존 부정/예시/설명/과거 기록 거절과 장치·기간·간격·소유권 검증은 유지한다. 회귀는 phone001, periodic_query,180초 간격,1800초 기간 및 실제 Job ID 영수증을 확인하며 모델의 근거 없는 권한 문제 문구가 최종 답변에 남지 않음을 검증한다.
- 집중 `.venv/bin/python -m pytest server/tests/test_agent_monitor.py server/tests/test_agent.py server/tests/test_monitor_periodic.py -q --tb=short` →87 passed,1 warning(3.80s). 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` →495 passed,1 warning(28.86s), 기존 Starlette/httpx deprecation이다. git diff --check 통과. 임시 DB·SDK MockTransport만 사용하며 실제 Android/로컬 Qwen·운영 서버 등록/3분 주기 실측은 NOT RUN. UI/프로토콜/DB 스키마 변경 없음. 반영에 서버 재시작 필요. 기존 사용자 변경은 보존했다.

## 2026-10-31 — SMS 다중 접속 폰 이름순 자동 선택

- 사용자가 접속 폰이 여러 대면 아무 폰(예: 이름순)으로 발송하도록 요청했다. 기존 단일 연결만 허용한 정책을 E-20 후속 사용자 권한으로 변경했다. 관련 SRV-001/006, WEB-003, NFR-002/007. WS 명세/DB 스키마/프런트엔드는 변경하지 않는다.
- 장치 미지정 또는 접속된 폰 요청은 실제 연결+hello 완료+sms_v1 승인 후보를 이름순(casefold/앞뒤 공백 제거), 같은 이름은 ID순으로 선택한다. 이름 없음은 이름 있는 장치 뒤에서 ID순이다. 오프라인/SMS 미지원은 제외하고 특정 ID/이름의 지시는 기존처럼 그 장치만 허용한다. 원장/발송 직전 검증·자동 재발송 금지는 유지한다.
- TDD: 이름순/동명/빈 이름/오프라인·미지원 제외 신규5건의 실패를 확인한 후 수정했다. 기존 다중 접속 거절 검사는 새 선택 정책 검사로 바꾸고, 일일한도 검사는 자동 선택 후에도 한도로 차단되는 것을 확인하도록 수정했다. 집중 `.venv/bin/python -m pytest server/tests/test_agent_sms.py server/tests/test_sms.py server/tests/test_agent.py -q --tb=short` →72 passed,1 warning(0.98s). 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` →491 passed,1 warning(28.73s), 기존 Starlette/httpx deprecation이다. git diff --check 통과. 실제 Android/SIM/로컬 Qwen·문자 발송은 NOT RUN. 반영에 서버 재시작이 필요하다. 기존 사용자 변경은 보존했다.

## 2026-10-31 — SMS '현재 접속된 폰' 해석 수정

- 사용자 신고: phone001 명시 발송은 성공하지만 '현재 접속된 폰으로 … 문자 보내'는 실패. 기존 send_sms 가드가 ID 없는 요청을 등록 장치 전체 건수로 판단해 오프라인 등록 장치가 있어도 단일 온라인을 선택하지 못했다. 모델에도 해당 표현을 검증된 device_id로 전달하거나 SMS 도구 호출을 지정하지 않았다. 실제 운영 로그/로컬 Qwen 실패 응답은 확보하지 않았으며 코드 경로를 합성으로 재현했다. 관련 E-20, SRV-001/006, WEB-003, NFR-002/007.
- TDD: 온라인 소켓1개+다른 등록 장치1개에서 사용자와 같은 문장의 native SMS 실행을 검사해 수정 전 done 대신 error 실패를 확인했다. SmsTools.resolve_device는 접속/연결된 폰 표현에 실제 hello 완료 활성 소켓을 사용하고, 등록 ID/이름의 명시 지시는 대체하지 않는다. 단일 대상만 system 지시/device_id enum으로 전달하고 실제 send_sms 전까지 native 도구 지정을 유지한다. 발송 직전 동일 해석을 재검증해 선택 도중 연결 변경 시 다른 폰으로 전송하지 않는다.
- 회귀: 단일 연결·오프라인 등록 공존, 온라인 다수·0대 차단, 명시 오프라인/다른 모델 대상의 대체 발송 차단. SMS/Agent SMS/기존 Agent 집중67건 통과(0.91s). 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` →486 passed,1 warning(28.82s), 기존 Starlette/httpx deprecation이다. git diff --check 통과. 프런트엔드/WS 계약/DB 스키마는 변경하지 않았으며 기존 사용자 변경을 보존했다. 실제 Android/SIM 발송·로컬 Qwen/운영 서버 반영은 NOT RUN. 서버 재시작이 필요하다.

## 2026-10-31 — Agent 즉시 SMS 도구 및 서버 sms_v1 구현 (E-20)

- 사용자가 외부 Android 구현 완료를 알리고 Agent calling용 도구를 요청했다. AGENTS/TASKS/PROGRESS·공유 SMS 계약·기존 Agent Registry/WS/DB를 확인하고 E-20을 사용자 구현 승인으로 채택했다. 기존 최우선 wire 명세에는 선택 확장 참조를 추가했다. 관련 SRV-001/002/004/005/006, WEB-003, NFR-002/007, SMS-P-01~10/12 및 기존 P-01~15다. Android/감시 SMS 액션은 구현하지 않았다.
- sms.py에 요청/결과 영속 원장, 장치+명령+요청 매칭, COMMIT 후 결과 ACK·중복/충돌, unknown→늦은 확정 결과, 시작/단절/교체/5초ACK·120초결과 타임아웃 복구를 구현했다. 명령은 저장 후1회만 전송하며 연결 복구/Agent 중지/재시작에 재발송하지 않는다. DB 스키마는 additive이며 DELETE /messages로 SMS 원장을 지우지 않는다. 구형 장치는 SMS 협상 없이 기존 기능을 유지한다.
- agent_sms.py와 기존 native Registry에 send_sms(device_id,to,text)/get_sms_status(request_id)를 추가했다. 현재 사용자 지시의 명시적 즉시 발송·단일 번호·등록 발송 장치·인용 본문을 검사하고 조건부/예약/부정/자료 유래 발송을 차단한다. 국내010 정규화,1~500코드포인트, 장치당 동시1건/최근1시간5건/24시간20건 정책이다. 관리자+turn_id 키로 같은 턴의 모델/HTTP 재시도를 중복 방지하며 다른 턴의 같은 번호·본문 unknown 재발송도 명시적인 중복 가능성 동의 전 차단한다. turn_id 없는 외부 API 재요청은 새 요청이므로 README에 안정적인 키 전달을 명시했다.
- Agent 답변은 모델의 성공 주장 대신 원장 기반 SMS 영수증을 사용하고 도구 미실행을 성공으로 표시하지 않는다. 웹 출처는 실제 요청 ID·장치·미확정/수락/발송 상태만 표시하고 번호/본문은 싣지 않는다. sent와 수신 도착/열람은 구분한다. README에 도구 예시·배포/재접속·한도·한계, 공유 명세에 서버 지원 상태를 반영했다.
- TDD 최초 test_sms.py 수집은 sms 모듈 부재로 실패했다. 구현 후 번호 뒤 한국어 조사 경계와 '중복 가능성 동의' 의도 판별 충돌의 집중 실패를 수정했다. 합성 WS/임시 DB/실제 SDK+MockTransport로 인증된 HTTP /agent→native Tool→WS 명령→장치 결과→DB COMMIT ACK, 중복/충돌/소유권/미지원/권한 철회/관찰 지시 주입·미실행 거짓 성공, 원장 복구·ACK 유실/역순·unknown 늦은 해소, 저장 실패 롤백·일일/시간 한도·Agent 취소를 검증했다.
- 집중 `.venv/bin/python -m pytest server/tests/test_sms.py server/tests/test_agent_sms.py server/tests/test_agent.py server/tests/test_visual_queries.py -q --tb=short` → 78 passed, 1 warning (1.89s). 후속 error_code 비문자 타입 보완 후 SMS/Agent SMS/기존 payload 진단 집중 →60 passed,1 warning(0.59s). 최종 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **484 passed,1 warning(28.53s)**. 기존 Starlette/httpx deprecation 경고다. 새 SMS/Agent SMS 회귀37건을 포함한다.
- Chromium `.venv/bin/python server/tests/agent_ui_browser.py` →1280/390 각각51 passed, failures=[] (총102). 합성 API/SSE로 SMS unknown 요청 ID·재발송 없음 및 sent/수신확인 구분과 기존 대화·감시·취소/지우기/로그아웃을 확인했다. Node 문법(app.js/agent_ui.js)·git diff --check 통과. sandbox TestClient 정지 이후 승인된 sandbox 밖에서 테스트했고 임시 DB/합성 장치만 사용했다.
- NOT RUN: 실제 Android/SIM/분할SMS·통신망/화면꺼짐·단말강제종료, 실제 로컬 Qwen의 SMS 도구 선택, 운영DB 마이그레이션/서버 재시작·외부 WSS 트래픽/장시간 인수. 현재 프로세스의 LOCAL_LLM_API_KEY 설정 여부는 false이며 키 값은 출력하지 않았다. 실제 SMS는 발송하지 않았다. 적용에는 서버 재시작과 장치 재접속·웹 새로고침이 필요하다. '상황 발생 시 번호로 전달'의 감시 SMS 액션은 이번 즉시 도구와 별도 후속이다. 기존 사용자 미커밋 UI·테마/문서 변경은 보존했다.

## 2026-10-31 — Android 개발 공유용 SMS 프로토콜 문서

- 사용자는 Android 앱 선행 구현 후 서버 구현을 진행할 예정이며 외부 개발자에게 전달할 MD를 요청했다. 기존 E-20 초안과 TASKS/PROGRESS를 읽고 docs/edge_vlm_sms_protocol_v1.0.md를 작성했다. 관련 SRV-001/002/004/005/006, WEB-003, NFR-002/007 확장 및 기존 P-01~15 회귀 기준을 유지한다.
- 단독 전달용으로 공통 envelope·인증·sms_v1 협상·명령/수락/성공/실패/결과 ACK/error 전체 JSON, 영속 중복 방지·unknown 해소·결과 재전송·인수/인계 항목을 담았다. 현재 서버는 미지원이므로 확장 가능한 테스트 서버로 Android를 먼저 검증해야 함을 명시했다. 장치 결과 대기120초 및 결과 재전송5→10→20→30초를 구체화하고 기존 제안/E-20에서 공유본을 연결했다.
- 제품 코드/기존 wire 명세/Android 앱 변경 및 실제 문자 발송은 없다. Python 테스트/브라우저/실기기/SMS 인수는 NOT RUN (문서만 작성). JSON 예시8건 파싱·전체 envelope 필드 검사, 문서 링크 및 git diff --check 통과. 기존 사용자 변경은 보존했다.

## 2026-10-31 — 스마트폰 SMS 발송 프로토콜 제안 (E-20)

- 사용자 요청은 설계만이며 구현 금지다. AGENTS/TASKS/PROGRESS, 기존 WebSocket v1.0, E-01~19 및 감시 Job 연계를 확인했다. 관련 P-01/02/05/11/12/13/15, SRV-001/002/004/005/006, WEB-003, NFR-002/007을 명시하고 SMS 자체는 신규 확장으로 구분했다.
- docs/sms-websocket-proposal.md에 sms_v1 양방향 협상, sms_send/sms_result 예시·검증, 수락/COMMIT ACK, 장치 영속 중복 방지·결과 재전송·자동 재발송 금지, unknown 대조와 sent의 한계를 제안했다. 개인정보 금지 및 ACK/재전송 예외 등 기존 계약 변경점을 명시했다. docs/decisions.md E-20은 승인 대기이며 기존 v1.0 본문/제품 코드/Android는 수정하지 않았다.
- 향후 Agent/감시의 조건·수신번호·발송 장치 구분, 발생별 중복 방지, 서버 정책 및 외부 단말 인수 항목을 기록했다. SMS-P-01~12와 전체 회귀는 구현 후 대상이며 현재 Python 테스트/브라우저/실제 SMS/실기기 검증 모두 not run (문서 초안만 작성). 문서 내용·상대 링크, JSON 예시5건 파싱 및 git diff --check 통과. 기존 작업 트리 변경은 보존했다.

## 2026-10-30 — 관리자 UI 다크모드

- 사용자 요청 WEB-001/002/003, NFR-008. AGENTS/TASKS/PROGRESS와 기존 색상·헤더·브라우저 runner를 확인했다. 신규 `web/theme.js`를 head에서 CSS보다 먼저 실행해 저장된 light/dark 선택 또는 초기 prefers-color-scheme을 적용한다. 헤더 ☾/☀ 버튼은 aria-label/title/pressed를 갱신하고 edge_theme에 선택을 저장한다. 수동 선택 전에는 OS 변경을 따라가며, 저장값 오류/접근 차단은 테마 스크립트 안에서 처리한다. 로그인/로그아웃·질문/감시 상태를 건드리지 않는다.
- `web/styles.css`에 다크 토큰·대화/장치/오프라인/감시/알림/타임라인/보조 기능/로그인/팝업/입력·포커스 스타일을 적용했다. 실제 warning/critical의 의미와 강조는 유지한다. 안내 이미지 원본은 보존하고 다크에서는 invert/hue-rotate와 screen 합성으로 밝은 도식/문자만 보이게 한다. 모바일에서는 테마 버튼을 제목 옆에 배치한다. HTML 테마 스크립트 및 CSS 캐시는 theme1이며 백엔드/제품 app.js/API·WS/LLM/Job 변경은 없다.
- TDD: `server/tests/browser/theme_bootstrap.cjs` 최초 실행은 신규 theme.js 부재로 ENOENT 실패를 확인했다. 구현 후 early bootstrap, OS 전환, 수동 우선, 저장/재실행 복원, 잘못된 값·저장소 접근 실패의 테마 전환을 Node vm으로 검증했다. 색상/문구를 고정하는 테스트는 추가하지 않았다. 대시보드에는 시스템 반영·토글 저장·입력/장치 상태 보존·접근성 상태·왕복 전환5개를 추가했다.
- runner는 테마 스크립트도 인라인하며 합성 저장소를 head에서 먼저 제공한다. --dark는 CDP의 실제 prefers-color-scheme을 에뮬레이션하며 테마별 캡처를 구분한다. 라이트/다크 각각 `--dashboard`에서1366×768/1920×1080/1024×900/768×1024/390×844 **34/34/30/31/31 passed**(각160), 기본 Agent1280/390 각각49건(테마당98), `--monitor` 각각39건(테마당78) 통과했다. 합계672건, failures=[]다. Node 테마 회귀 및 JS 문법(theme/app/dashboard_ui), runner py_compile 통과. 다크1366 안내·Agent1280 대화/출처·모바일 critical/감시 화면 캡처를 직접 확인했다.
- 관련 API `.venv/bin/python -m pytest server/tests/test_m2_web.py server/tests/test_m2_dashboard.py server/tests/test_m2_admin_history.py server/tests/test_monitor_alerts.py server/tests/test_agent.py -q --tb=short` → **59 passed, 1 warning (6.68s)**. 기존 Starlette/httpx deprecation이다. 검증은 승인된 샌드박스 밖 Chromium+합성 API/SSE 및 임시 DB/모의 LLM이다. 전체 Python/실제 운영 브라우저·장치/LLM 검증은 not run (프런트엔드 테마 변경). git diff --check 통과. 기존 변경/이미지 원본은 보존했다.

## 2026-10-30 — 가운데 안내 이미지 시각적 확대

- 사용자 요청 WEB-001에 따라 빈 대화일 때만 CSS :has로 대화 영역의 높이 제한을 풀고 패딩을16→6px로 줄였다. 안내 이미지는 가로폭을 활용하며 최대높이 min(56vh,600px), contain/원본 비율을 유지한다. 기존 낮은 데스크톱/모바일의 작은 이미지 높이 제한은 제거했다. 1366에서는 이전 대비 약2배 크기로 표시되며 질문 입력은 이미지 아래에서 페이지 스크롤로 접근한다. 대화 시작 후에는 기존 대화 높이 제한으로 돌아간다. 배경 합성·원본/확대 링크·JS/백엔드는 그대로다. CSS 캐시 intro-large.
- 합성 Chromium 대시보드5개 해상도29/29/25/26/26건(135), Agent1280/390 각49건(98) 통과. 1366/390 빈 안내 캡처를 직접 확인해 확대·비율/잘림 없음을 검토했다. git diff --check 통과. Python/운영 환경 검증 not run (CSS 변경).

## 2026-10-30 — 안내 이미지 배경을 투명처럼 표시

- 사용자 요청 WEB-001에 따라 원본/WebP는 수정하지 않고 `web/styles.css`의 안내 이미지에 brightness(1.06)/contrast(1.1) 및 mix-blend-mode:multiply를 적용했다. 밝은 배경을 패널 바탕에 합성해 사각 경계를 없애고 도식/문자는 유지했다. 대화 영역 isolation으로 합성 범위를 제한했다. HTML의 CSS 캐시 버전 intro-blend. 실제 알파 채널을 생성한 것이 아니므로 새 탭 원본은 기존 배경을 유지한다. JS/백엔드 변경 없음.
- 합성 Chromium `.venv/bin/python server/tests/agent_ui_browser.py --dashboard` 1366/1920/1024/768/390 폭에서29/29/25/26/26건(135) 통과. 1366/390 빈 안내 캡처를 직접 검토해 배경 사각 경계 제거와 글자/도식을 확인했다. git diff --check 통과. JS 변경 없음, Python/실제 운영 검증 not run (CSS 표현 변경).

## 2026-10-30 — 사용자 갱신 원본 이미지 재반영

- 사용자가 덮어쓴 `docs/design/Gemini_Generated_main_image2.png`를 직접 확인하고 `web/agent-intro.webp`를 다시 무손실 인코딩했다(WEB-001). 2400×1792 원본 해상도를 유지하며 PNG/WebP를 RGBA로 디코딩한 SHA256 일치로 픽셀 손실 없음을 확인했다. index 표시/확대 링크의 캐시는 v3로 갱신했다. 제품 JS/백엔드/배치 변경 없음.
- 합성 Chromium `agent_ui_browser.py --dashboard` 5개 해상도29/29/25/26/26건(135), 기본 Agent1280/390 각49건(98) 통과. 1366 빈 상태 캡처를 직접 확인했고 기존 로딩·숨김/복원·대화 기능을 유지했다. git diff --check 통과. 실제 운영 환경/전체 Python 회귀 not run (정적 이미지 재교체).

## 2026-10-30 — 두 번째 대화 안내 이미지로 교체

- 사용자 지정 `docs/design/Gemini_Generated_main_image2.png`를 확인한 뒤 원본 내용/해상도2400×1792를 유지해 `web/agent-intro.webp`로 무손실 변환했다(약6.1→2.9MB). 제공 이미지의 배경과 하단 화면도 그대로 보존했다. index의 이미지/확대 링크에 v=2를 추가해 캐시를 분리하고 alt를 새 도식 설명으로 변경했다. runner의 이미지 임베딩도 쿼리 문자열에 대응하도록 수정했다. 백엔드/제품 JS/레이아웃 변경 없음. 매핑 WEB-001.
- `.venv/bin/python server/tests/agent_ui_browser.py --dashboard`:1366/1920/1024/768/390 폭에서29/29/25/26/26건(135), 기본 Agent:1280/390 각각49건(98) 통과. 이미지 로딩·숨김/복원 및 기존 대화 동작을 포함하며 합성 API/SSE 기반 Chromium이다. 1366 캡처를 직접 확인했다. py_compile/diff 검사 통과. Python 전체/실제 운영 환경 검증 not run (정적 이미지 교체).

## 2026-10-30 — 대화 시작 안내 이미지 적용

- 사용자가 승인한 계획대로 WEB-001/003, NFR-008 범위에서 가운데 빈 대화의 기존 다이아몬드/문구를 `docs/design/Gemini_Generated_main_image1.png`로 대체했다. 원본은 보존하고 기존 ffmpeg libwebp lossless 인코딩으로 2400×1792 해상도의 `web/agent-intro.webp`를 생성했다(약5.3→2.7MB). 새 이미지 생성/내용 편집·추가 의존성 설치는 하지 않았다.
- `web/index.html/styles.css`: 기존 agent-empty ID를 유지하고 안내 이미지/대체 텍스트·새 탭 확대 링크를 배치했다. 원본 비율 전체가 보이도록 contain·화면별 높이 제한을 적용했다. 작은 화면에서는 이미지 내부 글자가 작으므로 클릭/키보드로 크게 볼 수 있다. 기존 질문 시작 시 숨김·대화 지우기 시 복원·예시/입력/전송 동작은 그대로다. CSS 캐시 버전 intro-image. 실제 현장 영상/이미지 수신 기능을 추가한 것이 아니라 사용자가 제공한 정적 시스템 설명 이미지다. 제품 JS/백엔드 변경 없음.
- 브라우저 runner에 실제 WebP 임베딩과 빈 상태 캡처를 추가했다. 최초 큰 data URL 방식은 Chromium 크기 제한으로 빈 페이지/timeout 실패해 Page.setDocumentContent 방식으로 수정했다. 실패/skip 삭제 없이 Agent는 초기 이미지 decode/원본 크기/표시·질문 시 숨김/지우기 복원4개 검사를 추가했고, XSS 검사는 새 정적 이미지와 구분해 .agent-exchange 내 삽입을 검사하도록 조정했다.
- 최종 `.venv/bin/python server/tests/agent_ui_browser.py --dashboard` →1366/1920/1024/768/390 폭에서29/29/25/26/26건(135) 통과. 기본 Agent →1280/390 각49건(98), `--monitor` →각39건(78) 통과. 합계311건, failures=[]이며 합성 API/SSE Chromium이다. 빈 안내 캡처 `/tmp/edge-vlm-dashboard-intro-1366.png`, `-390.png`를 직접 확인했다. 1366에서는 대화 영역 높이에 맞춰 축소되며 원문 가독성은 확대 링크로 보완한다.
- 임시 DB TestClient로 `/static/agent-intro.webp`의 HTTP200, image/webp MIME, 파일 전체 바이트 일치와 index 참조를 확인했다. 기존 Starlette/httpx 경고1건 외 오류 없음. node 문법(agent_ui/dashboard_ui), runner py_compile, git diff --check 통과. 전체 Python/실제 운영 DB·Android/VLM/LLM 검증은 not run (정적 안내 UI 변경). 원본과 기존 사용자 변경은 보존했다.

## 2026-10-30 — 전체 타이틀 확대·굵기 강화

- 사용자 요청 WEB-001. 현재 파일의 헤더는 기존 전체 문구였으므로 이를 보존하며 `web/index.html/styles.css`를 패치했다. 현장눈은32px/900, 지능형 상황분석은24px/800, AI는 밝은 블루로 강조하고 절제된 타이틀 그림자를 적용했다. 모바일은 기본24px에 비례 축소하며 외부 폰트 의존성은 추가하지 않았다. CSS 캐시 버전 title-bold, 브라우저 탭 제목은 기존 전체 문구 유지다. JS/백엔드/3단 배치/실제 데이터 처리는 변경하지 않았다.
- `.venv/bin/python server/tests/agent_ui_browser.py --dashboard` →1366×768/1920×1080/1024×900/768×1024/390×844에서 각각29/29/25/26/26건, 합계135건 통과. 합성 API/SSE 기반 Chromium이며 1366·390 캡처를 직접 확인했다. 제목 잘림·가로 넘침 없고 장치2대 무스크롤 유지. `git diff --check` 통과. JS 변경 없음, Python/실제 운영 환경 검증 not run (HTML/CSS 변경).

## 2026-10-30 — 장치 카드 컴팩트화·상태 상세

- 사용자 요청 범위 WEB-001/002, NFR-008. 기존 3단 디자인·API/WS/Agent/감시 Job 및 데이터 갱신은 유지했다. TASKS/PROGRESS와 장치 렌더링·보고 상세 팝업·기존 UI 회귀를 읽었다. 변경 전 브라우저에서 1366×768 장치2대 무스크롤/카드 상세/키보드 상세/관찰 없는 장치 상세 4개 요구 검사가 실패함을 확인했다.
- `web/app.js`: 장치 카드에는 ID/연결·배터리/카메라/VLM·마지막 수신·최근 분석 한 줄만 표시한다. 상태 미수신 값은 `-`, 절대 수신 시각은 title/상세에 보존한다. 카드 전체 클릭/Enter/Space로 기존 dialog를 재사용해 이름·앱 버전·상태 갱신·전체 장치 JSON·최신 관찰 원문/메타데이터/JSON을 확인한다. 관찰 없는 장치도 열린다. 최근 관찰 버튼은 중첩 조작 없이 한 줄 span으로 바꿨고 텍스트는 기존 textContent/안전 렌더러를 사용한다.
- `web/index.html/styles.css`: 장치의 영문 kicker/설명 문구와 카드 안 중복 앱 버전·상태 갱신 배지를 상세로 정리하고 패딩/간격·이름/최근 분석 줄임표를 조정했다. 첫 조정에서 높이 검사가 여전히 실패해 카드 세로 패딩을 추가 축소한 뒤 통과했다. 낮은 데스크톱 화면에서는 대화/목록의 내부 스크롤 높이를 줄여 1366×768에서도 AI 질문 입력과 전송을 쉽게 찾게 했다. 알람과 AI의 강조·3단 배치 및 모바일 재배치는 유지하며 캐시 버전을 compact-devices로 변경했다.
- `server/tests/browser/dashboard_ui.js`에 실제 DOM 크기/scrollHeight 기반 장치2대 무스크롤, 전체 상태+관찰 원문, 안전 렌더링, 클릭/키보드, 보고 없는 장치 상세 검사를 추가했다. runner 대시보드 해상도를 1366×768·1920×1080·1024×900·768×1024·390×844로 변경했다. 최종 `.venv/bin/python server/tests/agent_ui_browser.py --dashboard` →각각 **29/29/25/26/26 passed**, failures=[] (합계135). 요청한 두 해상도 캡처를 직접 검토했고 1366 최종 입력/전송 버튼도 화면 안에 보임을 확인했다. 캡처 `/tmp/edge-vlm-dashboard-ui-1366.png`, `/tmp/edge-vlm-dashboard-ui-1920.png`.
- 기존 `.venv/bin/python server/tests/agent_ui_browser.py` →1280/390 각각 **45 passed**, `--monitor` →각각 **39 passed**. 최종 CSS 조정 후에도 모두 통과했다. 관련 API `.venv/bin/python -m pytest server/tests/test_m2_web.py server/tests/test_m2_dashboard.py server/tests/test_m2_admin_history.py server/tests/test_monitor_alerts.py server/tests/test_agent.py -q --tb=short` → **59 passed, 1 warning (6.41s)**. 기존 Starlette/httpx 경고다. node 문법 검사(app/dashboard_ui), runner py_compile, `git diff --check` 통과. 기존 제어·오류·중지·로그아웃·SSE·알림 읽음·보조 기능 회귀를 포함한다.
- NOT RUN: 전체 Python 회귀(프런트엔드 영향에 따른 관련 검증만 실행), 운영 DB/실제 장치2대·Android/VLM/Qwen·외부 네트워크. 브라우저는 승인된 샌드박스 밖 Chromium+합성 API/SSE이고 API 테스트는 임시 DB/모의 LLM이다. 백엔드 제품 코드/운영 데이터/인증·스키마·프로토콜 변경 없음. 이전 UI 변경과 사용자 미추적 파일을 보존했다. 반영에는 웹 새로고침이 필요하다.

## 2026-10-30 — 텍스트 기반 관리자 UI 재디자인 v2

- 사용자 지정 `docs/codex_ai_hyeonjangnun_ui_redesign_text_only_v2.md` 전체 요구사항과 AGENTS/TASKS/PROGRESS, 기존 HTML/CSS/JS·API 및 브라우저 회귀를 확인했다. 매핑 WEB-001/002/003, NFR-008. 장치 ID·상태/텔레메트리·최근 보고, 알람 해제/배너/소리, Agent 예시/진행/중지/지우기/출처, 감시 상태/페이지/제어·알림 읽음/SSE, 타임라인 조회/상세/이전 기록, 보조 분석/직접 질의를 보존 대상으로 확인했다.
- `web/index.html/styles.css`의 기존 ID·바인딩을 유지하며 네이비 헤더, 밝은 바탕, 좌측 장치/감시·중앙 AI 대화·우측 알람/타임라인 3영역을 적용했다. 1100px 이하 2열, 768px 이하 알람→AI→장치→감시→타임라인 1열이다. 긴 목록은 내부 스크롤, 대화는 질문/답변 말풍선, 기존 안내는 접이식, 예시 질문은 모바일 가로 스크롤로 정리했다. 타임라인 연결선·유형 배지, 텍스트 전용 안내·빈 상태, 포커스·줄바꿈·reduced-motion도 적용했다. CSS/JS 캐시 버전은 dashboard2다.
- `web/app.js` 변경은 표현/접근성에 한정했다. 기존 활성 알람의 실제 심각도에 따른 패널 강조, 안전한 textContent 기반 3줄 미리보기/전체 펼치기, 타임라인 Enter/Space 상세 열기, reduced-motion에 따른 알람 이동이다. warning/critical 활성 이벤트와 DB 기반 감시 알림은 별개로 유지한다. FastAPI/WS/SQLite/Agent Loop/모델/Scheduler/인증·API 경로/폴링·SSE 계약은 수정하지 않았다. 영상·사진·가짜 관측 결과나 카운터·새 제품 기능/의존성은 추가하지 않았다.
- `server/tests/agent_ui_browser.py --dashboard`와 `server/tests/browser/dashboard_ui.js`로 기존 합성 transport를 재사용했다. 0알람, warning/critical 및 배너/개별·전체 해제, 닫힌 알람 요약·펼친 원문·XSS, 온라인/오프라인 혼재·전체 오프라인·텔레메트리, 긴 ID/25건 타임라인·키보드 상세, 대화 전송/진행/답변·안전 렌더링, 보조 기능·가로 넘침을 확인했다. 기존 agent_ui.js의 예전 상하 배치 검사는 장치/대화 접근성 검사로 교체했고 기존 기능 검사는 유지했다.
- 최종 Chromium 결과: `.venv/bin/python server/tests/agent_ui_browser.py` →1280/390 각각 **45 passed**, `--monitor` →각각 **39 passed**, `--dashboard` →1440x900/1920x1080 각각 **24 passed**, 1024x900 **21 passed**, 768x1024/390x844 각각 **22 passed**. 총281개 검사, failures=[]다. 합성 API/SSE이며 실제 Qwen/Android 연결 시험이 아니다. 정상·critical의 데스크톱/모바일 및 감시 화면 캡처를 직접 검토했다. 캡처는 `/tmp/edge-vlm-dashboard-ui-{width}.png`, `dashboard-warning-{width}.png`, `dashboard-critical-{width}.png`다.
- 관련 API 회귀: `.venv/bin/python -m pytest server/tests/test_m2_web.py server/tests/test_m2_dashboard.py server/tests/test_m2_admin_history.py server/tests/test_monitor_alerts.py server/tests/test_agent.py -q --tb=short` → **59 passed, 1 warning (6.62s)**. 기존 Starlette/httpx deprecation 경고다. node 문법 검사(app/dashboard_ui/agent_ui), runner py_compile 및 `git diff --check` 통과. 샌드박스 Chromium은 Operation not permitted로 시작 실패, TestClient는 출력 없이 정지하여 중단했고, 동일 검증을 승인된 샌드박스 밖에서 실행해 위 결과를 얻었다. 실패를 삭제/skip하지 않았다.
- NOT RUN: 전체 Python 회귀(UI 영향 범위에 따라 관련59건만 실행), 운영 서버/DB·실제 Android/VLM/로컬 Qwen·외부 HTTPS/WSS·실제 스피커 및 장시간 현장 시험. 운영 자료/키/장치 큐는 사용·변경하지 않았다. 기존 미추적 사용자 지시 문서와 docs/design은 보존했다. M5/J7 외부 현장 인수 미완료 상태는 유지한다. 반영 후 웹 새로고침이 필요하다.

## 2026-10-30 — 외부 Android event_code 불일치 해결

- 사용자가 외부 Android 구현 측에서 event_code 생성 문제를 직접 수정 완료했다고 확인 (SRV-002, P-05).
- 이전에 확인된 큐 재전송 INVALID_PAYLOAD 원인(event.event_code 규격 불일치)이 Android 쪽에서 해소됨.
- 서버 측 코드/스키마/프로토콜 변경 없음. TASKS.md 해당 항목을 완료로 표시했다.
- NOT RUN: 실제 수정된 Android 기기와의 재전송 ACK·중복 제거·오류 처리 재검증은 M5 현장 시험 시 진행 필요.

## 2026-10-30 — 감시 Job J7 통합 회귀·운영 가이드

- 사용자 J7 요청에 따라 AGENTS/TASKS/PROGRESS와 단계별 J7 지시 및 J1~J6 구현·기존 테스트를 확인했다. 매핑 SRV-001~006, WEB-001~003, NFR-001~009, P-01~15. 기존 미커밋 변경은 보존했으며 기능 확장·새 인프라/Agent 엔진·Android 구현은 하지 않았다. 제품 코드/프로토콜/DB 스키마/의존성 변경은 없다.
- `live_monitor_agent.py`에 opt-in `--browser-only --acceptance --trace`를 추가했다. 실제 페이지의 fetch 응답을 복제해 SSE refresh 수신 횟수와 Agent 결과만 관찰하며 API 응답을 Mock하지 않는다. 실제 채팅 생성→DB→합성 WS 보고2건→기존 Qwen 의미 판정→알림1건→새 SSE refresh 및 실제 DOM 표시를 확인했다. 실제 읽음 버튼 후 미확인0건을 확인했다. 이어 채팅으로 새 Job 생성→Chromium 종료→합성 보고2건→알림 생성→동일 임시 프로필로 재시작/로그인→알림2건/미확인1건/고유ID2개/이전 read_at1건 보존을 확인했다. 브라우저 종료 메서드는 자원을 비워 재시작/최종 정리를 안전하게 한다. acceptance는 격리된 browser-only 시나리오와 함께 사용하도록 검증한다.
- 실제 실행 `.venv/bin/python -m server.tests.live_monitor_agent --browser-only --acceptance --trace` → **exit0**, chat_to_db_report_qwen_sse_dom / browser_mark_read / closed_window_accumulation_reopen_read_dedup 모두PASS. 등록/일시정지/재개/취소4개 흐름도PASS. 최종 합성 Job4개 모두cancelled·pending 질의0, 알림2건이며 키/운영 자료를 저장하지 않았다. 추가 생성 중 Qwen이 duration_seconds/expires_at을 동시에 보내 INVALID_ARGUMENT를 받은 뒤 허용된 루프 안에서 스스로 수정해 등록했다. 실패를 성공으로 표시한 것은 없으며 최종 필수 검사는 모두 통과했다.
- 집중 `.venv/bin/python -m pytest server/tests/test_monitor_jobs.py server/tests/test_monitor_evaluator.py server/tests/test_monitor_events.py server/tests/test_monitor_periodic.py server/tests/test_monitor_alerts.py server/tests/test_agent_monitor.py -q --tb=short` → **193 passed, 1 warning (14.53s)**. 전체 `.venv/bin/python -m pytest server/tests/ -q --tb=short` → **447 passed, 1 warning (30.84s)**. 기존 Starlette TestClient/httpx deprecation 경고다. 첫true/전이/독립2회/cooldown/재발생·중복, 같은장치3Job/전체4건 한도·skip, offline/busy/timeout/모델 오류의unknown, pending 복원·누락몰아실행 금지·중복시작·늦은응답 차단·소유권/인증·기존 분석/Agent/프로토콜을 포함한다. 해당 오류 주입과 스케줄 시계는 합성/Mock이며 실기기 시험으로 표시하지 않는다.
- Chromium `.venv/bin/python server/tests/agent_ui_browser.py` →1280/390 각각 **45 passed**, `--monitor` →각각 **39 passed**, failures=[]이다. 이 브라우저 회귀는 합성 API/SSE이며 위 별도 실제 Qwen/SSE/DOM 시험과 구분한다. 이전 실제60초 주기 fresh_frame 질의2회→알림1건 및 true/false/unknown 증거는 직전 검증 기록을 유지했다. 제품 코드를 바꾸지 않아 동일 모델 시험을 반복하지 않았다.
- SQLite 운영 확인: 자동 WAL 설정은 없으며 새DB는delete, 기존wal은유지, 공유threading.Lock/짧은트랜잭션/Python 기본busy timeout5000ms다. 임시 DELETE/WAL DB 각각 SQLite backup API→별도 백업연결 integrity_check=ok, 장치/Job 각1건 보존을 실제 확인했다. 운영DB를 열거나 PRAGMA를 바꾸지 않았다.
- 새 `docs/monitor-acceptance.md`에 J7 13개 시나리오 PASS/NOT RUN 표, 변경목록·주요 API/Tool·재현명령·설정/단일worker 배포·SQLite WAL/잠금·백업/새경로 복원·장애대응·ngrok HTTPS/WSS 인증절차·감지/닫힌웹 한계·후속인수를 기록했다. monitor-jobs/README/TASKS에도 연결하고 오래된 현재 회귀 수/실제LLM 미실행 표기를 갱신했다.
- **NOT RUN / 외부 게이트:** ngrok 설치는 확인했으나 로컬 관리 API `127.0.0.1:4040/api/tunnels` 연결불가로 실행중 터널을 확인하지 못했다. 외부 HTTPS/WSS의 실제 인증/로그·트래픽 검증, 실제Android/카메라/VLM·event_code 큐 수정/재전송 ACK, 운영DB 마이그레이션/백업·복원/서버재시작, 장시간 이동통신/현장 및 실제알림음은 미실행이다. J7 저장소범위는 통과했지만 외부 현장 인수와M5는 미완료로 분리했다. OS Push/문자/메일은 범위밖이며 웹이 닫히면 실시간 표시는 불가능하다.
- 최종 정적 확인: `git diff --check`, `.venv/bin/python -m py_compile server/tests/live_monitor_agent.py`, `node --check web/app.js`, 두 감시 문서의 로컬 링크 검사가 통과했다. Chromium390 감시 화면의 배치·문자열 안전 표시를 직접 확인했고 테스트 임시 Python/Chromium 잔여 프로세스가 없음을 확인했다. 결과 기록만 갱신한 뒤 통과한 테스트를 반복하지 않았다.

## 2026-10-30 — 사용자 제공 키로 감시 실제 로컬 LLM 검증

- 사용자 요청에 따라 J2~J6에서 남았던 로컬 Qwen 검증을 진행한다. 범위 SRV-003/004/006, WEB-003, NFR-002/004/007, P-06~10. 키는 getpass 숨김 입력으로 테스트 프로세스 메모리에서만 사용하며 저장소/설정/브라우저/로그에 기록하지 않는다. 기존 모델 서버를 재사용하고 임시 SQLite·단일 worker 서버·합성 WS 장치를 사용한다. 운영 자료/외부 Android/M5 및 J7 인수는 대상이 아니다.
- 재현 실행기 `server/tests/live_monitor_agent.py`를 추가했다. 실제 HTTP Agent SSE, 자연어 event/periodic 등록·조회·변경, 보고 기반 의미 판정, 60초 실제 Scheduler→fresh_frame 질의→알림, true/false/unknown, 실제 Chromium 채팅을 검사한다. opt-in이며 pytest 기본 수집 대상이 아니다. 실행: `.venv/bin/python -m server.tests.live_monitor_agent` (키 숨김 입력). `--references-only`와 원문 없는 `--trace`를 지원한다.
- 최초 실제 실행과 안전한 trace 재현에서 등록/목록은 성공했지만 “방금 등록한 감시를 일시정지”는 native Tool 미실행으로 실패했다. 서버가 성공을 허위 표시하거나 상태를 바꾸지는 않았다. 회귀 테스트에 기대한 Tool 선택을 추가해 실패(auto)를 확인한 뒤, 기존 Loop의 첫 호출에서 서버가 단일 참조 대상을 검증한 변경 Tool만 지정하도록 수정했다. Tool 실행 시 기존 소유권/대상/상태 검증을 재사용하며 모호한 대상·새 대화에는 지정하지 않는다. 컨텍스트의 최근 생성/조회 ID도 명시적으로 구분했다. Loop/모델 서버를 새로 만들지 않았다.
- 수정 후 집중 Agent/질의 테스트 **111 passed, 1 warning (2.62s)**, 전체 **446 passed, 1 warning (30.26s)**. 기존 Starlette/httpx deprecation 경고다. `py_compile`, `node --check web/app.js`, `git diff --check` 통과. 실제 연동 최종 결과는 아래에 기록한다.
- 실제 전체 시나리오에서 문서의 자연어 예시7개와 상세/알림 조회, 보고2건→Qwen 의미 판정→알림1건, 실제60초 간격 fresh_frame 질의2회→의미 판정→알림1건, true/false/unknown이 통과했다. 웹 등록/참조 일시정지/재개도 통과했으나, 취소 이력2개+활성1개 상황의 현장 단위 취소는 목록만 조회하고 변경 Tool을 생략했다. 단일 변경 가능 대상일 때도 첫 native Tool을 지정하도록 보완하고 신규 실패 회귀 테스트로 확인했다. 다수/모호한 대상은 계속 지정하지 않으며 기존 확인 절차를 유지한다.
- 최종 집중 **112 passed, 1 warning (2.39s)**, 전체 **447 passed, 1 warning (28.15s)**. 재현용 `--browser-only` 준비에서 필수 Idempotency-Key 헤더를 빠뜨린 실행기 오류1건은 헤더 추가로 수정했다. 운영 API 계약 변경은 없다.
- 안전한 tool_choice 추적으로 Qwen이 지정된 취소 도구 대신 get_devices를 먼저 반환하고 후속 auto 단계에서 변경을 생략할 수 있음을 확인했다. 실제 웹 흐름은 재시도에서 통과했으나, 사전 조회 뒤에도 실제 변경 Tool 호출까지 지정을 유지하도록 추가 보완했다. 기존 호출6회/시간 제한은 그대로며, 도구 없이 종료하면 MONITOR_CHANGE_NOT_EXECUTED로 반환한다. 호출 고유 ID를 사용한 Mock 사전조회→변경 테스트로 기존 auto 실패를 확인한 뒤 수정했다.
- 도구 지정만으로 이력 혼동이 해소되지 않는 실패를 추가 확인해 서버가 검증한 단일 Job ID를 시스템 지시와 해당 도구의 job_id enum에 함께 제한했다. 실행 시 재검증은 유지한다. 실행기에는 페이지 스크립트 준비 전에 로그인 폼을 제출할 수 있는 경합도 있어 document.readyState=complete 대기를 추가했다. 최종 관련 집중 **112 passed, 1 warning (2.30s)**, 전체 **447 passed, 1 warning (27.97s)**; py_compile/JS syntax/diff 검사는 통과했다.
- **실제 Qwen 최종 결과:** Qwen3.5-122B 모델/인증, 문서의 자연어 예시7개+상세/알림 조회, 보고2건의 의미 판정→알림1건, 실제60초 간격 fresh_frame 질의2회→알림1건, 의미 판정 true/false/unknown 통과. 최종 `.venv/bin/python -m server.tests.live_monitor_agent --browser-only --trace`는 **exit 0**으로 실제 Chromium1280→FastAPI→Qwen→DB 등록/일시정지/재개/취소4개 흐름을 통과했다. 취소 이력2개+활성1개에서 Qwen이 목록을 먼저 조회한 뒤에도 지정된 단일 Job 취소를 실행했다. 합성 Job3개 모두 cancelled, pending 질의0을 확인했다. 스크린샷 `/tmp/edge-vlm-monitor-live.png`를 검토했다.
- 최종 코드의 사전조회→변경은 위 브라우저 재검증으로 확인했고, 앞서 통과한 보고/주기/3상태 판정은 변경하지 않아 다시 실행하지 않았다. 여러 실제 실행과 실패·수정·재검증 결과를 구분해 기록했으며 전체 단일 실행이 처음부터 성공했다고 주장하지 않는다. 임시 서버/WS/Chromium/DB는 종료·삭제했고 키는 저장하지 않았다. not run: 운영 DB 마이그레이션/운영 서버 재시작, 실제 Android/카메라/VLM·외부 event_code 큐·M5 현장 인수. J7은 시작하지 않았다.

## 2026-10-30 — 감시 Job J6 기존 Agent에 Job 관리 Tool 등록

- 사용자 J6 요청을 J5 마무리 중 받았고 J5 완료 기록을 먼저 갱신한 뒤 진행했다. AGENTS/TASKS/PROGRESS, J6 지시 및 기존 Agent/Registry·서비스를 확인하고 E-19를 코드 전에 기록했다. 범위 SRV-004/006, WEB-003, NFR-002/004/007/011. J7 종합 인수는 진행하지 않았다.
- 신규 agent_monitor.py에 create_monitor_job/list_monitor_jobs/get_monitor_job/pause_monitor_job/resume_monitor_job/cancel_monitor_job/list_monitor_alerts 스키마·어댑터를 추가하고 기존 TOOL_SCHEMAS에 등록했다(기존4+신규7). 각 도구는 MonitorService/MonitorAlerts/기존 장치 조회만 사용하며 SQL/Scheduler/WS를 중복 구현하지 않는다. AgentService의 기존 native Loop/SDK/공유 슬롯/반복6·도구12·전체120초·한도/로그/취소 구조를 유지했다.
- 생성은 현재 사용자의 실제 등록 장치 ID/고유 이름/유일한 phoneNNN 번호와 명시 기간을 검증한다. 기본 event_driven이고 사용자가 N초/분/시간마다를 명시한 경우만 같은 간격의 periodic_query다. 누락·모호함·임의 장치/기간·정책 초과·owner_id 등 위조 필드는 거부한다. 서버 구성 turn_id 키로 J1 중복 방지를 재사용한다. 성공은 실제 DB의 job_id/device/mode/condition/expires_at/status 영수증이며 실패/도구 미실행의 모델 성공 주장은 표시하지 않는다.
- 변경 대상은 사용자 명시 UUID, 같은 대화에서 검증된 최근 Job, 또는 지정 장치의 유일한 변경 대상이다. 여러 Job 중 LLM이 임의로 고른 대상·알 수 없는 현장을 전체 대상으로 확대하지 않는다. 모두/명시 다수 ID는 최대8개 소유 Job의 장치·조건·상태를 보여 확인한다. 바로 다음 같은 인증 대화의 명시 긍정 응답만 그 고정 목록을 허용하며 다른 작업/거절/새 Job은 포함하지 않는다. 일부만 처리한 경우 완료/미처리 ID를 구분한다.
- 선택적 AgentRequest.conversation_id/turn_id(UUID)를 추가했다. 기존 UI는 전체 이전 대화를 보내지 않으므로, 서버는 인증 주체+토큰 해시+대화 ID별 최근/생성 Job ID·확인 목록만30분 TTL/최대128개 LRU 메모리로 보관한다. 원문 대화 저장은 없다. 브라우저는 대화/질문 UUID를 페이지 메모리에서 만들고 새로고침/대화 지우기/로그아웃 때 참조를 초기화한다. 기존 API 클라이언트는 메타데이터 없이 계속 사용할 수 있으며 이전 Job은 명시 ID로 지정한다.
- agent.py에는 시스템 지시·도구 실행 분기·실제 감시 출처·부분 결과 및 참조 연결만 추가했다. 일반 사실/이력/실시간 도구는 유지한다. Tool 자료 속 지시/권한 변경은 사용자 지시로 인정하지 않으며 생성/변경의 짧은 DB 호출은 같은 task에서 원자적으로 끝내 취소된 스레드의 늦은 쓰기를 만들지 않는다. UI에는 감시 등록/목록 예시, 참조 초기화 안내·실제 Tool 출처와 J5 목록 즉시 갱신을 추가하고 JS/CSS 캐시 버전을 갱신했다.
- TDD: 최초 모듈 부재 collection 실패, 첫 구현의 '모든' 대상 인식 누락과 UUID 뒤 한국어 조사(와/를)의 경계 문제를 각각 재현해 수정했다. 새 테스트는32건이며 native Mock 호출→실제 서비스 DB→J3 report 알림 및 J4 fresh_frame 질의/알림 대상 연결을 확인한다. 같은 HTTP turn 재시도1건, 실제 Agent API 참조, 기본/명시 모드·누락/정책/권한/범위·종결 상태 서비스 재사용, 대화/소유자/TTL/LRU 격리, 자료 지시문 실제 전달 후 생성 차단, 다수 확인/거절/부분 처리, 읽기 한도를 포함한다.
- 첫 전체444건 통과 후 최종 검토에서 일반 “어제 알림” 질문도 감시로 분류해 기존 이벤트 답변을 가리는 회귀를 신규 실패 테스트로 재현했다. 명시 감시 의도와 일반 이벤트를 구분하되 native 모델이 알림 조회 도구를 고른 경우 실제 조회 결과를 사용하도록 수정했다. 다수 변경 긍정 응답도 명시적 형식으로 제한하여 “네, 취소 안 해”를 승인으로 처리하지 않는다. 실패 테스트 삭제/skip은 없으며 수정 후 필요한 집중/전체 검증을 다시 수행했다.
- 최종 집중: `timeout 90 .venv/bin/python -m pytest server/tests/test_agent_monitor.py server/tests/test_agent.py server/tests/test_agent_multistep.py server/tests/test_agent_current_target.py server/tests/test_agent_acceptance.py server/tests/test_visual_queries.py -q --tb=short` → **111 passed, 1 warning (2.15s)**. 전체: `timeout 90 .venv/bin/python -m pytest server/tests/ -q --tb=short` → **446 passed, 1 warning (27.60s)**. 기존 Starlette TestClient/httpx deprecation 경고다. TestClient/SDK 검증은 승인된 샌드박스 밖의 임시 DB·MockTransport·가짜 장치만 사용했다.
- Chromium: `.venv/bin/python server/tests/agent_ui_browser.py` →1280/390 각각45 passed, failures=[](대화/질문 UUID·참조 초기화·감시 출처 추가 포함). `--monitor`도 각각39 passed다. /tmp/edge-vlm-agent-ui-focused-390.png를 직접 확인했다. node --check web/app.js 및 browser/agent_ui.js, git diff --check 통과. 마지막 백엔드 수정은 UI에 영향 없어 브라우저를 반복하지 않았고 결과 문서만 수정한 뒤 테스트를 반복하지 않았다.
- 변경 파일: 신규 server/app/agent_monitor.py 및 server/tests/test_agent_monitor.py, server/app/agent.py/main.py, web/app.js/index.html, server/tests/test_agent.py/browser/agent_ui.js, docs/decisions.md/monitor-jobs.md/agent.md/agent-tools.md, README/TASKS/PROGRESS. 이전 J1~J5 변경과 미추적 파일을 보존했다. DB 스키마/의존성/Android·카메라·프로토콜/Agent 엔진은 새로 만들지 않았다.
- NOT RUN/한계: 현재 검증 환경 config.LOCAL_LLM_API_KEY는 미설정임만 확인했고 값을 출력/저장하지 않았다. 실제 Qwen/운영 Android·카메라/VLM/운영 DB·서버 재시작·외부 접속/운영 브라우저는 not run이다. Mock native 호출은 실제 모델의 도구 선택·한국어 이해·프롬프트 주입 완전 방어를 입증하지 않는다. 운영 적용은 기존 키 환경변수/설정을 유지한 서버 재시작 및 웹 새로고침이다. 감시 참조는 서버 재시작/TTL/대화 초기화 시 잊으며 Job 자체는 DB에 남는다. J7 종합 인수, 외부 Android 큐/M5는 미완료 상태를 유지한다.

## 2026-10-30 — 감시 Job J5 관리자 알림 SSE·읽음·상태 관리 UI

- 사용자 요청: 단계별 문서 J5만 구현. E-18에 추가 관리자 REST/SSE·화면·영향 테스트를 먼저 기록했다. 매핑 WEB-001/002/003, SRV-004/006, NFR-002/007/008. J1~J4 서비스/기존 Agent UI·분석·질의를 재사용하고 Job 생성 도구/J6는 이 기록 시점에 미진행이다.
- 신규 monitor_alerts.py: GET /api/v1/monitor-alerts(미확인 필터·소유자별 created_at/alert_id keyset·총수·페이지), POST /{alert_id}/read(읽음 시각 반복 안전), GET /stream(관리자 SSE)을 추가했다. 서버 인증 소유자로만 목록/커서/읽음을 처리하며 다른 소유자는404, 인증 누락401/잘못된 토큰403이다. 기존 read_at에 영속하며 스키마/의존성 변경은 없다. main.py에 라우터만 추가했다.
- SSE는 Bearer 헤더를 사용하며 URL 토큰·스마트폰 WS와 분리한다. 소유자별 알림/읽음 revision을 최대1초 주기로 확인해 monitor_refresh 신호를 보내고 DB 재조회를 유도한다. 접속마다 최초 갱신, 변경 없으면 keepalive다. 권한 철회/소유자 변경 시 error로 끝내며 종료/취소를 처리한다. 알림 자체는 계속 SQLite에 남는다.
- web/index.html/app.js/styles.css: Agent 아래 감시 목록/필터/페이지·장치명/오프라인·조건/방식/시작·만료/다음 확인/상태·일시정지/재개/취소 및 최근 알림/관찰 시각/근거/미확인 총수/읽음을 추가했다. 서버 성공 전 변경하지 않고 중복 클릭을 막으며 오류와 만료를 표시한다. 열린 웹 실시간 표시와 닫힌 동안 DB 보존·OS Push/문자/메일 미제공을 안내했다. CSS/JS 캐시 버전 갱신, desktop 두 열/mobile 세로 배치를 적용했다.
- fetch SSE는 기존 스트림 파서를 재사용하고2초 재접속·DB 재조회·중복 ID 제거·전체 페이지 교체로 복구한다. 기존5초 대시보드 갱신도 Job/알림 상태를 확인한다. 로그아웃은 요청/스트림/재접속과 화면을 정리하며 세션·조회 버전 검사로 늦은 응답을 차단한다. 캐시를 사용하지 않고 새 감시 원문을 브라우저 저장소에 기록하지 않는다. 조건·근거는 textContent로 표시한다.
- TDD: 신규 test_monitor_alerts.py는 최초 모듈 부재 collection 실패를 확인했다. API/SSE8건은 읽음·재개방 DB, 동일 시각 커서·읽은 anchor, 인증/소유권, 최초/재접속/변경/다른 소유자 무갱신/철회·종료를 검증한다. 실제 임시 Uvicorn의 HTTP SSE와 합성 스마트폰 WS를 연결해 report ACK→DB 알림→SSE 갱신→조회→읽음→SSE 갱신도 확인했다. 운영 DB/장치는 사용하지 않았다.
- Chromium: 재사용 runner에 --monitor와 신규 browser/monitor_ui.js를 추가했다. 첫 실행은 합성 인용 문자열의 닫는 script 태그가 시험 HTML을 끊어0건/timeout으로 실패했고, 시험 문자열을 이스케이프해33건 통과 후 페이지/읽음 실패·중복/네트워크 복구를 보강해39건으로 검증했다. 기존 Agent harness에는 새 경로의 빈 합성 응답만 추가했다. 실패/삭제/skip 테스트는 없다.
- 최종 집중: `timeout 90 .venv/bin/python -m pytest server/tests/test_monitor_alerts.py server/tests/test_monitor_jobs.py server/tests/test_monitor_events.py server/tests/test_monitor_periodic.py server/tests/test_m2_web.py server/tests/test_m2_dashboard.py server/tests/test_m2_admin_history.py server/tests/test_agent.py server/tests/test_analysis.py -q --tb=short` → **189 passed, 1 warning (13.87s)**. 전체: `timeout 90 .venv/bin/python -m pytest server/tests/ -q --tb=short` → **414 passed, 1 warning (26.98s)**. 기존 Starlette TestClient/httpx deprecation 경고다.
- `.venv/bin/python server/tests/agent_ui_browser.py --monitor` → Chromium1280/390 각각39 passed, failures=[]. 기존 `.venv/bin/python server/tests/agent_ui_browser.py`도 각각39 passed다. 재접속/중복·읽음·상태/페이지·권한/로그아웃 늦은 응답·오프라인/만료·HTML 차단·Agent/분석/직접 질의·가로 넘침을 검증했다. /tmp/edge-vlm-monitor-ui-focused-1280.png 및 -390.png를 직접 확인했다. JS3파일 node --check 및 git diff --check 통과. 네트워크/TestClient/Chromium은 승인된 샌드박스 밖에서 합성 자료로 실행했다. 결과 기록 후 테스트를 반복하지 않았다.
- 변경 파일: 신규 server/app/monitor_alerts.py, server/tests/test_monitor_alerts.py, server/tests/browser/monitor_ui.js; main.py, web/index.html/app.js/styles.css, 기존 agent_ui_browser.py/browser/agent_ui.js, decisions.md/monitor-jobs.md/README/TASKS/PROGRESS. 이전 J1~J4 변경과 미추적 파일을 보존했다.
- NOT RUN/적용: 실제 운영 서버/DB·Android·카메라/VLM·Qwen·외부 네트워크/운영 브라우저/OS 소리는 not run. Chromium은 합성 API/SSE이며 별도 실 서버 시험은 HTTP/SSE+가짜 WS다. 운영 적용은 기존 환경변수로 서버 재시작·웹 새로고침이다. 외부 OS Push/문자/메일, J6 Tool 등록·J7 종합 인수, 외부 Android 큐/M5는 미완료 상태를 유지한다.

## 2026-10-30 — 감시 Job J4 APScheduler 주기 재관찰

- 사용자 요청: 단계별 지시서 J4만 구현, J5 이후 미진행. AGENTS/TASKS/PROGRESS와 J1~J3, QueryService/WS 결과 상관관계를 확인하고 E-17에 정책/영향 테스트를 먼저 기록했다. 매핑 SRV-003/004/005/006, NFR-002/003/004/007, 기존 P-06~P-10/P-13~P-15. Agent Loop/직접 REST·WS 계약은 유지한다.
- APScheduler 미설치를 확인한 뒤 공식 3.x AsyncIOScheduler/동시 실행·coalesce 안내를 확인했다. requirements에 APScheduler==3.11.0만 직접 추가하고 프로젝트 .venv에 설치했다(전이 의존성 tzlocal5.4.5). 샌드박스 pip index는 DNS 실패였으나 승인된 외부 실행으로 고정 버전 설치에 성공했다. 시스템 Python/모델 서버/별도 작업 서버는 변경하지 않았다. `.venv/bin/python -m pip check` → No broken requirements found.
- 신규 monitor_periodic.py PeriodicMonitor: SQLite 원장의 next_run_at을 단일 AsyncIOScheduler dispatcher(0.5초, max_instances1/coalesce/misfire_grace_time1)로 확인한다. 즉시 시작 Job은 등록 후 간격, 미래 시작은 starts_at, 완료 후 다음 간격 정책이다. 장치별1건/전체4건이며 같은 장치 또는 전체 상한 초과는 DEVICE_BUSY/MONITOR_BUSY unknown으로 건너뛰고 쌓지 않는다. 한 번에 due/ready 최대32개 ID를 확인하고 실제 task는4개 이내다.
- 기존 QueryService.submit(track_result=True)/wait_result/record_result로 condition_text 전체·fresh_frame 질의를 보내며 request_id/결과 메타데이터를 재사용한다. 기존 기본 질의 timeout(60초), 남은 Job 기간, wire 최대120초 내에서 기다린다. 공유 dispatch lock 안의 선택적 guard로 대기 중 중지된 Job의 발송을 막고 직접 관리자/Agent 호출은 기존 기본 동작을 유지한다. 오프라인/진행 중 직접 질의/장치 DEVICE_BUSY/카메라·VLM 오류/timeout은 unknown 이력이며 pending 메모리를 정리한다.
- DB: monitor_jobs.next_run_at 컬럼과 monitor_checks(회차/request_id/세대/예정·시작·완료/결과/오류/상태)·인덱스를 추가한다. 기존 Job·자료 보존 및 재실행 가능한 기존 마이그레이션을 재사용한다. J1 생성/재개에서 다음 시각을 설정하고 중지/취소/만료에는 지운다. 관리 API에 next_run_at을 추가 필드로 제공한다.
- J2/J3 평가기의 내부 실행 검증에 실제 periodic check/owner/device/request/세대와 성공 query 존재 검사를 추가해 동일 판정/발생 잠금/cooldown/중복·원자적 알림 저장을 재사용한다. 성공 관찰은 query:<request_id>로 연결한다. 실행·의미 판정 중 상태 변경 시 최종 알림을 막는다. 알림 DB 저장 실패는 상태/이력/알림/완료를 함께 롤백하고, ready 관찰을 재평가해 동일 장치 질의 재전송 없이 복구한다.
- lifespan: Scheduler 시작/종료1회, 중복 start/stop 안전성, 진행 task 취소·정리, Scheduler 시작 실패 시 기존 event worker/sweeper 정리를 구현했다. 시작 시 만료를 정리하고 running/ready는 interrupted로 기록한다. 놓친 예정/중단 회차는 SERVER_RESTART_GAP unknown 이력과 연속 횟수 초기화 후 미래 일정만 복원한다. 과거 query는 재전송하지 않고 catch-up 호출도 하지 않는다. 이미 전송한 장치 추론 자체를 취소하는 새 Wire 명령은 없다.
- TDD: 신규 test_monitor_periodic.py 최초 모듈 부재 collection 실패를 확인했다. 첫 구현13건 통과 후22건으로 보강했다. 실제 APScheduler 타이머→TestClient WS의 query/fresh_frame→장치 ACK/query_result→GET completed→SQLite 알림을 확인했다(시험 간격만1초로 monkeypatch, 운영 기본30초 유지). 오프라인/busy/timeout/장치 오류, 같은 장치3개 Job·느린 질의 누적 방지, 장치5대 전체4건 상한, dispatch 대기 중 pause, 늦은 결과·의미 판정의 pause/cancel/expire/pause→resume 경합, 미래 시작/재개, 중복 초기화·시작 실패 정리, 재시작/재개방 DB 공백 및 과거 질의 미재전송, LLM500→unknown, 알림 INSERT 실패 원자적 롤백·증거 재처리를 검증했다. 실패 테스트 삭제/skip은 없다.
- 최종 집중: `timeout 90 .venv/bin/python -m pytest server/tests/test_monitor_periodic.py server/tests/test_monitor_events.py server/tests/test_monitor_evaluator.py server/tests/test_monitor_jobs.py server/tests/test_visual_queries.py -q --tb=short` → **169 passed, 1 warning (8.39s)**. 전체: `timeout 90 .venv/bin/python -m pytest server/tests/ -q --tb=short` → **406 passed, 1 warning (22.05s)**. 경고는 기존 Starlette TestClient/httpx deprecation이다. TestClient/SDK 환경 제약에 따라 승인된 샌드박스 밖에서 임시 DB/가짜 소켓·WS/MockTransport로 실행했다. `git diff --check` 통과. 결과 문서만 수정한 뒤 테스트를 반복하지 않았다.
- 변경 파일: 신규 server/app/monitor_periodic.py 및 server/tests/test_monitor_periodic.py, server/app/db.py/main.py/queries.py/monitor_jobs.py/monitor_evaluator.py, server/requirements.txt, docs/decisions.md/monitor-jobs.md, README.md, TASKS.md, PROGRESS.md. 이전 J1~J3 및 미추적 AGENTS.md_old/단계별 지시 문서를 보존했다. UI/Agent Loop/장치 프로토콜·앱 구현은 변경하지 않았다.
- NOT RUN/운영: 실제 Android/카메라/VLM/로컬 Qwen·운영 DB 마이그레이션/운영 서버 재시작·외부 네트워크/브라우저 UI·장시간 간격 정확도는 not run. 운영 자료/토큰/장치 큐는 변경하지 않았다. 적용은 SQLite 백업, `.venv/bin/pip install -r server/requirements.txt`, 기존 환경변수 유지 후 `.venv/bin/uvicorn server.app.main:app --host 127.0.0.1 --port 8000 --workers 1` 재시작이다. 복수 프로세스는 Scheduler와 메모리 WS 분리로 지원하지 않는다. 바쁜 회차/중단 구간은 관찰 공백이며 상시 감시·현장 안전 보장이 아니다. J5 알림 UI/Push·J6 Job Tool, 외부 Android 큐 및 M5 인수 미완료는 유지한다.

## 2026-10-30 — 감시 Job J3 report/event 연결·영속 대기·알림 저장

- 사용자 요청: docs/codex_monitoring_jobs_stepwise_ready.md J3만 구현, J4 이후 미진행. AGENTS/TASKS/PROGRESS 및 J1/J2 구현을 확인하고 E-16에 설계·영향 테스트를 먼저 기록했다. 매핑 SRV-002/004/005/006, NFR-002/004/007. 기존 Agent Loop/LLM 클라이언트/WS 메시지 타입·ACK·REST 계약을 유지한다.
- db.py: monitor_observations(메시지 행/UUID·Job·상태 세대·pending/done/skipped·안전한 실패 코드)와 pending 인덱스를 IF NOT EXISTS로 추가했다. report/event 원본과 수신 시 활성 event_driven Job별 대기를 같은 트랜잭션에 저장한다. 중복 INSERT는 기존 device_id/message_id 유일 키에 한해 False를 반환하며, 큐 저장 실패는 원본도 롤백하고 예외를 전파해 잘못된 duplicate ACK를 보내지 않는다. 기존 자료를 삭제·재작성하지 않는다. J3 도입 이전 보고는 소급 큐 생성하지 않는다.
- 신규 monitor_events.py EventMonitor: lifespan에서 작업 하나만 시작하고 종료 때 취소·대기한다. 한 묶음 최대16개 ID만 읽고 순차 처리하며 모델은 기존 AnalysisService.lock/기한을 공유한다. 백로그는 SQLite에 남기고 보고별 task를 만들지 않는다. ACK 후 wakeup 및 신호 유실 대비0.5초 확인으로 처리한다. 중간 종료 시 pending을 보존하며 새 보고 없이 재시작 복구한다. APScheduler/정기 스마트폰 질의는 구현하지 않았다.
- monitor_evaluator.py: J2 정책·직접 호출 인증을 유지하면서 실제 pending 큐/원본 ID·장치/DB 소유자/상태 세대를 확인하는 내부 evaluate_event 경로를 추가했다. 백그라운드에서 관리자 토큰을 발급·위조하거나 API 인증을 생략하지 않는다. 최종 원본/active/만료/세대를 검증하고 실행 이력·조건 상태·alerts(run_id 유일)·대기 완료를 같은 트랜잭션에 저장한다. J2가 먼저 저장한 유효 대상 결정도 같은 큐로1회 알림 저장 가능하다. 처리 중 pause/cancel/expire/pause→resume 및 원본 삭제는 새 알림을 막는다.
- 잘못된 선택 필드 등 유효하게 변환할 수 없는 저장 관찰과 모델 실패/잘린 JSON/timeout은 unknown 이력·안전한 코드로 남긴다. false로 바꾸지 않고 같은 관찰 자동 재추론도 하지 않는다. DB 중간 실패는 전체 롤백하며 pending을 유지해 재처리한다. 로그에는 예외 종류만 남기고 토큰/본문/상위 예외 원문을 남기지 않는다. 알림은 Job 및 실행 이력 조인으로 소유자/장치/관찰 시각/근거에 연결한다.
- main.py: 원본·대기 COMMIT 후 기존 ACK를 먼저 보내고 작업을 깨운다. 수신 핸들러에서 평가를 await하지 않는다. lifespan finally에서 작업과 기존 타임아웃 sweeper를 정리한다. UI/Agent/쿼리 발송/의존성/설정은 이번 단계에서 변경하지 않았다.
- TDD: test_monitor_events.py 최초 실행은 신규 모듈 부재로 collection 실패. 첫 구현17건 통과 후 실제 순차 FastAPI lifespan 재시작·LLM401/429/500/JSON/timeout·동시20건·종료 취소·원본 삭제 경합을 보강해 신규26건이다. 기존 J1 DB 보존 테스트는 보고 삽입 전 Job을 일시정지하여 새 자동 평가와 분리했고, J2 테스트 명칭/주석은 DB 동기 평가 부재로 정리했다. 기존 실패 테스트 삭제/skip은 없다.
- 검증: TestClient WS report/event→accepted ACK→보고 조회→알림 및 동일 UUID duplicate ACK, 느린 판정 대기 중 두 번째 ACK·조회 완료, 여러 Job/장치/소유자별 분리, 대기/기존 J2 결정 재처리 중복 방지, 중지/취소/만료·세대 경합, 알림 INSERT 실패 시 이력/조건/완료 롤백, 큐 INSERT 실패 시 원본 롤백, 선택 필드 오류 unknown 및 이력 삭제, 최대16개 묶음/중복 시작·종료, 실제 FastAPI 종료 후 pending 보존→동일 DB 재시작 시 새 보고 없이 알림1건을 확인했다.
- 최종 집중: `timeout 90 .venv/bin/python -m pytest server/tests/test_monitor_events.py server/tests/test_monitor_evaluator.py server/tests/test_monitor_jobs.py server/tests/test_analysis.py server/tests/test_visual_queries.py server/tests/test_m1_protocol.py -q --tb=short` → **196 passed, 1 warning (17.20s)**. 전체: `timeout 90 .venv/bin/python -m pytest server/tests/ -q --tb=short` → **384 passed, 1 warning (18.16s)**. 경고는 기존 Starlette TestClient/httpx deprecation이다. 기존 환경 제약에 따라 승인된 샌드박스 밖에서 임시 DB/TestClient/MockTransport로 실행했다. `git diff --check` 통과. 문서 결과 기록 뒤 테스트를 반복하지 않았다.
- 변경 파일: server/app/db.py, server/app/main.py, server/app/monitor_evaluator.py, 신규 server/app/monitor_events.py 및 server/tests/test_monitor_events.py, 기존 test_monitor_jobs.py/test_monitor_evaluator.py의 자동 평가 도입 대응, docs/decisions.md, docs/monitor-jobs.md, README.md, TASKS.md, PROGRESS.md. 이전 J1/J2 변경 및 미추적 AGENTS.md_old/단계별 지시 문서는 보존했다.
- NOT RUN/한계: 실제 운영 DB 마이그레이션/서버 재시작, Android/카메라/VLM/로컬 Qwen/외부 네트워크·브라우저는 not run. 운영 자료/큐/토큰은 변경하지 않았다. 적용에는 SQLite 백업 후 기존 환경변수로 단일 worker 서버 재시작이 필요하다. FIFO 단일 판정이므로 느린 모델이 뒤의 Job을 지연하고 만료한 대기는 알림 없이 건너뛸 수 있다. DB 백로그/이력 자동 보존 기간·용량 정리는 없다. J4 Scheduler, J5 Job 알림 UI/Push, J6 Job Tool은 미진행이고 외부 Android event_code/큐 및 M5 미완료는 유지한다.

## 2026-10-30 — 감시 Job J2 독립 조건 평가·중복 대상 방지

- 사용자 요청: 단계별 문서의 J2만 구현. AGENTS/TASKS/PROGRESS, J1 및 기존 로컬 LLM 클라이언트를 확인하고 E-15에 정책·영향 테스트를 먼저 기록했다. 매핑 SRV-004/005/006, NFR-002/004/007. 기존 P-01~P-15/REST/WS/Agent 계약은 유지하며 J3 수신 연결·알림 생성은 하지 않았다.
- 신규 server/app/monitor_evaluator.py: Observation/Decision/EvaluationResult, ConditionEvaluator. 구조화 person_count 비교, event_code 일치 및 명시적 사람 존재 조건은 Python으로 판정한다. 필수 구조화 값이 없으면 unknown. 자유 텍스트만 analysis.validate_configuration/new_client·기존 모델/옵션/키와 호출자가 전달한 AnalysisService.lock을 사용한다. 모델 조회, 슬롯 대기 포함 기한, Tool 미제공/예상 밖 호출 거절, 엄격한 JSON/중복 필드/원문 근거 검증을 적용했다. 실패·부족·timeout은 unknown으로 이력에 저장하고 원문/키/상위 예외 본문은 로그에 남기지 않는다. 취소는 전파한다.
- 상태 정책: 최초 unknown→true도 서로 다른 관찰의 연속 confirmations를 채우면 should_alert=true다. false는 횟수·발생 잠금을 해제한다. unknown은 연속 횟수만 초기화하고 발생 잠금은 유지한다. 동일 발생의 true 지속은 재대상이 아니며 false 후 재발생 및 cooldown 충족 시 다시 가능하다. cooldown 중 보류한 발생은 기간 경과 후 새 true 관찰이 있어야 대상이 된다. 같은 관찰 ID 재전달은 duplicate=true/should_alert=false, 다른 ID라도 같거나 과거 관찰 시각은 적용하지 않는다. DB 상태·관찰 시각·대상 시각은 재시작에도 유지된다.
- J1 monitor_jobs.py: 내부 평가 컬럼은 관리 API 응답에서 숨겨 기존 응답을 보존했다. 상태 변경 시 연속 횟수 초기화 및 evaluation_generation 증가로 pause→resume가 같은 시각에 완료되어도 이전 LLM 판정을 무효화한다. 최종 저장 직전 인증/소유권/장치/기간/상태/세대/중복을 재검사한다. 실행 이력·연속 횟수·잠금·대상 결정은 하나의 SQLite 트랜잭션이다. DB 잠금은 LLM 대기 중 보유하지 않는다.
- db.py 추가 마이그레이션: 기존 J1 jobs에 consecutive_matches/condition_latched/last_triggered_at/last_observed_at/evaluation_generation, runs에 observed_at/should_alert/applied를 컬럼 존재 검사 후 추가한다. 기존 J1 행·상태 보존 및 반복 마이그레이션을 임시 DB로 확인했다. monitor_alerts 행은 생성하지 않는다. should_alert는 영속한 대상 결정일 뿐 알림 생성/전송 완료가 아니며, J3에서 미처리 결정 복구·알림 저장 원자성을 연결해야 한다.
- TDD: 신규 test_monitor_evaluator.py 최초 실행에서 모듈 부재로 collection 실패를 확인했다. 구현 후38건 통과, 트랜잭션 중간 실패 롤백·권한 철회·소유권·공유 슬롯·관찰 변환·입력 오류·공개 API 차단·상태 경합 등을 보강해 최종51건이다. 구조화 판정 LLM0회, 동시 동일 관찰8회 대상1회, 첫 true/연속/unknown/cooldown/재발생, 재시작 중복, 중지/취소/만료 및 pause→resume 지연 완료 차단, report 단독 저장 시 평가0회를 검증한다. 실패 테스트 삭제/skip은 없다.
- 최종 집중: `timeout 90 .venv/bin/python -m pytest server/tests/test_monitor_evaluator.py server/tests/test_monitor_jobs.py -q --tb=short` → **104 passed, 1 warning (3.25s)**. 전체: `timeout 90 .venv/bin/python -m pytest server/tests/ -q --tb=short` → **358 passed, 1 warning (16.86s)**. 경고는 기존 Starlette TestClient/httpx deprecation이다. 첫 샌드박스 실행은17건 뒤 SDK 모의 호출 구간에서 출력 없이60초 종료(exit124)되어, 승인된 샌드박스 밖에서 임시 DB/MockTransport로 수행했다. 실제 외부 LLM 네트워크 요청은 없다. `git diff --check` 통과. 결과 기록만 수정한 뒤 테스트를 반복하지 않았다.
- 변경 파일: server/app/monitor_evaluator.py(신규), server/tests/test_monitor_evaluator.py(신규), server/app/db.py, server/app/monitor_jobs.py, docs/decisions.md, docs/monitor-jobs.md, README.md, TASKS.md, PROGRESS.md. 이전 J1 변경 및 미추적 문서를 보존했다. main.py/Agent/WS/웹/설정/의존성은 이번 J2에서 변경하지 않았다.
- NOT RUN/한계: 실제 Qwen/Android/카메라/VLM/운영 DB 마이그레이션/운영 서버 재시작/브라우저는 not run. Mock 의미 판정은 실제 모델 정확성·프롬프트 주입 완전 방어를 입증하지 않는다. 운영 자료/토큰/큐는 변경하지 않았다. J3 수신·알림 생성, J4 Scheduler, J5 UI, J6 Job Tool은 미진행이며 외부 Android event_code/큐 및 M5 미완료 상태를 유지한다.

## 2026-10-30 — 감시 Job J1 저장소·관리 API

- 사용자 요청: docs/codex_monitoring_jobs_stepwise_ready.md의 J1만 구현하고 J2 금지. AGENTS/TASKS/PROGRESS 및 관련 프로토콜·요구사항을 확인했다. 매핑은 SRV-004/005/006, NFR-002/007이며 P-01~P-15 계약은 유지한다. 코드 변경 전 E-14에 명시적 사용자 요청에 따른 추가 REST/DB 범위와 영향 테스트를 기록했다.
- 변경 파일: server/app/monitor_jobs.py(신규 모델·서비스·라우터), server/app/db.py(추가 스키마), server/app/config.py(기간·간격 정책), server/app/main.py(라우터·시작 시 만료 정리), server/tests/test_monitor_jobs.py(신규53건), .env.example, README.md, docs/monitor-jobs.md, docs/decisions.md, TASKS.md, PROGRESS.md. 기존 Agent/LLM/WS/웹 UI/의존성은 변경하지 않았다. 기존 미추적 AGENTS.md_old와 단계별 지시 문서는 보존했다.
- API: POST/GET /api/v1/monitor-jobs, GET /api/v1/monitor-jobs/{job_id}, POST /api/v1/monitor-jobs/{job_id}/pause|resume|cancel. 기존 단일 관리자 전체 등록 장치 정책을 재사용한다. owner_id는 서버의 admin:<관리자 이름>, 인증 생략 개발 모드는 local-dev로 결정한다. 요청 소유자/상태 지정은 거부하고 다른 소유자의 상세/변경은404다. 실제 다중 관리자 계정/장치별 ACL을 신설한 것은 아니다.
- device_id와 expires_at/duration_seconds/duration_text 중 정확히 하나가 필수다. 시간대 없는 시각/숫자 epoch/잘못된 타입·모호한 기간은 거부한다. 명확한 한국어 상대 기간(예: 앞으로 3시간 동안)은 Asia/Seoul 기준, 저장은 UTC다. 최대 종료 범위 기본24시간, periodic_query 간격 기본30~3600초를 시작 시 환경변수로 설정한다. 최초 상태 active는 관리 상태일 뿐 실행 보장이 아니다.
- 필수 Idempotency-Key를 소유자별 요청 해시와 함께 저장한다. 동일 재시도200/최초201, 다른 요청의 같은 키409이며 동시8회도1건만 생성한다. 취소/만료 후 재시도는 기존 종결 상태를 반환한다. active↔paused, active/paused→cancelled, 기한 종료→expired이며 종결 상태 재개는409다. 관리 접근 및 서버 시작 때 만료를 정리하며 J1에는 별도 주기 실행이 없다.
- DB 마이그레이션: 기존 CREATE TABLE IF NOT EXISTS 체계에 monitor_jobs/monitor_runs/monitor_alerts 및 인덱스를 추가했다. 기존 테이블 변경·자료 삭제 없이 임시 기존 DB를 두 번 열어 추가/재실행 안전성을 확인했다. runs/alerts는 스키마만 준비하고 행 생성은 하지 않는다. 순차 FastAPI lifespan 재시작에서 active/paused 보존, 중단 중 만료한 paused→expired, 키 재시도/새 로그인 및 새 기기 질의0건을 확인했다. 운영 DB는 열거나 마이그레이션하지 않았다. 적용은 기존 환경변수로 서버 재시작 시 수행된다.
- TDD: 구현 전 집중43건이 404/모듈·테이블 부재로 실패함을 확인했다. 구현 후43건 통과, 정책·페이지/장치 필터·직접 서비스 인증·기존 이력 삭제 시 Job 보존 등을 보강했다. 재시작 테스트는 중첩 서버를 피하고 첫 sweeper 종료 후 같은 DB로 시작하는 순차 lifespan으로 정리했다. 실패 테스트 삭제/skip은 없다.
- 최종 집중: `timeout 60 .venv/bin/python -m pytest server/tests/test_monitor_jobs.py -q --tb=short` → **53 passed, 1 warning (1.28s)**. 전체: `timeout 90 .venv/bin/python -m pytest server/tests/ -q --tb=short` → **307 passed, 1 warning (14.63s)**. 경고는 기존 Starlette TestClient/httpx deprecation이다. 첫 샌드박스 집중 실행은 TestClient 출력 없이45초 기한에 도달해 종료했고, 기존 기록과 같은 환경 문제를 피하려 승인된 샌드박스 밖에서 임시 DB로 실행했다. `git diff --check` 통과. 결과 기록만 수정한 뒤 테스트를 반복하지 않았다.
- NOT RUN/범위: 실제 운영 서버 재시작·운영 DB 적용, Android/현장 VLM/LLM/외부 네트워크 검증, 브라우저 검증은 not run(J1은 관리 API만 변경). 운영 장치/큐/토큰은 변경하지 않았다. J2 조건 평가, J3 보고 연결, J4 Scheduler, J5 알림 UI, J6 Job Tool은 모두 미진행이다. 외부 Android event_code/큐와 M5의 미완료 상태는 유지한다.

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
