# 운영 설정과 LLM 프롬프트 (E-21)

설정은 두 파일로 나눈다. 둘 다 저장소 루트가 기본 위치이며 현재 작업 디렉터리에 의존하지 않는다.

| 파일 | 용도 | 대체 경로 환경변수 |
|---|---|---|
| `config.json` | 기존 LLM 연결/모델/옵션·서버 heartbeat | `EDGE_VLM_CONFIG_PATH` |
| `runtime-config.json` | 감시 기본값/한도·스케줄러·Agent·SMS·프롬프트 파일 경로 | `EDGE_VLM_RUNTIME_CONFIG_PATH` |

JSON과 프롬프트는 서버 시작 시 읽고 메모리에 보관한다. 파일만 수정해도 실행 중인 서버는
바뀌지 않는다. 변경 후 기존 단일 worker 서버를 재시작한다. `.env` 자동 로딩은 없다.
운영 DB/감시를 문서 작성이나 설정 파일 수정만으로 변경하지 않는다.

## 1. 감시 기본값과 운영 한도

`runtime-config.json`의 `monitoring`에서 설정한다.

| 경로 | 기본값 | 허용 범위 / 의미 |
|---|---|---|
| `defaults.duration_seconds` | 86400 | 양의 정수. 기간 생략 시 신규 감시 기간(초). `EDGE_VLM_MONITOR_DEFAULT_DURATION_SEC`로 재정의 가능 |
| `defaults.confirmations` | 2 | 정수1~100. 연속 충족 횟수 |
| `defaults.cooldown_seconds` | 300 | 정수0~86400. 재알림 최소 간격(초) |
| `limits.min_interval_seconds` | 30 | 양의 정수. 주기 감시 최소 간격 |
| `limits.max_interval_seconds` | 3600 | 최소 간격 이상인 양의 정수 |
| `limits.max_duration_seconds` | 86400 | 양의 정수. 등록 시점부터 허용하는 최대 감시 기간 |

예를 들어 기본 연속 확인을1회로 바꾸려면 다음 항목을 수정한다.

```json
"confirmations": 1
```

파일의 해당 숫자만 수정하며 JSON 주석은 지원하지 않는다. 위 코드는 전체 설정 문서가 아닌 필드 예시다.
재시작 후 **새 등록 요청에서 해당 필드를 생략했을 때** 적용된다. REST/Agent 도구 인자가
명시한 확인 횟수/cooldown은 기본값보다 우선하지만 허용 범위를 넘어설 수 없다.
Agent의 native 도구 스키마와 system 지시에도 실제 서버 기본값을 전달한다.

기존 Job은 DB에 저장한 확인 횟수·cooldown·기간을 유지한다. 같은 Idempotency-Key로
생략한 기본값을 재시도하면 기존 Job의 저장값으로 비교하므로 설정 변경 후에도 새 Job을
만들지 않는다. 다른 명시값이나 요청 내용으로 키를 재사용하면 기존처럼409다.

감시 방식은 사용자 지시/등록 인자에서 정한다. Agent는 간격을 명시하지 않으면 기존
event_driven을 유지하며, periodic_query에는 명시적인 간격이 필요하다. 감시 기간을
사용자가 지정하지 않았을 때 임의로 최대 기간을 적용하지 않는다.

## 2. 스케줄러와 Agent 한도

| 섹션/키 | 기본값 | 범위 |
|---|---|---|
| `scheduler.max_concurrent_per_device` | 1 | 현재 구현은1만 지원. 기존 장치별 동시 질의 계약 유지 |
| `scheduler.max_concurrent_total` | 4 | 1~64. 감시 질의 전체 동시 실행 한도 |
| `scheduler.query_timeout_seconds` | 60 | 1~120. 주기 감시의 장치 결과 대기 상한 |
| `agent.max_iterations` | 6 | 1~32 |
| `agent.max_tool_calls` | 12 | 1~64 |
| `agent.timeout_seconds` | 120 | 양의 정수. Agent 전체 실행 기한 |
| `agent.llm_timeout_seconds` | 60 | 양의 정수. 한 번의 모델 요청 기한 |
| `agent.tool_timeout_seconds` | 5 | 양의 정수. 일반 조회/관리 도구 기한 |
| `agent.visual_timeout_seconds` | 60 | 1~120. Agent 실시간 장치 분석 기한 |
| `agent.max_visual_calls` | 2 | 1~32. Agent 요청당 실시간 분석 횟수 |

이력 분석 및 조건 평가 LLM의 기존 연결/타임아웃/토큰/컨텍스트 한도는 `config.json.llm`을
계속 사용한다. 장치 query의 wire 상한120초 및 ACK/hello 제한시간은 변경하지 않는다.

## 3. SMS 정책

| `sms` 키 | 기본값 | 규칙 |
|---|---|---|
| `max_per_device_per_hour` | 5 | 양의 정수. 최근1시간의 발송 요청 수 |
| `max_per_device_per_day` | 20 | 시간 한도 이상인 양의 정수. 최근24시간의 발송 요청 수 |
| `device_selection` | `name_then_id` | `name_then_id` 또는 `device_id` |

