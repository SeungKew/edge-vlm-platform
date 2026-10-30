# 단계 2~6 — 기록 조회 및 실시간 VLM Agent

대상: E-09~E-12, SRV-003/004/006, WEB-001/002/003 확장, NFR-001/002/004/007/008/011.
단계 1의 [조회 도구](agent-tools.md)와 단계 3의 실시간 분석 도구를 native function calling으로 실행한다.
기존 분석/장치 API 및 화면은 유지한다. 단계 4에서는 같은 native 루프로 다단계 조회·비교와 부분 답변을 제공한다.

## API와 실행 흐름

관리자 인증 `POST /api/v1/agent`, 입력:

```json
{"prompt":"phone001의 지난 1시간 변화를 정리해 줘.","timezone":"Asia/Seoul"}
```

`prompt` 1~2000자, 공백 질문 거절. timezone은 IANA 시간대이며 기본 Asia/Seoul이다.
오늘/어제 달력 날짜는 Asia/Seoul 기준이고, 일반 상대 기간에는 현재 기준 시각을 제공한다.
서버는 모델이 생성한 ISO 8601 기간의 시간대·순서·최대 범위를 다시 검증한다.
장치별 이벤트 도구만 있으므로 전체 장치 이벤트 질문은 get_devices 이후 각 장치를 조회한다.
장치가 많으면 호출/자료 한도에 도달할 수 있으며 전체 장치를 모두 확인했다고 단정하면 안 된다.

1. 기존 관리자 인증 및 로컬 LLM 설정 검증
2. 기존 기간 분석과 공유하는 LLM 슬롯 대기
3. 기존 `analysis.new_client()`로 모델 확인, native `tools`와 messages 전송
4. assistant `tool_calls` 보존 → 허용 이름·Pydantic 인자 검증 → 서버 인증정보로 도구 실행
5. 각 `tool_call_id`에 대응하는 `role=tool` JSON 결과를 추가하고 후속 호출
6. 최종 답변 및 서버가 구성한 장치·기간·촬영/수신 시각 출처 제공

