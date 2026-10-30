# Agent 단계 6 — 검증 결과와 운영 인수

기준일: 2026-10-30 (Asia/Seoul). 대상: E-09~E-13, SRV-002/003/004/006,
WEB-001/002/003, NFR-001/002/003/004/007/008/009/011.
계약은 [WebSocket 명세](edge_vlm_websocket_protocol_v1.0.md)가 우선한다.
API/도구/데이터 스키마는 [Agent 문서](agent.md)와 [조회 도구](agent-tools.md)에 정리되어 있다.

**저장소 범위의 자동 회귀·안전성·실제 화면 연동 검증은 통과했다. 외부 Android/카메라/VLM 및 M5 현장 인수는 미완료다.**
사용자가 보고한 큐 이벤트의 event_code 오류는 실패 필드까지 확인했으며 수정/재수신 증거는 아직 없다.
Android나 로컬 카메라/VLM을 이 저장소에서 재구현하지 않았다. 예약/Job/브로커/별도 Agent 프레임워크도 추가하지 않았다.

## 실행한 검사

| 구분 | 명령/조건 | 이번 결과 |
|---|---|---|
| 전체 자동 회귀 | `.venv/bin/python -m pytest server/tests/ -q --tb=short` | **254 passed**, 1 warning, 12.40초 |
| JS 문법 | `node --check web/app.js`, `node --check server/tests/browser/agent_ui.js` | 통과 |
| 실제 Chromium + 합성 API/SSE | `.venv/bin/python server/tests/agent_ui_browser.py` | 1280px/390px 각각 **39 passed** |
| 실제 UI + 실제 로컬 Qwen + 합성 WS 장치 | `.venv/bin/python server/tests/live_agent_browser.py` | 아래 네 시나리오 모두 통과 |
| 공백/패치 검사 | `git diff --check` | 통과 |

전체 자동 테스트의 경고는 기존 Starlette TestClient/httpx deprecation이다. 테스트 삭제/생략이나
실행 중 실패는 없었다. 샌드박스 안 TestClient의 기존 정지 문제 때문에 검증은 승인된 샌드박스 밖에서 실행했다.
최종 전체 실행 이후에는 문서/작업 기록만 갱신했다.

실제 연동 검사는 Chromium이 실제 FastAPI 로그인·정적 파일·POST /api/v1/agent·SSE를 사용했다.
fetch를 모의 응답으로 교체하지 않고 응답 복제본으로 종결·출처를 검사했다. 별도의 임시 서버는
127.0.0.1의 임의 포트·Uvicorn workers=1로 실행하고 종료했다. 운영 서버·DB·장치·인증정보는 사용하지 않았다.
기존 로컬 `Qwen3.5-122B`를 호출했으며 모델 서버를 새로 시작하지 않았다. 키는 환경변수 또는 비표시 getpass로
프로세스 메모리에만 전달했다. 실제 기기 영상이 아닌 합성 관찰 텍스트를 사용했다.

시험 시각은 2026-10-30 12:00 Asia/Seoul로 고정했다. 시험 장치는 phone001/phone002이며
각각 이름 “1번 현장”/“2번 현장”과 즉시 응답하는 합성 VLM을 사용했다.
phone001의 10:30 장애물 의심, 11:10 작업자1명, 11:40 작업자3명/장애물 보이지 않음 기록을 준비했다.

| 질문 | 실제 native 도구 순서 | WS 질의 수 | 결과 |
|---|---|---|---|
| phone001의 지난 1시간 변화를 정리해 줘. | 관찰 이력 → 이벤트 이력 | 0 | 11:00~12:00 관찰2건, 답변/출처가 실제 화면에 표시 |
| 1번 현장의 현재 상황을 확인해 줘. | request_visual_analysis | 1, phone001만 | fresh_frame/ACK/결과 매칭, 촬영 시각·답변 표시 |
| phone001의 지난 2시간 통로 장애물과 지금 상태 | 관찰 이력 → request_visual_analysis | 1 | 과거 자료 이후 현재 확인, 종합 답변/출처 표시 |
| 1번 현장과 2번 현장의 현재 차이점 | get_devices → 각 장치 request_visual_analysis | 2, 각1회 | 서로 다른 요청 ID, 두 장치 결과/출처 표시 |

모두 done이며 partial=false, 장치 대기 상태는 종료 후 비어 있었다.
화면 캡처는 `/tmp/edge-vlm-agent-live-acceptance.png`, 반응형 캡처는 `/tmp/edge-vlm-agent-ui-*.png`다.
이 결과는 합성 장치에 대한 통합 증거이며 실제 Android의 촬영/추론 지연·정확성·통신 안정성 증거가 아니다.

## 요구사항별 자동화 근거

