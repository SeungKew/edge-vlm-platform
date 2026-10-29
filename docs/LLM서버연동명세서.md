# 로컬 LLM 서버 연동 명세서

## 1. 목적
현재 로컬 컴퓨터에서 실행 중인 llama.cpp 기반 LLM 서버를 애플리케이션에 연동한다.

외부 상용 LLM API를 사용하지 않고 로컬 서버의 OpenAI 호환 API를 활용한다.

## 2. 서버 접속 설정

2026-10-29 E-06: 접속·모델 설정은 저장소 루트 `config.json`의 `llm` 객체에서 관리한다.
아래는 현재 기본 서버 설정이며 다른 OpenAI 호환 로컬 LLM으로 교체할 수 있다.
`EDGE_VLM_CONFIG_PATH`로 다른 설정 파일을 지정할 수 있고 변경 후 서버를 재시작한다.

- API 유형: OpenAI Compatible
- Base URL: `llm.base_url` (기본 `http://127.0.0.1:9000/v1`)
- Model ID: `llm.model` (기본 `Qwen3.5-122B`)
- API Key: `llm.api_key_env`가 지정한 환경변수에서 읽기 (기본 `LOCAL_LLM_API_KEY`)
- 인증 방식: Bearer Token
- 최대 서버 컨텍스트: 131072 tokens
- 기본 API: Chat Completions
- 스트리밍: 지원
- 이미지 입력: 지원하도록 구성된 멀티모달 모델

API Key는 소스코드에 하드코딩하지 않는다.

## 3. API 엔드포인트

### 모델 조회
`GET /v1/models`

### 채팅
`POST /v1/chat/completions`

### Responses API
`POST /v1/responses`

Responses API는 서버 버전과 클라이언트 호환성을 확인한 후 사용한다.

## 4. 요청 형식

Chat Completions API의 기본 요청 구조:

```json
{
  "model": "Qwen3.5-122B",
  "messages": [
    {
      "role": "system",
      "content": "당신은 유능한 AI 어시스턴트입니다."
    },
    {
      "role": "user",
      "content": "안녕하세요."
    }
  ],
  "stream": false,
  "max_tokens": 4096
}
```

## 5. 개발 요구사항

1. Python에서는 OpenAI SDK 사용을 우선한다.
2. JavaScript에서는 OpenAI 호환 API를 사용한다.
3. API Key는 환경변수로만 관리하고 JSON에는 환경변수 이름만 저장한다. 주소/모델/타임아웃/토큰 한도/서버 옵션은 config.json에서 관리한다. 기존 LOCAL_LLM_BASE_URL과 LOCAL_LLM_TIMEOUT_SEC 환경변수는 명시적으로 설정하면 파일보다 우선한다.
4. 스트리밍 응답을 지원하도록 구현한다.
5. 연결 실패, 인증 오류, 서버 과부하, 응답 시간 초과를 처리한다.
6. LLM의 응답 시간이 길어질 수 있으므로 타임아웃을 충분히 설정한다.
7. 이미지 분석 기능이 필요한 경우 멀티모달 메시지 형식을 사용한다.
8. Function Calling이 필요한 경우 모델 및 서버의 도구 호출 동작을 검증한다.
9. 로컬 LLM 서버가 이미 실행 중이므로 별도로 모델을 로딩하거나 서버를 실행하지 않는다.
10. API 연동 전에 `/v1/models`로 서버 연결 상태를 확인한다.

## 6. 주의사항

- 모델명은 `config.json`의 `llm.model`과 서버의 `/v1/models`에 표시되는 ID가 일치해야 한다. 현재 기본값은 `Qwen3.5-122B`다.
- 다른 OpenAI 모델명으로 요청하지 않는다.
- OpenAI 공식 서버로 요청을 전송하지 않는다.
- API Key가 로그나 화면에 노출되지 않도록 한다.
- 현재 서버의 병렬 처리 슬롯은 1개이므로 여러 동시 요청은 대기하거나 지연될 수 있다.

위 설정을 기준으로 기존 애플리케이션에 로컬 LLM 호출 기능을 구현한다.

## 7. 다른 로컬 LLM으로 변경

1. `llm.base_url`과 `llm.model`을 변경한다.
2. `llm.api_key_env`가 가리키는 서버 환경변수에 해당 키를 설정한다. JSON에 실제 키를 넣지 않는다.
3. Qwen 이외의 서버에서 `chat_template_kwargs`를 지원하지 않으면 `llm.extra_body`를 `{}`로 변경한다.
4. JSON 응답 모드를 지원하지 않으면 `llm.json_mode`를 `false`로 변경한다. 이 경우에도 기간 해석 응답은 프롬프트에 따라 JSON으로 반환할 수 있어야 한다.
5. 모델의 컨텍스트와 출력 한도에 맞춰 `max_context_bytes`, `max_tokens`, `period_max_tokens`, `timeout_sec`을 조정한다.
6. 기존 주소/타임아웃 환경변수가 남아 있다면 해제하거나 새 값으로 변경한 뒤 서버를 재시작한다.

현재 어댑터는 `/v1/models`와 스트리밍 `/v1/chat/completions`를 지원하는 OpenAI 호환 서버용이다.
비호환 API는 별도 어댑터가 필요하다. 설정 파일 누락/유효성 오류는 분석 API에서 안전한 503으로
안내하며, 기존 장치 통신은 유지한다. 설정 파일과 API 키는 브라우저에 전달하지 않는다.
