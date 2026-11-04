# AI 현장눈 (Edge VLM Platform)

스마트폰 카메라와 온디바이스 VLM(Vision Language Model)이 현장을 분석하고,
서버 AI가 그 결과를 축적·요약·감시하는 **엣지-서버 통합 상황분석 플랫폼**입니다.

현장 장치는 촬영한 영상을 서버로 보내지 않습니다. 기기 안에서 VLM이 이미지를
텍스트 설명으로 바꾸고, 서버에는 **텍스트 보고/이벤트만** 전달합니다.
관리자는 웹에서 장치 상태·이력·실시간 질의·AI 대화·감시 알람을 한 화면에서 확인합니다.

> VLM 분석 결과는 "위험 가능성에 대한 참고 정보"이며, 안전을 보장하는 판정이 아닙니다.

---

## 목차

1. [프로젝트 소개](#1-프로젝트-소개)
2. [주요 기능](#2-주요-기능)
3. [동작 구조](#3-동작-구조)
4. [저장소 구성](#4-저장소-구성)
5. [기술 스택](#5-기술-스택)
6. [사전 요구사항](#6-사전-요구사항)
7. [설치 및 실행](#7-설치-및-실행)
8. [환경 설정](#8-환경-설정)
9. [사용 방법](#9-사용-방법)
10. [테스트 및 검증](#10-테스트-및-검증)
11. [보안 및 운영 주의사항](#11-보안-및-운영-주의사항)
12. [알려진 제한 사항](#12-알려진-제한-사항)
13. [관련 문서](#13-관련-문서)
14. [기여 및 문의](#14-기여-및-문의)

---

## 1. 프로젝트 소개

CCTV가 없는 현장이나 이동형 감시가 필요한 환경에서, 이미 설치된 스마트폰을
"AI 현장눈"으로 활용하는 것을 목표로 합니다.

- **엣지(스마트폰)**: 카메라로 주기적으로 촬영하고, 단말 내부의 로컬 VLM으로
  "지금 무엇이 보이는지"를 텍스트로 분석합니다. 네트워크가 끊겨도 추론은 계속되며,
  결과는 로컬 큐에 저장했다가 재연결 시 재전송합니다.
- **서버**: WebSocket 계약(`v1.0`)에 따라 보고/이벤트를 수신·중복 제거·저장하고,
  관리자 질의를 장치로 전달합니다. 로컬 LLM 기반 AI Agent가 이력을 조회·비교·요약합니다.
- **관리자 웹**: 장치 현황, 타임라인, 실시간 질의, AI 대화, 감시 Job, 알람을
  한 화면에서 제공합니다. 별도 프론트엔드 서버 없이 FastAPI가 함께 서빙합니다.

주요 사용 흐름은 다음과 같습니다.

1. 스마트폰이 주기적으로 현장을 촬영·분석해 `report`를 보냅니다.
2. 관리자가 설정한 조건(감시 Job 또는 이벤트 규칙)에 해당하면 `event`/알람이 발생합니다.
3. 관리자는 웹에서 이력을 조회하거나, AI Agent에게 자연어로 상황을 질문합니다.
4. 필요하면 특정 장치에 실시간 질의를 보내 **새로 촬영한 프레임**의 분석 결과를 받습니다.
5. 선택 기능으로 SMS 발송과 현장 사진 1장 요청을 사용할 수 있습니다.

---

## 2. 주요 기능

### 2.1 현장 장치 (Android)

- **자동 주기 보고**: 설정한 간격(1/5/10/30분 등)으로 촬영 → 로컬 VLM 분석 → `report` 전송
- **이벤트 규칙**: 규칙별 프롬프트로 분석해 응답에 `[yes]`가 포함되면 `event` 전송
  (필요 시 로컬 SMS 알림)
- **서버 질의 응답**: 서버 `query` 수신 → 즉시 ACK → 새 프레임 촬영 → VLM → `query_result`
  (`QUERY_EXPIRED`, `DEVICE_BUSY`, `CAMERA_UNAVAILABLE`, `VLM_FAILURE` 처리)
- **오프라인 큐**: `report`/`event`를 파일 기반 큐에 저장하고 `hello_ack` 수신 시 재전송,
  서버 `ack`로 제거 (원본 `message_id` 유지)
- **상태 하트비트**: 배터리·카메라·VLM 상태를 주기적으로 전송
- **포그라운드 서비스**: 화면이 꺼져도 감시가 유지되도록 카메라/데이터 동기화 서비스와
  wake lock 사용
- **선택 확장**: 서버 발송 SMS(`sms_v1`), 서버 요청 현장 사진(`photo_v1`, 기본 OFF)
- **앱 내 로그 터미널**: WebSocket/카메라/SMS/사진 동작을 최근 150건까지 표시

### 2.2 서버

- **WebSocket 계약 v1.0**: `hello`/`hello_ack` 핸드셰이크, 5초 hello 제한,
  메시지 64 KiB 제한, `(device_id, message_id)` 중복 제거, DB 커밋 후 ACK
- **비동기 질의 상태머신**: `POST 202 + request_id` → `GET` 폴링,
  장치당 1개 동시 질의, 타임아웃/오프라인/재시작 처리
- **관리자 인증**: 환경변수 계정 + SQLite 추가 계정, Bearer 토큰
- **AI Agent**: 로컬 LLM의 native tool calling으로 장치·이력·이벤트 조회,
  기간 비교, 부분 답변과 출처 제공 (SSE 스트리밍)
- **감시 Job**: 조건 기반(`event_driven`)·주기 질의(`periodic_query`) 감시 등록,
  일시정지/재개/취소/만료, 조건 평가와 알림 저장
- **알람**: warning/critical 이벤트 알람, 읽음/해제 상태 관리
- **선택 확장**: SMS 발송(속도 제한·중복 방지·결과 재전송), 현장 사진(≤2 MiB, 5분 보관)
- **가상 장치**: 실제 단말 없이 정상/지연/오류/중복/미응답 상황을 재현하는 CLI 시뮬레이터

### 2.3 관리자 웹

- 로그인/로그아웃, Bearer 토큰 세션
- 장치 현황: 온라인 상태, 배터리, 카메라, VLM 상태, 최근 관찰 미리보기
- 보고·이벤트 타임라인(페이징, 상세 팝업, 이력 삭제)
- 실시간 질의: 장치 선택 → 질의 전송 → 상태 폴링 → 답변 표시
- AI 대화: 상황 분석, 기간 비교, 감시 생성/조회/제어, 출처 표시, 중지
- 감시 목록/최근 감시 알림, 상태 필터, 읽음 처리
- 미해제 알람 패널, critical 경고음, 전체화면, 다크 테마
- 데스크톱·태블릿·모바일 반응형 레이아웃

---

## 3. 동작 구조

```text
┌──────────────────────────┐        ┌──────────────────────────────┐
│  현장 장치 (Android)      │        │  서버 (FastAPI, 단일 프로세스) │
│                          │        │                              │
│  Camera2 촬영            │  텍스트 │  WS /ws/v1/devices/{id}      │
│        ↓                 │  만 전송 │        ↓                     │
│  로컬 VLM 추론           │ ──────▶ │  프로토콜 검증·중복 제거       │
│  (이미지 → 텍스트)        │         │  SQLite 저장 (보고/이벤트/질의) │
│        ↓                 │ ◀────── │  질의 전달 / ACK              │
│  report / event / 결과    │         │        ↓                     │
│  오프라인 큐 · 재연결     │         │  AI Agent · 감시 · 알람        │
└──────────────────────────┘         │        ↓                     │
                                     │  관리자 REST API              │
                                     └──────────────┬───────────────┘
                                                    │
                                     ┌──────────────▼───────────────┐
                                     │  관리자 웹 (같은 프로세스)     │
                                     │  현황 · 타임라인 · 질의 · AI   │
                                     └──────────────────────────────┘
```

- 이미지·영상·오디오는 WebSocket으로 전송하지 않습니다.
- 유일한 이미지 경로는 **관리자가 명시 요청하고 장치가 허용한 현장 사진 1장**이며,
  인증된 HTTPS PUT/GET으로 업로드되고 5분 후 삭제됩니다.
- 서버는 연결 상태를 메모리에만 보관합니다. 재시작하면 모든 장치가 오프라인이 되고
  진행 중이던 질의는 실패 처리됩니다(영구 재시도 큐 없음).

---

## 4. 저장소 구성

```text
.
├── server/
│   ├── app/              # FastAPI 앱, 프로토콜, DB, Agent, 감시, SMS, 사진
│   ├── tests/            # pytest 테스트 + 브라우저/실LLM 인수 스크립트
│   └── requirements.txt
├── simulator/
│   └── virtual_device.py # 가상 장치 CLI (장애 주입 모드 포함)
├── web/                  # 관리자 웹 (HTML/CSS/JS, 프레임워크 없음)
├── AndroidApp/           # 현장 장치 앱 (Kotlin + Jetpack Compose)
│   └── app/src/main/java/com/example/connectvlm/
├── prompts/              # Agent/분석/감시 프롬프트 (Markdown)
├── docs/                 # 프로토콜·요구사항·결정기록·운영 문서
├── config.json           # 로컬 LLM 연결/모델 설정
├── runtime-config.json   # 감시·스케줄러·Agent·SMS 정책
└── .env.example          # 환경변수 템플릿 (예시 값만)
```

| 경로 | 역할 |
|---|---|
| `server/app/main.py` | FastAPI 앱, 관리자 REST, 장치 WebSocket, lifespan |
| `server/app/protocol.py` | 봉투(envelope)·payload 검증 |
| `server/app/db.py` | SQLite 스키마 및 쿼리 |
| `server/app/agent*.py` | AI Agent, 도구, 감시 연동 |
| `server/app/monitor_*.py` | 감시 Job·조건 평가·알림·스케줄러 |
| `server/app/photos.py` | 현장 사진 요청/업로드/보관 |
| `server/app/sms.py` | SMS 발송 명령·결과 처리 |
| `web/index.html`, `app.js`, `styles.css` | 관리자 웹 UI |
| `simulator/virtual_device.py` | 가상 장치 시뮬레이터 |
| `AndroidApp/app/src/main/` | Android 앱 소스·리소스·매니페스트 |

---

## 5. 기술 스택

| 구분 | 사용 기술 |
|---|---|
| 서버 | Python 3.12, FastAPI, Uvicorn, Starlette, APScheduler 3.11 |
| 데이터 | SQLite (파일 기반, 별도 마이그레이션 도구 없음) |
| LLM 연동 | OpenAI 호환 `/v1/chat/completions` (로컬 모델), `openai` SDK |
| 이미지 처리 | Pillow (사진 리사이즈·메타데이터 제거) |
| 웹 | 순수 HTML/CSS/JavaScript (SPA 프레임워크·번들러 없음) |
| Android | Kotlin 2.2.10, Jetpack Compose (BOM 2026.02.01), AGP 9.4.1, Gradle 9.6 |
| Android 지원 | minSdk 24 / target·compileSdk 37, Java 11 소스 호환 |
| 테스트 | pytest, pytest-asyncio, httpx, websockets, CDP 기반 브라우저 검증 |

---

## 6. 사전 요구사항

- **Python 3.12** (3.12.3 환경에서 검증)
- **로컬 OpenAI 호환 LLM/VLM 엔드포인트** (AI Agent·기간 분석·감시 평가에 사용)
  - 기본값: `http://127.0.0.1:9000/v1` (`config.json`)
  - 서버는 모델 서버를 직접 실행하지 않습니다. 이미 실행 중인 로컬 엔드포인트를 사용합니다.
- **Android Studio** (AGP 9.4.1 / Gradle 9.6 호환, 내장 JDK 사용 권장)
  - 실기기 또는 에뮬레이터(API 24 이상), 카메라 권한
- **(선택) Chromium/Headless Shell** — 브라우저 UI 검증 스크립트 실행 시
- 서버와 장치가 같은 네트워크에 있거나, 장치에서 서버 주소로 접근 가능해야 합니다.

---

## 7. 설치 및 실행

### 7.1 서버

```bash
# 1) 가상환경 및 의존성
python3 -m venv .venv
.venv/bin/pip install -r server/requirements.txt

# 2) 환경변수 준비
cp .env.example .env
# .env는 "템플릿"이며 서버가 자동으로 읽지 않습니다.
# 아래처럼 셸에 직접 로드하거나 export로 지정하세요.
set -a; source .env; set +a
```

`.env`의 값은 반드시 실제 환경에 맞게 수정합니다. 비밀번호·토큰은 커밋하지 마세요.

```bash
# 3) 장치 프로비저닝 (토큰 평문은 1회만 출력, DB에는 해시만 저장)
export EDGE_VLM_DB_PATH=./data/edge_vlm.db
.venv/bin/python -m server.app.provision --device-id phone001
```

출력된 장치 토큰을 Android 앱 또는 가상 장치 실행 시 사용합니다.
같은 장치 ID로 다시 프로비저닝하면 토큰이 교체됩니다.

```bash
# 4) 서버 실행 (단일 worker 고정)
EDGE_VLM_DB_PATH=./data/edge_vlm.db \
EDGE_VLM_ADMIN_USERNAME=admin \
EDGE_VLM_ADMIN_PASSWORD='<관리자-비밀번호>' \
.venv/bin/uvicorn server.app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

- 관리자 웹: <http://127.0.0.1:8000/>
- 상태 확인: <http://127.0.0.1:8000/health> → `{"status":"ok"}`
- **`--workers 1`은 필수입니다.** WebSocket 연결과 스케줄러가 프로세스 메모리에 있습니다.
- 외부 장치에서 접속하려면 `--host 0.0.0.0`으로 열고 방화벽/프록시를 설정합니다.
  실제 배포에서는 반드시 HTTPS/WSS를 사용하세요.

추가 관리자 계정은 서버와 같은 DB 경로를 지정해 CLI로 생성합니다.
비밀번호는 터미널 숨김 입력으로 두 번 입력하며, 명령 인자나 파일에 남기지 않습니다.

```bash
EDGE_VLM_DB_PATH=./data/edge_vlm.db .venv/bin/python -m server.app.admin_accounts_cli \
  create --username operator

EDGE_VLM_DB_PATH=./data/edge_vlm.db .venv/bin/python -m server.app.admin_accounts_cli \
  reset-password --username operator
```

### 7.2 가상 장치 (시뮬레이터)

별도 터미널에서 실행합니다. 실제 Android 단말 없이 서버 동작을 확인할 수 있습니다.

```bash
.venv/bin/python -m simulator.virtual_device \
  --server ws://127.0.0.1:8000 \
  --device-id phone001 \
  --token <TOKEN> \
  --reports 2 --event --status
```

| 옵션 | 설명 |
|---|---|
| `--reports N` | 주기 보고 전송 횟수 |
| `--event` | 이벤트 메시지 전송 |
| `--status` | 상태(배터리/카메라/VLM) 보고 |
| `--delay SEC` | 동작 간 지연 |
| `--queue PATH` | 미확인 메시지 큐 파일 경로 |
| `--mode` | 장애 주입 모드(아래 표) |

| `--mode` | 재현 상황 |
|---|---|
| `normal` | 정상 동작 |
| `camera-fail` | 카메라 촬영 실패 |
| `vlm-fail` | VLM 추론 실패 |
| `busy` | 질의 처리 중 `DEVICE_BUSY` 응답 |
| `always-busy` | 항상 사용 중으로 응답 |
| `slow` | 느린 응답 |
| `no-ack` | ACK 미전송 |
| `no-result` | 질의 결과 미전송 |
| `no-hello` | 핸드셰이크 생략(5초 후 종료 확인) |

### 7.3 Android 앱

1. Android Studio에서 `AndroidApp/` 디렉터리를 엽니다.
2. Gradle 동기화 후 `app` 구성을 실행합니다.
3. 앱 상단의 서버 설정에서 다음 값을 입력합니다.
   - **서버 주소**: `ws://<서버-IP>:8000` 또는 `wss://<도메인>`
     (`/ws/v1/devices` 경로는 앱이 자동으로 붙입니다)
   - **장치 ID / 장치 토큰**: 프로비저닝 시 사용한 값
   - **VLM 엔드포인트 / 모델명**: 예) `http://<LLM-서버-IP>:8000/v1`, `Qwen2-VL-2B`
4. 카메라·SMS·알림 권한을 허용하고, 장시간 감시 시 배터리 최적화 예외를 설정합니다.
5. 헤더의 연결 상태가 온라인이 되고 로그에 `hello_ack`가 보이면 정상입니다.

빌드/테스트 명령(개발자용):

```bash
cd AndroidApp
./gradlew assembleDebug        # 디버그 APK 빌드
./gradlew testDebugUnitTest    # JVM 단위 테스트
./gradlew connectedAndroidTest # 실기기/에뮬레이터 계측 테스트
```

> 에뮬레이터에서 `localhost`는 호스트 PC를 가리키지 않습니다. 앱은 VLM 주소에 대해
> `localhost` → `10.0.2.2` 자동 재시도를 수행하지만, 실기기에서는 PC의 LAN IP를
> 직접 입력해야 합니다.
>
> 개발 단계에서는 HTTP/WS 평문 통신을 허용합니다. 운영 배포에서는 HTTPS/WSS만
> 사용하고 평문 허용 설정을 제거하세요.

### 7.4 로컬 LLM/VLM 연결

서버의 LLM 연결은 `config.json`, 운영 정책과 프롬프트 경로는 `runtime-config.json`에서
설정합니다. 두 파일 모두 서버 시작 시 검증·캐시되며, 값을 바꾸면 서버를 재시작해야 합니다.

```jsonc
// config.json (요약)
{
  "server": { "heartbeat_interval_sec": 60 },
  "llm": {
    "api_type": "openai_compatible",
    "base_url": "http://127.0.0.1:9000/v1",
    "model": "<로컬-모델명>",
    "api_key_env": "LOCAL_LLM_API_KEY"   // 키는 이 환경변수에서만 읽음
  }
}
```

- API 키는 JSON에 쓰지 않고, `llm.api_key_env`가 가리키는 **환경변수**로만 전달합니다.
- `runtime-config.json`은 감시 기본값/한도, 스케줄러 동시성, Agent 반복·도구·시간 한도,
  SMS 속도 제한, 프롬프트 파일 경로를 정의합니다.
- 프롬프트 상대 경로는 `runtime-config.json`이 있는 디렉터리 기준입니다.
- 공용 OpenAI API를 호출하지 않습니다. 구성된 **로컬 엔드포인트만** 사용합니다.

---

## 8. 환경 설정

서버는 `EDGE_VLM_*` 환경변수를 **import 시점**에 읽습니다. 변경 후에는 항상 재시작하세요.
`.env`는 자동 로드되지 않습니다.

| 변수 | 기본값 | 설명 |
|---|---|---|
| `EDGE_VLM_DB_PATH` | `./data/edge_vlm.db` | SQLite 파일 경로 |
| `EDGE_VLM_ADMIN_USERNAME` | `admin` | 기본 관리자 계정명 |
| `EDGE_VLM_ADMIN_PASSWORD` | (없음) | 기본 관리자 비밀번호 |
| `EDGE_VLM_REQUIRE_ADMIN_AUTH` | `true` | 관리자 API 인증 필수 여부(로컬 개발 외 `true` 유지) |
| `EDGE_VLM_HELLO_TIMEOUT_SEC` | `5` | `hello` 수신 제한 시간 |
| `EDGE_VLM_MAX_MESSAGE_BYTES` | `65536` | WebSocket 메시지 최대 크기 |
| `EDGE_VLM_QUERY_TIMEOUT_DEFAULT_SEC` | `60` | 질의 기본 타임아웃 |
| `EDGE_VLM_CONFIG_PATH` | `./config.json` | LLM 설정 파일 경로 |
| `EDGE_VLM_RUNTIME_CONFIG_PATH` | `./runtime-config.json` | 운영 정책 설정 파일 경로 |
| `LOCAL_LLM_API_KEY` | (없음) | `config.json`의 `llm.api_key_env`가 가리키는 키 |

`EDGE_VLM_MONITOR_*`, `EDGE_VLM_AGENT_*` 값이 설정되면 `runtime-config.json`보다 우선합니다.
자세한 항목은 [`docs/runtime-configuration.md`](docs/runtime-configuration.md)를 참고하세요.

---

## 9. 사용 방법

1. 브라우저에서 서버 주소(`http://127.0.0.1:8000/`)에 접속해 관리자 계정으로 로그인합니다.
2. **장치 현황**에서 온라인 장치와 배터리/카메라/VLM 상태를 확인합니다.
3. **실시간 질의**에서 장치를 선택하고 질문을 보내면, 장치가 새로 촬영한 프레임을 분석해 답합니다.
4. **AI 현장눈과 대화**에서 "지난 1시간 phone001 상황을 정리해 줘"처럼 자연어로 질문하거나,
   감시를 만들고 조회·일시정지·취소할 수 있습니다.
5. **감시 목록**에서 조건 기반/주기 질의 감시를 등록하고 상태를 관리합니다.
6. **알람 현황**과 타임라인에서 warning/critical 이벤트를 확인하고 읽음 처리합니다.
7. 장치 상세의 사진 요청으로 현장 사진 1장을 요청할 수 있습니다(장치에서 사진 공유 허용 시).
8. **기록 삭제**는 보고/이벤트/질의 이력을 모두 지우며 되돌릴 수 없습니다.

> 웹 UI는 열려 있는 브라우저에서만 실시간으로 갱신됩니다. OS Push·문자·메일 알림은
> 제공하지 않습니다.

---

## 10. 테스트 및 검증

```bash
# 서버 전체 테스트 (로컬 LLM API는 모킹되며 키/네트워크 불필요)
.venv/bin/python -m pytest server/tests/ -q

# 특정 영역만
.venv/bin/python -m pytest server/tests/test_photos.py -q
.venv/bin/python -m pytest server/tests/ -k test_P05

# 웹 자바스크립트 문법 확인
node --check web/app.js

# 브라우저 UI 검증 (Chromium/Headless Shell 필요, CDP 사용)
.venv/bin/python server/tests/agent_ui_browser.py --dashboard
.venv/bin/python server/tests/agent_ui_browser.py --monitor --dark
.venv/bin/python server/tests/agent_ui_browser.py --photos
```

- 서버 테스트는 **654개 통과**(2026-11-01 기준)를 기준선으로 합니다.
- Android 단위 테스트는 `AndroidApp/`에서 `./gradlew testDebugUnitTest`로 실행합니다.
- 실LLM 인수 스크립트는 선택 사항이며, 임시 DB와 합성 장치를 사용합니다.
  운영 DB를 가리키지 마세요.
  - `.venv/bin/python server/tests/live_agent_browser.py`
  - `.venv/bin/python -m server.tests.live_monitor_agent`

---

## 11. 보안 및 운영 주의사항

- **관리자 인증**: `EDGE_VLM_REQUIRE_ADMIN_AUTH=true`를 유지하세요. 로컬 개발에서만 해제합니다.
- **전송 구간 암호화**: `ws://`는 로컬호스트 개발용입니다. 실제 배포는 HTTPS/WSS와
  인증서 검증을 사용하세요.
- **장치 토큰**: 서버는 해시만 저장하며 평문은 프로비저닝 시 1회만 출력됩니다.
  토큰을 로그·쿼리스트링·저장소에 남기지 마세요.
- **비밀정보**: API 키는 환경변수로만 전달하고, `.env`·DB·프롬프트·git에 커밋하지 마세요.
- **이미지 정책**: WebSocket은 텍스트 전용입니다. 현장 사진은 명시 요청·단말 허용·
  인증된 HTTPS·5분 보관 조건에서만 1장 업로드됩니다.
- **단일 worker**: Uvicorn worker를 1개로 유지하세요. 여러 worker를 쓰면 WebSocket 연결과
  스케줄러 상태가 분리됩니다.
- **백업**: 운영 데이터는 `EDGE_VLM_DB_PATH`의 SQLite 파일입니다. 서버를 중지한 뒤
  파일을 백업하세요.
- **해석 책임**: VLM/LLM 결과는 참고 정보이며 안전 보장이 아닙니다. UI와 운영 절차에서
  이 점을 유지하세요.

---

## 12. 알려진 제한 사항

- **현장 연동 검증(M5) 미완료**: 실제 Android 단말·카메라·로컬 VLM과의 통합 인수,
  LTE/5G 전환, 장시간 운전 시험은 아직 검증되지 않았습니다.
- **단일 관리자 권한 모델**: 추가 계정을 만들어도 모든 장치·이력에 같은 범위로 접근합니다.
  계정별 ACL은 없습니다.
- **서버 재시작 시 상태 초기화**: 연결은 메모리에만 있어 재시작하면 모든 장치가 오프라인이
  되고 진행 중 질의는 실패합니다. 영구 재시도 큐는 없습니다.
- **실시간 알림 범위**: 열려 있는 관리자 웹에서만 표시됩니다. OS Push/문자/메일은 없습니다.
- **감시의 한계**: `event_driven` 감시는 보고가 도착해야 평가할 수 있고,
  `periodic_query`는 촬영 사이의 사건을 놓칠 수 있습니다. 상시 감시를 보장하지 않습니다.
- **선택 확장**: SMS와 사진은 `sms_v1`/`photo_v1` 협상이 성공한 장치에서만 동작합니다.
  사진은 5분 후 삭제되며 영상·스트리밍은 지원하지 않습니다.
- **웹 UI**: 장치·타임라인·질의는 REST 폴링, 감시 알림은 관리자 SSE로 갱신합니다.
  별도 프론트엔드 빌드/번들러가 없습니다.
- **모바일 앱 구조**: 단일 ViewModel/단일 화면 구조로, 확장 시 리팩터링이 필요할 수 있습니다.

---

## 13. 관련 문서

| 문서 | 내용 |
|---|---|
| [`docs/edge_vlm_websocket_protocol_v1.0.md`](docs/edge_vlm_websocket_protocol_v1.0.md) | WebSocket 통신 계약(최우선 기준) |
| [`docs/edge_vlm_mvp_requirements_v1.0.md`](docs/edge_vlm_mvp_requirements_v1.0.md) | 제품 요구사항(AND/SRV/WEB/NFR) |
| [`docs/implementation-plan.md`](docs/implementation-plan.md) | 단계별 개발 계획과 완료 게이트 |
| [`docs/decisions.md`](docs/decisions.md) | 아키텍처 결정 기록(E-01~) |
| [`docs/runtime-configuration.md`](docs/runtime-configuration.md) | 런타임 설정과 환경변수 |
| [`docs/agent.md`](docs/agent.md) | AI Agent API·도구·SSE 동작 |
| [`docs/monitor-jobs.md`](docs/monitor-jobs.md) | 감시 Job API·조건 평가·알림 |
| [`docs/edge_vlm_sms_protocol_v1.0.md`](docs/edge_vlm_sms_protocol_v1.0.md) | SMS 확장 계약(`sms_v1`) |
| [`docs/edge_vlm_photo_protocol_v1.0.md`](docs/edge_vlm_photo_protocol_v1.0.md) | 현장 사진 확장 계약(`photo_v1`) |
| [`AndroidApp/AGENTS.md`](AndroidApp/AGENTS.md) | Android 앱 구조·설정·개발 시 주의사항 |
| [`docs/development.md`](docs/development.md) | 서버·웹·가상 장치 개발 상세, 요구사항→테스트 매핑, 진단 기록 |

---

## 14. 기여 및 문의

- 버그 신고·기능 제안은 저장소의 이슈 트래커를 이용해 주세요.
- 변경 전 관련 계약 문서(`docs/`)와 결정 기록을 먼저 확인해 주세요.
  통신 계약 필드·HTTP 상태 코드·오류 코드를 임의로 변경하면 안 됩니다.
- 코드 변경 시 해당 동작을 검증하는 테스트를 함께 추가하고, 실행하지 못한 검증은
  `not run`으로 명시해 주세요.
- 사용자에게 보이는 문구와 문서는 한국어를 기준으로 합니다.