| 확인 항목 | 테스트/근거 |
|---|---|
| 기존 화면·이력·질의·알림 회귀 | test_m2_web.py, test_m2_dashboard.py, test_m2_admin_history.py, test_analysis.py, Chromium 보조 기능/알림/화면 검증 |
| 이력만 필요한 질문은 무질의 | test_agent_multistep.test_yesterday_changes_chronological_no_visual, 실제 history 화면 시험 |
| 현재 질문은 지정 장치만 | test_agent_current_target.py: 단일 대상 강제, 번호/고유 이름 해석, 잘못된 대상·온라인 대체 거절 |
| 이력→필요 시 현재 확인 | test_agent_multistep.test_history_then_current_obstacle 및 실제 mixed 화면 시험 |
| 동시 요청/장치/요청 ID 분리 | test_agent의 concurrent_request_contexts/shared_slot, test_visual_queries의 two_devices_out_of_order, test_agent_acceptance의 wrong_device_and_duplicate_result |
| 오프라인·해제·지연·늦은/중복 결과 | P-08~P-15, test_visual_queries.py, 실제 소켓 경로의 device mismatch/duplicate 불변성 |
| 잘못된 도구·인자·ID·기간 거절 | test_agent.py, test_agent_tools.py, test_agent_current_target.py |
| 도구/반복/VLM/전체 기한 한도 | test_agent/test_agent_multistep/test_visual_queries의 limits/timeouts/cancel/partial 및 test_llm_config.py |
| 권한 거절 | 무인증/잘못된·폐기 토큰 테스트, 권한 철회 후 부분 자료 비공개, 모델 authorization 인자 거절 |
| 기록 지시문으로 권한 상승 불가 | test_agent_acceptance.py: SQL/스케줄 도구 및 인증 인자 위조 거절, 원래 데이터 보존·장치 질의0회 |
| 부족한 자료/실패에서 추측 방지 | empty_history/no_tools/no_records/partial 테스트, 실제 서버가 구성한 출처·불확실성 표시 |
| 단일 프로세스 운영 | 실제 시험 workers=1, 공유 LLM 잠금/공유 QueryService 검사, 아래 배포 명령 검토 |
| 재전송 큐 payload 진단 | test_payload_diagnostics.py: 실패 필드/관련 ID/무ACK/미저장, 정상 이웃 항목 저장·ACK, 원문·비밀 로그 제외 |

권한 검증은 현행 **단일 관리자에게 모든 등록 장치 접근을 허용하는 정책**을 대상으로 한다.
사용자별 장치 ACL은 구현하지 않았으므로 다중 사용자/테넌트 격리를 통과했다고 해석하면 안 된다.
지시문 검사는 실행 가능한 도구/인증 경계를 검증하며 모델의 모든 의미 해석이나 프롬프트 주입 완전 방어를 보장하지 않는다.

## 화면에서 수행하는 수락 절차

시험 환경에서 관리자 로그인 후 수행한다. 실제 현장/운영 경보를 시험용으로 변경하지 않는다.

| 절차 | 기대 결과 |
|---|---|
| 장치 현황 및 warning/critical 시험 이벤트 확인 | online/offline·최근 수신·알림이 대화 중에도 갱신. 배너 확인/개별·전체 해제 가능 |
| “phone001의 지난 1시간 변화” 전송 | 기록 조회→답변, 새 장치 query가 생성되지 않음. 장치/서울 기간/수신 기준/자료 수 확인 |
| “phone001의 현재 현장 상황을 확인해 줘.” 전송 | 해당 장치 query/ACK/query_result, 촬영 시각이 포함된 답변. 사진 파일은 업로드하지 않음 |
| 과거와 현재를 함께 질문 | 이력 도구 뒤 현재 도구가 사용되고 관찰 사실·해석·공백을 구별 |
| 두 장치 현재 비교 | 두 장치에 각각 요청, 시각/장치별 출처. 실패 장치가 있으면 전체 비교 확정 금지 |
| 장치 해제/추론 실패/응답 지연 | offline/camera/VLM/timeout 표시, 대기 정리, 확보 자료가 있으면 부분 답변. 늦은 결과 덮어쓰기 없음 |
| 긴 기간/빈 기록/잘못된 ID 입력 | 기간 축소 또는 자료/장치 없음 안내, 과거 자료를 현재 상태로 가장하지 않음 |
| 전송 중 중지→새 질문, 대화 지우기, 로그아웃 | 이전 응답이 새 화면을 덮지 않음. 새로고침/로그아웃 후 대화 복구 없음 |
| 보조 기능 펼쳐 기간 분석/직접 질의 | 기존 /analysis와 POST202→GET1초 폴링 동작 유지 |
| 390px 모바일 폭에서 확인 | 가로 넘침 없음, 알림이 상단바를 가리지 않음, 질문/답변·예시·중지 접근 가능 |

소리 실제 출력, 실제 스마트폰 ACK≤5초·프레임 신선도·60초 추론 목표, 이동통신 재접속,
TLS/WSS 배포와 텍스트 전용 트래픽 캡처, 장시간/부하 시험은 **not run**이다.
기존 M2 수동 소리 확인 및 M5 외부 인수 게이트는 이 문서만으로 완료 처리하지 않는다.

## 운영 실행과 환경변수

기존 `.venv`와 설치된 requirements를 사용한다. `.env`를 자동으로 읽지 않으며 JSON/env는 시작 시 읽는다.
기존 로컬 모델 서버가 실행 중이어야 한다. `config.json`의 llm.base_url/model/api_key_env를 확인한다.
예시는 기본 키 변수명일 때의 Bash 실행이다. 다른 api_key_env라면 해당 이름으로 키를 export한다.