`name_then_id`는 이름순(앞뒤 공백 제거·대소문자 무시), 동명이면 ID순이며 이름 없는 폰은
뒤에 둔다. `device_id`는 ID순이다. 자동 선택 후보는 연결·hello·sms_v1 승인 폰뿐이다.
사용자가 명시한 장치는 대체하지 않는다. 결과 미확인 시 재발송 금지·turn 중복 방지·
수신번호/사용자 권한 검증·발송 본문/만료 규칙은 그대로 유지한다.

## 4. 프롬프트 파일

`runtime-config.json.prompts`가 UTF-8 텍스트 파일5개를 지정한다. `.md` 파일 내용 전체를
해당 역할의 system 지시로 사용한다. 비밀키·토큰·실제 개인자료를 적지 않는다.

| 역할 | 기본 경로 | 템플릿 변수 |
|---|---|---|
| `agent_request` | `prompts/agent_request.md` | 없음. E-27 사용자 원문 전용 구조화 해석 |
| `agent_system` | `prompts/agent_system.md` | `{{now}}`, `{{timezone}}` 모두 필수 |
| `history_analysis` | `prompts/history_analysis.md` | 없음 |
| `period_parser` | `prompts/period_parser.md` | `{{now}}`, `{{timezone}}` 모두 필수 |
| `monitor_evaluator` | `prompts/monitor_evaluator.md` | 없음 |

상대 경로는 **runtime 설정 파일의 디렉터리** 기준이다. 절대 경로도 허용한다. prompts
필드를 생략하면 저장소에 포함한 기본 파일을 사용한다. 각 파일은 비어 있으면 안 되고
UTF-8 최대64KiB다. 위의 허용 변수만 치환하며 JSON 예시의 일반 중괄호는 그대로 둔다.
예를 들어 `{{secret}}`는 지원하지 않는다.

현재 시각·시간대·검증된 발송/질의 장치 ID·Job 변경 대상·현재 감시 기본값은 서버가
추가한다. 사용자 질문과 관찰 자료는 별도 user/tool 메시지로 전달하며 설정 템플릿에
직접 삽입하지 않는다. 권한·스키마·증거 인용·상태 전이·중복 방지 검사는 코드에서 수행한다.
프롬프트 변경만으로 새로운 도구/상태/응답 필드를 추가할 수 없다.

시작 시 `prompt_loaded role=... sha256=...` 로그로 적용한 프롬프트를 확인한다.
프롬프트 원문은 로그에 출력하지 않는다. 해시는 서버 시작 시의 정규화된 본문 기준이며
파일을 수정한 뒤 재시작해야 바뀐다. 해시 기록은 서버 시작 로그이며 각 Job의 프롬프트
버전을 DB에 별도로 고정하는 기능은 제공하지 않는다.

## 5. 우선순위·잘못된 설정

기존에 명시적으로 export한 `EDGE_VLM_AGENT_*`, `EDGE_VLM_MONITOR_MIN_INTERVAL_SEC`,
`EDGE_VLM_MONITOR_MAX_INTERVAL_SEC`, `EDGE_VLM_MONITOR_MAX_DURATION_SEC`는 해당 JSON보다
우선한다. 기존 환경변수의 정수 파싱/기본값·상하한 보정은 호환성을 위해 유지한다.
`EDGE_VLM_QUERY_TIMEOUT_DEFAULT_SEC`를 export하면 기존 REST 기본 대기시간과 주기 감시
대기시간 양쪽에 우선 적용한다(주기 감시는 wire 상한 내로 제한).
확인 횟수/cooldown·SMS·전체 동시 실행 수에는 새 환경변수 별칭을 추가하지 않는다.

JSON 자체는 엄격히 검증한다. 문자열 `"2"`나 boolean은 정수로 바꾸지 않으며 잘못된 타입,
범위 역전, 미지원 키/정책, 파일 누락, 빈 프롬프트, 잘못된 변수는 서버 시작 오류다.
기존 `config.json`의 LLM 오류 처리 정책과는 별개이며, 오류를 감추고 다른 프롬프트로
시작하지 않는다. API 키는 계속 기존 `llm.api_key_env`의 환경변수로만 전달한다.

`runtime-config.json`과 `prompts/`는 web 정적 디렉터리 밖에 있어 웹 경로로 제공하지 않는다.
배포할 때 새 JSON과 프롬프트5개도 함께 포함해야 한다.

실제 로컬 LLM/Android 인수와 운영 반영 여부는 PROGRESS.md를 따른다. 설정 분리는
이 설정 분리(E-21) 자체는 매회 감시 결과의 웹 표시나 조건부 SMS 액션을 추가하지 않는다. 후속 E-26의 조건부 SMS는 여기의 기존 monitoring.defaults.confirmations를 사용하며 웹 감시 알림과 같은 판정에서 발송을 요청한다.