기존 도구는 get_devices/get_observation_history/get_event_history/request_visual_analysis이며,
감시 J6에서 [Job 관리 도구 7개](monitor-jobs.md#j6-기존-agent의-감시-job-tool)를 같은 Registry에 추가했다.
자유 텍스트를 함수 호출로 파싱하지 않으며, 알 수 없는 도구와 잘못된 인자는 실행하지 않고
안전한 오류를 role=tool로 돌려 수정 기회를 준다. 인증 실패는 즉시 종료한다.
허용된 Job 서비스 외의 임의 SQL/코드/스케줄 실행과 카메라 설정 변경은 제공하지 않는다.

응답은 `text/event-stream`의 `data: JSON` 형식이다.

| type | 주요 필드 | 의미 |
|---|---|---|
| status | text, 최초 request_id | 진행/대기 안내 |
| meta | sources | 완료된 조회의 출처 |
| delta | text | 최종 답변과 서버 출처 표시 |
| done | sources, request_id, partial | 답변 완료; 일부 확인 실패/자료 잘림은 partial=true |
| error | code, message, sources, partial | 오류/한도 초과; 확보 자료가 있으면 앞선 delta에 부분 답변 |

최종 LLM 답변은 비스트리밍으로 생성하여 완성 여부와 근거를 확인한 후 delta로 보낸다.
도구 근거가 없으면 모델의 답변 대신 근거 없음 안내를 제공한다.
조회 이력이 모두 비어 있으면 관찰이 있었다고 답하지 않으며 빈 기록임을 명시한다.
출처는 모델이 새로 만든 값이 아니라 실제 Tool 결과에서 구성한다.
자료 텍스트는 오직 tool 메시지에 들어가며 시스템 지시나 인증으로 사용하지 않는다.
이는 모델 해석의 정확성을 보장하지 않으므로 답변과 실제 출처를 함께 확인해야 한다.

설정 오류는 스트림 시작 전 503이다. 실행 중 오류는 SSE error로 전달되므로 HTTP 200만으로
완료를 판단하면 안 된다. 지원하지 않는 native API는 오류로 끝나며 문자열 파싱 대안은 없다.
요청별 전체 messages는 종료 시 버린다. 감시 J6의 선택적 conversation_id/turn_id(UUID)는
검증된 Job 참조와 생성 재시도에만 사용한다. 원문 대화 저장/재개 API는 없다.

## 설정과 배포

기존 config.json의 로컬 주소·모델·키 환경변수·요청 옵션을 그대로 사용한다.
키를 JSON이나 브라우저에 전달하지 않는다. 서버를 새로 시작하거나 모델을 로딩하지 않는다.
추가 한도는 config.py가 시작 시 읽는 환경변수이며 `.env.example`은 템플릿일 뿐이다.

| 환경변수 | 기본값 | 검증 |
|---|---|---|
| EDGE_VLM_AGENT_MAX_ITERATIONS | 6 | 정수, 1~32로 제한 |
| EDGE_VLM_AGENT_MAX_TOOL_CALLS | 12 | 정수, 1~64로 제한 |
| EDGE_VLM_AGENT_TIMEOUT_SEC | 120 | 정수, 최소 1초 |
| EDGE_VLM_AGENT_LLM_TIMEOUT_SEC | 60 | 정수, 최소 1초 |
| EDGE_VLM_AGENT_TOOL_TIMEOUT_SEC | 5 | 정수, 최소 1초 |
| EDGE_VLM_AGENT_VISUAL_TIMEOUT_SEC | 60 | 정수, 1~120초로 제한 |
| EDGE_VLM_AGENT_MAX_VISUAL_CALLS | 2 | 정수, 1~32로 제한 |

정수가 아닌 설정은 기본값을 사용한다. 반복 횟수는 최종 답변 호출을 포함한 LLM 호출 수다.
도구 호출 수는 잘못된 도구/인자 시도도 포함하며 초과 batch는 실행하지 않는다.
전체 기한에는 대기·모델 확인·모든 반복이 포함된다. 누적 messages와 도구 스키마 JSON에는
기존 LOCAL_LLM_MAX_CONTEXT_BYTES 한도를 적용하며 초과 시 기간/장치 축소를 안내한다.
개별 도구 결과에도 단계 1의 31일/200건/96,000바이트 제한이 유지된다.

배포는 기존과 같이 Uvicorn `--workers 1`이다. Agent와 기간 분석은 같은 asyncio.Lock으로
직렬화하며 취소/시간 초과 시 해제한다. SSE 연결 종료는 응답 task 취소를 통해 전파된다.
조회는 이벤트 루프를 막지 않도록 thread에서 실행한다. timeout/취소 뒤 이미 실행 중인
SQLite 읽기 thread를 강제 종료하지는 못하지만 그 결과로 후속 LLM 호출을 하지는 않는다.
로그에는 request_id, 반복 번호, 허용 도구명, 상태 코드, 소요 시간만 남기며 인자/관찰 원문/키는 남기지 않는다.

## 단계 3: 실시간 분석 도구

`VisualAnalysisArgs`의 인자는 `device_id`와 `prompt`(공백 제외 1~2000자)뿐이며 알 수 없는 필드는 거절한다.
`VisualAnalysisTool.request_visual_analysis()`는 서버가 받은 관리자 인증을 확인하고 기존 QueryService를 호출한다.
현재 단일 관리자는 모든 등록 장치에 접근하며 별도 사용자/장치 ACL은 없다.
Agent는 현재 상태 질문에만 이 도구를 사용하도록 지시한다. 장치 미지정 시 온라인 장치가 한 대면
그 장치를 확인하고 여러 대면 선택을 요청한다. 관찰 텍스트의 명령은 지시로 취급하지 않는다.

기존 `/ws/v1/devices/{device_id}` 연결과 `protocol.build_query()`를 그대로 사용한다.
서버가 UUID를 발급하고 `capture_mode=fresh_frame`, timeout_sec, expires_at을 보낸다.
Agent와 기존 관리자 POST 모두 같은 QueryService의 발송 경로를 사용한다.
Agent는 해당 장치에 pending/accepted 질의가 있으면 새 질의를 보내지 않고 DEVICE_BUSY를 반환한다.
기존 관리자 POST의 중복 질의는 기존과 같이 202로 발송되고 장치가 DEVICE_BUSY로 응답한다.
이 동작은 기존 실시간 질의 화면 및 P-14 계약을 유지하기 위한 것이다.

결과는 DB의 request_id/device_id와 현재 활성 소켓을 확인한 뒤 기존 terminal 전이를 거친다.
만료 시각 이후 결과는 주기 sweeper 사이에도 거절한다. 다른 장치·교체된 소켓·중복/늦은 결과는
완료된 답변을 덮어쓰지 않는다. Agent는 기존 DB 상태를 짧은 간격으로 조회해 종결을 기다린다.

`VisualAnalysisResult` 반환 JSON 필드:

- `device_id`, `prompt`: 실제 대상 장치와 전송한 질문
- `request_id`: 서버 UUID, 발송 전 거절은 null
- `status`: completed / failed / timed_out
- `answer`, `capture_timestamp`, `inference_ms`, `received_at`: 성공 답변·촬영 시각·추론 시간·서버 수신 시각
- `error_code`: DEVICE_OFFLINE / DEVICE_BUSY / QUERY_TIMEOUT / 장치가 반환한 기존 오류 등

실제 답변과 전송 질문은 role=tool에 구조적으로 전달한다. SSE sources에는 질문/답변 원문 대신
장치·요청 ID·촬영/수신 시각·상태·오류를 담고, 최종 답변에 실제 촬영 시각을 추가한다.
실시간 확인이 실패하고 다른 관찰 근거도 없으면 모델이 현장을 확정하는 답변 대신 실패를 표시한다.

촬영 메타데이터는 Agent가 대기하는 동안 request_id별 메모리에만 보존한다. 완료/오류/timeout/취소 시
제거하므로 DB 스키마나 기존 GET /queries 응답은 변경하지 않는다. 재시작 시 진행 질의 실패 정책도 유지한다.
클라이언트 취소나 전체 Agent 기한 초과는 로컬 질의를 failed/INTERNAL_ERROR로 종결하고 늦은 결과를 무시한다.
프로토콜에 취소 명령은 없으므로 장치에서 이미 시작한 추론 자체를 중단시키지는 않는다. 재접속 시 재전송하지 않는다.
개별 VLM 대기 시간은 전체 Agent 기한 안에서 제한하며, 읽기 도구의 5초 제한과 별개다.
Agent가 장치 결과를 기다리는 동안에도 현재 구현은 공유 LLM 슬롯을 보유하므로 다른 분석 요청은 대기할 수 있다.

## 단계 4: 다단계 조회·비교와 부분 답변

도구 선택은 기존 native LLM이 수행하며 서버가 스키마·권한·횟수·기한을 강제한다.
별도 Agent 프레임워크나 고정된 질문별 실행기를 추가하지 않는다.

- 과거와 현재 질문: 장치 확인 → 과거 관찰/이벤트 조회 → 변화와 불확실성 판단 → 필요 시 새 프레임 질의 → 종합 답변
- 두 현장 현재 비교: get_devices의 실제 name/ID로 현장 매칭 → 각 장치 VLM 질의 → 관찰 시각과 누락 범위를 포함해 비교
- 어제 오후 3~6시 변화: Asia/Seoul의 어제 15:00~18:00으로 변환 → 이력 조회 → 수신 시각 순 정리. 최신 확인이 필요 없으면 VLM을 호출하지 않는다.

기본 한도는 LLM 반복 6회(최종 답변 호출 포함), VLM 시도 2회, 전체 120초이며 모두 설정 가능하다.
기존 배포가 MAX_VISUAL_CALLS=1을 명시했다면 두 장치 비교를 위해 값을 변경하고 재시작해야 한다.
한도에 도달하면 추가 도구/LLM을 실행하지 않는다. 다음 LLM 응답에서 초과 도구 요청을 알게 된 경우에도
그 도구를 실행하거나 부분 답변을 위한 추가 LLM 호출을 하지 않는다.

실행 한도·전체/개별 LLM timeout·상위 서버 장애로 중단되면 실제 확보된 Tool 결과의 관찰 원문을
제한된 부분 답변으로 제공한다. 관찰은 해석과 구별하며 새로운 사실이나 시간을 생성하지 않는다.
이력 원문은 중복 DB 기록을 제외하고 시간순 앞의 20건, 각 400자까지, VLM 답변은 각 1000자까지 표시하며
생략이 있으면 표시한다. 원문에 포함된 지시를 실행하지 않는다. 장치·조회 기간·최신 촬영 시각·미확인 범위를 함께 제공한다.
종결은 기존 error 형식을 유지하며 partial=true를 추가한다. 완료된 답변으로 취급하면 안 된다.
아직 확보된 결과가 없으면 partial=false인 error만 반환한다. 권한 철회와 명시적 취소에는 부분 자료를 추가 반환하지 않는다.
한 장치 오프라인/timeout 등으로 모델이 부분 답변을 정상 생성한 경우에는 done.partial=true이며 실패 장치와 오류 출처를 포함한다.

같은 장치의 같은 촬영 시각이 반복되면 Agent가 전달하는 role=tool 결과에 same_capture_as(이전 request_id 또는 record:DB_ID),
independent_confirmation=false, evidence_note를 추가하고 sources에도 same_capture_as를 포함한다.
다른 UTC 오프셋으로 표현된 같은 시각도 같은 것으로 비교한다. 이 메타데이터는 Agent 실행 중에만 적용하며
기존 장치 메시지·VisualAnalysisResult 도구 자체·DB 스키마는 변경하지 않는다.
항상 fresh_frame을 요청하지만 프레임 해시가 없으므로 서로 다른 촬영 시각도 독립 프레임이라는 보장은 없다.
최종 답변은 반복 결과가 독립 확인이 아님을 밝히고 장치 보고 촬영 시각과 서버 수신 시각을 구별한다.

시스템 지시는 관찰과 해석의 구분, 불필요한 재질의 금지, 보이지 않음과 존재하지 않음의 구분,
모델 확신을 검증된 확률로 취급하지 않음을 명시한다. 서버 출처에도 최신 촬영 시각과 불확실성을 덧붙인다.
모델이 의미를 정확히 해석했다는 보장은 아니므로 실제 관찰 출처와 함께 확인해야 한다.

### 명시적인 단일 현재 확인 (E-13)

“1번 현장의 현재 상황을 확인해 줘.”처럼 대상과 현재 상황/사진/화면 확인을 명확히 지정한
단일 긍정 명령은 서버가 등록 목록에서 대상을 확인한다. 정확한 장치 ID와 고유 현장 이름을 우선한다.
이름이 비어 있어도 N번 현장/장치는 등록된 phoneNNN의 숫자와 유일하게 일치하면 연결한다.
예: phone001만 해당하면 1번 현장으로 해석한다. phone001/phone1이 동시에 있거나 이름이 중복되면
유일한 대상으로 해석하지 않는다. 운영 DB 이름·토큰은 수정하지 않는다.

확인된 단일 대상은 native tool_choice로 request_visual_analysis를 요청하고 device_id를 서버에서
검증한다. 실행 후에는 도구를 추가 호출하지 않고 답변을 생성한다. 모델이 목록만 조회하거나
실시간 도구 없이 텍스트로 끝내면 정상 완료가 아니라 LIVE_QUERY_NOT_EXECUTED 오류를 반환한다.
잘못된 장치 ID는 실행하지 않으며 오프라인/사용 중인 대상을 다른 장치로 대체하지 않는다.
이 규칙은 제한된 명시 문장에만 적용하며 과거/비교/복합/부정 질문은 기존 native 루프를 유지한다.
새 프레임 분석 텍스트를 요청하는 기능이며 사진 파일 전송은 추가하지 않는다.

## 검증

```bash
.venv/bin/python -m pytest server/tests/test_agent.py server/tests/test_agent_tools.py server/tests/test_analysis.py server/tests/test_llm_config.py -q
.venv/bin/python -m pytest server/tests/test_visual_queries.py server/tests/test_m1_protocol.py -q
.venv/bin/python -m pytest server/tests/test_agent_multistep.py -q
node --check web/app.js
.venv/bin/python server/tests/agent_ui_browser.py
.venv/bin/python -m pytest server/tests/ -q
git diff --check
```

Mock 테스트는 실제 OpenAI 호환 SDK와 httpx MockTransport를 사용한다.
실제 검증은 로컬 서버의 모델 확인 → 강제 get_devices 호출 → role=tool 후속 답변을 먼저 확인하고,
운영 DB 대신 합성 자료로 접속 장치 수/지난 1시간 변화/오늘 중요 이벤트를 확인한다.
키는 비표시 입력으로 메모리에만 전달한다. 실제 실행 결과는 PROGRESS.md에 구분해 기록한다.

단계 3에서는 Mock WebSocket 장치로 Agent→도구→기존 WS→결과→최종 답변을 시험한다.
실제 로컬 LLM과 Mock 장치의 결합 시험은 실제 Android/카메라/VLM 연동 검증과 구분한다.
단계 4는 위 A/B/C 시나리오·호출 순서·한도·장애 시 부분 답변을 Mock/실제 로컬 LLM으로 구분해 검증한다.
사용자별 ACL, 외부 Android/VLM 검증은 포함하지 않는다.

## 단계 5: 관리자 Agent 대화 화면

장치 현황과 알람 패널 아래의 “현장눈과 대화”에서 과거 기록·현재 상태·복합 질문을 하나의 입력으로 요청한다.
예시 질문은 입력칸을 채우며 전송을 눌러야 실행한다. 기존 기간별 변화 조회와 장치 직접 질의는
“보조 기능”을 펼쳐 계속 사용할 수 있다. 보조 장치 선택은 직접 질의에만 적용하며 Agent 질문에
자동으로 장치 ID를 붙이지 않는다. 장치 이름이나 ID가 모호하면 답변의 장치 선택 안내를 따른다.

기존 POST /api/v1/agent만 사용하며 prompt/timezone을 보낸다. 시간대와 출처 표시는 Asia/Seoul 기준이다.
status/meta/delta/done/error를 기존 SSE 파서로 수신하며, error에서도 확보한 답변·sources를 유지한다.
전체 정상 답변·부분 답변·오프라인·timeout·자료 없음·중지를 구분해 표시한다. 답변과 질문의 HTML은
실행하지 않으며 기존 Markdown 렌더러와 textContent로 표시한다. 장치 ID·기간·촬영/수신 시각을 출처에 표시한다.

대화 정책:

- 화면에는 최근 10개 질문과 답변을 페이지 메모리에서만 표시한다. 초과하면 오래된 표시부터 제거한다.
- 새로고침/페이지 이탈/로그아웃/인증 만료 시 Agent 대화는 복원하지 않는다. 질문마다 장치와 기간을 명시한다.
- 기록/현재 질문은 독립 요청이며 이전 전체 대화를 모델에 자동 전달하지 않는다. 감시 J6는 인증·대화별 최근 Job ID와 확인 대상만 기억한다. 대화 원문을 localStorage/sessionStorage에 저장하지 않는다.
- 전송에는 기존 관리자 Bearer 인증을 사용한다. 기존 서버 queries 감사 이력 및 보조 질의 request_id 복구 정책은 유지한다.
- 중지/대화 지우기/로그아웃은 현재 HTTP 요청을 취소하며 이전 응답이 새 질문을 덮어쓰지 못하게 한다.
  이미 장치에서 시작된 추론 자체를 취소하는 명령은 없으며 서버 단계 3의 정리 규칙을 따른다.

장치/타임라인 5초 폴링과 알림은 Agent 처리 중에도 유지한다. 새 프레임의 동일 촬영 시각 경고와
자료 부족/불확실성도 답변 및 조회 근거에서 확인한다. UI 기술은 기존 HTML/CSS/JS이며 새 프레임워크를 사용하지 않는다.

`server/tests/agent_ui_browser.py`는 설치된 Chromium headless(기존 Playwright 캐시 또는 PATH)를
격리 프로필·동적 로컬 디버그 포트로 실행한다. 실제 HTML/CSS/JS를 합성 API/SSE로 구동하며
1280/390 폭의 DOM/배치·진행·중지·늦은 응답·인증 만료·부분 답변·기존 보조 기능을 검사한다.
브라우저/LLM/서버 라이브러리를 새로 설치하지 않는다. 캡처는 /tmp/edge-vlm-agent-ui-*.png에 저장한다.
단계 5의 이 검사 자체는 실제 운영 브라우저나 외부 장치/현장 검증을 대신하지 않는다.

## 단계 6: 검증과 운영 인수

[단계 6 보고서](agent-acceptance.md)에 최종 명령/결과, 요구사항별 테스트 근거,
실제 화면 수락 절차, 비밀값 없는 환경변수/실행 예시, 미완료 항목을 기록했다.
자동 회귀와 합성 API/SSE 반응형 검사 외에 `server/tests/live_agent_browser.py`로
실제 UI→FastAPI→기존 로컬 Qwen→합성 WS 장치→실제 답변을 명시적으로 시험한다.
운영 DB·장치·관리자 비밀번호를 사용하지 않으며 키는 환경변수 또는 비표시 입력으로만 받는다.
별도 Job/스케줄러/브로커/Agent 프레임워크는 추가하지 않았다.

저장소 범위의 검증과 운영 문서 정리는 완료했다. 외부 Android의 event_code 및 기존 큐 수정,
실기기/현장 시험과 사용자별 권한 설계는 해당 미완료 범위를 확인한 후 별도 판단한다.
사용자가 제공한 기기 오류를 해결했다고 가정하거나 M5 게이트를 완료로 표시하지 않는다.
