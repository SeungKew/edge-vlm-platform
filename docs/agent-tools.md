# 단계 1 — 서버 내부 읽기 전용 도구

대상: SRV-004/006, NFR-001/002/007. 구현은 `server/app/agent_tools.py`.
HTTP 엔드포인트, WebSocket 메시지, 기존 화면, DB 스키마는 변경하지 않는다.
LLM 호출·Agent 실행 루프·실시간 장치 질의·스케줄러는 포함하지 않는다.

## 호출과 권한

서버 코드에서 기존 `Database`를 `AgentTools(store)`에 전달한다.
매 호출의 키워드 전용 `authorization`에는 서버가 받은 관리자 Authorization 헤더를 전달한다.
도구 입력 JSON이나 모델이 생성한 인자에서 인증정보를 받지 않는다.

```python
tools = AgentTools(store)
result = tools.get_devices(authorization=authorization)
start, end = resolve_relative_period("어제")
result = tools.get_observation_history(
    device_id="phone001", start_at=start, end_at=end, limit=50,
    authorization=authorization,
)
```

기존 `auth.validate_admin()`을 매번 사용한다. 현재 단일 관리자는 모든 등록 장치에 접근할 수 있다.
사용자별 장치 ACL은 현행 시스템에 없다. 폐기된 토큰은 기존 인증 규칙에 따라 거절되며,
명시적인 개발 설정 `EDGE_VLM_REQUIRE_ADMIN_AUTH=false`에서는 기존 API와 같이 인증을 생략한다.

## 인자·반환 JSON 스키마

Pydantic 모델의 `model_json_schema()`로 정확한 스키마를 얻는다.

| 도구 | 입력 모델 | 반환 모델 | 자료 |
|---|---|---|---|
| `get_devices` | `DevicesArgs` (`{}`) | `DevicesResult` | 장치 ID·이름·online/offline·최근 시각 |
| `get_observation_history` | `HistoryArgs` | `HistoryResult` | 지정 장치의 `report` |
| `get_event_history` | `HistoryArgs` | `HistoryResult` | 지정 장치의 `event` |

`HistoryArgs`: `device_id`(영숫자/밑줄/하이픈, 1~64자), `start_at`, `end_at`(타임존 포함 ISO 8601 문자열),
`limit`(정수, 기본 50, 1~200). 알 수 없는 필드는 거절한다. bool·문자열 limit 및 숫자 epoch도 거절한다.
기간은 시작보다 종료가 뒤여야 하며 최대 31일이다. 이 제한은 Tool 전용이며 기존 API는 유지한다.
`resolve_relative_period()`는 오늘/어제를 Asia/Seoul의 자정부터 다음 자정까지 변환한다.
일반 자연어 해석이나 LLM 호출은 하지 않는다. 테스트용 `now`에도 시간대가 필요하다.

`DevicesResult`는 `devices` 배열을 반환한다. 각 항목은 `device_id`, `name`, `connection_state`,
`last_seen_at`이며 토큰 해시와 불필요한 상태 payload는 제공하지 않는다.
주의: 기존 `last_seen_at`은 연결 종료 시에도 갱신되므로 엄밀한 최종 관찰 수신 시각과 같지 않을 수 있다.

`HistoryResult`는 `device_id`, `start_at`, `end_at`, `time_basis="received_at"`, `count`,
`truncated`, `records`를 반환한다. 기간은 서버 수신 시각 기준 `[start_at, end_at)`이며,
수신 시각·DB ID 오름차순이다. 장치·종류 필터를 SQL에서 적용한 뒤 `limit + 1`건으로 초과 여부를 확인한다.
초과 시 앞의 limit건과 `truncated=true`를 반환하므로 전체 기간의 완전한 자료로 해석하면 안 된다.
전체 JSON의 UTF-8 크기가 96,000바이트를 넘으면 명시적 오류로 기간/limit 축소를 요청한다.

각 기록에는 `id`, `message_id`, `device_id`, `type`, `received_at`, `device_timestamp`,
`capture_timestamp`, `text`, `event_code`, `severity`가 있다. 이벤트 전용 필드는 report에서 null이다.
수신 시각·장치 시각·촬영 시각을 구별하며 관찰 텍스트는 신뢰할 수 없는 자료로 취급한다.
오프라인 장치도 과거 이력은 조회 가능하다. 빈 조회는 `count=0`, `records=[]`, `truncated=false`이다.

## 오류와 운영 경계

`ToolError`의 `code`, `message`로 안전한 내부 오류를 전달한다.
코드: `UNAUTHORIZED`, `FORBIDDEN`, `INVALID_ARGUMENT`, `DEVICE_NOT_FOUND`, `TOO_MUCH_DATA`.
이 코드는 WebSocket 오류 코드가 아니며 기존 장치 계약에 추가하지 않는다.
원문 인자·관찰 자료·인증정보는 로그에 남기지 않는다.

단계 2의 도구 등록 시 인자는 모델로 검증하고 인증은 별도의 서버 컨텍스트에서 전달해야 한다.
단계 1 자체는 도구 실행 HTTP 경로나 native function calling을 포함하지 않는다.
단계 2의 별도 API·실행 루프는 [Agent 문서](agent.md)를 참고한다.
감시 J6의 생성/목록/상세/일시정지/재개/취소/알림 도구는 같은 Registry에 추가되며,
스키마는 server/app/agent_monitor.py, 계약·예시는 [감시 Job 문서](monitor-jobs.md#j6-기존-agent의-감시-job-tool)를 참고한다.
위 단계 1 읽기 전용 도구의 입력/출력 및 권한은 유지한다.

검증:

```bash
.venv/bin/python -m pytest server/tests/test_agent_tools.py server/tests/test_analysis.py -q
.venv/bin/python -m pytest server/tests/ -q
git diff --check
```

### 서버 처리 출처: delete_monitor_alerts (E-35)

이 이름은 모델 호출용 도구가 아닌 Agent의 명시적 알림내역 삭제/확인 처리 영수증이다.
서버가 소유자 범위의 스냅샷을 정하고 sources에 tool/delete_monitor_alerts, origin/server_request,
operation(preview/deleted/empty/clarify/expired/cancelled), count와 미리보기의 read_count/unread_count를 제공한다.
alert_id 목록은 대화 메모리에만 보관하며 모델 인자나 사용자 확인문으로 재구성하지 않는다.


### Agent의 현장 생략 이력 확장 (E-36 보완)

원문에 대상 현장이 없는 이력 요청은 Agent가 오프라인을 포함한 등록 현장 모두에 기존
단일장치 도구를 실제 호출한다. 도구 입력/출력 Pydantic 스키마는 그대로다. native 호출의
모델 인자 하나를 사용자 대상 지정으로 취급하지 않고, 복수 실제 결과만 해당
role=tool JSON의 `{scope:"all_registered",results:[HistoryResult,...]}`로 모델에 전달한다.
실제 조회마다 소유권/인가·기간·건수/입력·도구 한도를 적용하고 출처에는 실제 device_id와
origin=server_default_all을 표시한다. 한도나 두 번째 현장의 오류로 일부만 읽었으면
확보 자료를 보존한 부분 답변으로 종료한다. 명시 대상/대화 참조는 임의 전체 확대하지 않는다.