```bash
export EDGE_VLM_DB_PATH=./data/edge_vlm.db
export EDGE_VLM_ADMIN_USERNAME=admin
export EDGE_VLM_REQUIRE_ADMIN_AUTH=true
read -rs -p 'Admin password: ' EDGE_VLM_ADMIN_PASSWORD
export EDGE_VLM_ADMIN_PASSWORD
read -rs -p 'Local LLM API key: ' LOCAL_LLM_API_KEY
export LOCAL_LLM_API_KEY
export EDGE_VLM_AGENT_MAX_ITERATIONS=6
export EDGE_VLM_AGENT_MAX_TOOL_CALLS=12
export EDGE_VLM_AGENT_MAX_VISUAL_CALLS=2
export EDGE_VLM_AGENT_TIMEOUT_SEC=120
export EDGE_VLM_AGENT_LLM_TIMEOUT_SEC=60
export EDGE_VLM_AGENT_TOOL_TIMEOUT_SEC=5
export EDGE_VLM_AGENT_VISUAL_TIMEOUT_SEC=60
.venv/bin/uvicorn server.app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

브라우저는 `/`, 장치는 `/ws/v1/devices/{device_id}`를 사용한다.
localhost 이외의 실제 네트워크에서는 기존 HTTPS/WSS 경로와 관리자 인증을 사용한다.
새 역방향 프록시나 호스팅은 이 단계에서 도입하지 않았다.

| 환경변수 | 용도/기본값 |
|---|---|
| EDGE_VLM_DB_PATH | SQLite 경로, 기본 ./data/edge_vlm.db |
| EDGE_VLM_ADMIN_USERNAME/PASSWORD | 관리자 자격 정보. 운영 비밀번호를 export하고 예시 값을 사용하지 않음 |
| EDGE_VLM_REQUIRE_ADMIN_AUTH | 기본 true, 운영은 true |
| EDGE_VLM_CONFIG_PATH | 선택적 설정 JSON 경로, 기본 저장소 루트 config.json |
| llm.api_key_env가 지정한 변수 | 로컬 LLM 키. JSON/로그/브라우저에 저장하지 않음 |
| LOCAL_LLM_BASE_URL/TIMEOUT_SEC | 명시적으로 지정할 때 기존 호환 상위 설정. 불필요하면 미설정 |
| EDGE_VLM_HELLO_TIMEOUT_SEC | 기본 5초 |
| EDGE_VLM_QUERY_TIMEOUT_DEFAULT_SEC | 기본 60초, 실제 query는 1~120초 |
| EDGE_VLM_MAX_MESSAGE_BYTES | 기본 65536. 프로토콜 상한 64KiB 유지 |
| EDGE_VLM_AGENT_* | 위 실행 예시 및 agent.md의 기본값/제한 사용 |

LLM 옵션/모델과 heartbeat_interval_sec는 기존 config.json에서 관리한다.
재시작하면 장치가 offline이 되고 미완료 query는 failed로 바뀐다. 관리자도 다시 로그인해야 한다.
기존 device_id를 provision으로 재발급하면 토큰이 교체되므로 이름 변경의 대용으로 실행하지 않는다.

## 미완료 항목과 후속 개선

1. 외부 Android의 event_code 생성과 영속 큐 2건: 규격 불일치 실젯값·수정·재전송 ACK는 미확인이다.
   진단의 related_message_id로 항목을 확인하고 이벤트 의미를 보존하는 수정을 외부 담당자가 수행해야 한다. 운영 큐는 삭제하지 않았다.
2. 실기기/현장 인수: 위 not run 항목을 별도로 기록하고 M5 게이트를 판정한다.
3. 인증: 단일 관리자, 메모리 토큰이다. 사용자별 ACL/TTL/서버 로그아웃 폐기 API는 없다.
   UI 로그아웃은 브라우저 인증 상태와 대화를 지운다. 여러 사용자 운영은 별도 요구사항·설계가 필요하다.
4. 모델 판단: 임의의 표현·현장 이름 해석과 의미의 정확성을 보장하지 않는다.
   이름이 없는 여러 현장은 실제 device_id를 지정한다. E-13 번호 규칙은 제한된 명시적인 단일 현재 확인에 적용한다.
5. 관찰: 프레임 해시가 없어 독립 프레임이나 시계 동기화를 검증할 수 없다. 보이지 않음과 존재하지 않음을 구별하며 VLM을 안전 보장에 사용하지 않는다.
6. 실행 제어: Agent가 장치를 기다리는 동안에도 공유 LLM 슬롯을 보유한다. 취소 후 장치 추론/SQLite 읽기 thread를 강제 중단하지 못한다.
7. 저장/규모: UI 대화는 메모리 10건, 실시간 촬영 metadata도 임시 보존한다. 일반 queries 이력은 기존 DB에 저장한다.
   장시간/다수 장치/DB 증가 시 성능과 운영 보전은 미측정이다. 다중 worker나 새 Job 기반은 추가하지 않았다.
