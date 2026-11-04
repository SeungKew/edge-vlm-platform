# AI 현장눈 (Edge VLM Platform)

스마트폰 카메라와 온디바이스 VLM이 현장을 분석하고, 서버 AI Agent가 그 결과를
축적·요약·감시하는 **엣지 AI 기반 현장 관제 플랫폼**입니다.

기존 CCTV 관제는 카메라·통신 인프라 구축 비용이 크고, 영상을 지속적으로 전송·저장하는
과정에서 통신비와 개인정보 노출 우려가 있습니다. 이 프로젝트는 **영상을 서버로 보내지
않고** 스마트폰 안에서 VLM(Vision Language Model)으로 영상을 분석한 뒤, **텍스트 결과만**
서버로 전송합니다. 서버의 LLM Agent는 과거 기록을 조회하고 필요하면 스마트폰에 추가
질의하며, 자연어로 설정된 조건에 따라 현장을 감시합니다.

> VLM/LLM 분석 결과는 "위험 가능성에 대한 참고 정보"이며, 안전을 보장하는 판정이 아닙니다.
> 중요한 판단에는 관리자의 확인이 필요합니다.

---

## 목차

1. [시스템 구성](#1-시스템-구성)
2. [접속 주소](#2-접속-주소)
3. [주요 기능](#3-주요-기능)
4. [AI 모델 구성](#4-ai-모델-구성)
5. [사전 준비](#5-사전-준비)
6. [실행 방법 1 — 제공된 앱 + 운영 서버](#6-실행-방법-1--제공된-앱--운영-서버)
7. [실행 방법 2 — 소스코드 직접 실행](#7-실행-방법-2--소스코드-직접-실행)
8. [작동 방법](#8-작동-방법)
9. [환경 설정](#9-환경-설정)
10. [테스트 및 검증](#10-테스트-및-검증)
11. [보안 및 운영 주의사항](#11-보안-및-운영-주의사항)
12. [알려진 제약 사항](#12-알려진-제약-사항)
13. [관련 문서](#13-관련-문서)
14. [문의](#14-문의)

---

## 1. 시스템 구성

```text
┌──────────────────────────┐        ┌──────────────────────────────┐
│  스마트폰 (엣지 AI)       │        │  중앙 웹서버 (FastAPI)        │
│                          │        │                              │
│  Camera2 촬영            │  텍스트 │  WebSocket /ws/v1/devices/{id}│
│        ↓                 │  만 전송 │        ↓                     │
│  로컬 VLM 추론           │ ──────▶ │  프로토콜 검증·중복 제거       │
│  (Gemma-4-E4B-it)        │         │  SQLite 저장                  │
│        ↓                 │ ◀────── │  질의 전달 / ACK              │
│  report / event / 결과    │         │        ↓                     │
│  오프라인 큐 · 재연결     │         │  AI Agent · 감시 · 알람        │
└──────────────────────────┘         │        ↓                     │
                                     │  관리자 REST API              │
                                     └──────────────┬───────────────┘
                                                    │
                                     ┌──────────────▼───────────────┐
                                     │  관리자 웹 (같은 프로세스)     │
                                     │  현황 · 타임라인 · AI 대화     │
                                     └──────────────────────────────┘
                                     ┌──────────────────────────────┐
                                     │  AI 추론 서버 (선택)          │
                                     │  llama.cpp + Qwen3.5-122B     │
                                     └──────────────────────────────┘
```

| 구분 | 역할 |
|---|---|
| 스마트폰 (엣지 AI) | 카메라 촬영, 로컬 VLM 분석, 보고/이벤트 전송, 서버 질의 응답 |
| 중앙 웹서버 | WebSocket 수신, SQLite 저장, 관리자 REST, AI Agent·감시·알람 |
| AI 추론 서버 | 중앙 LLM 추론(llama.cpp 등). 외부 OpenAI 호환 LLM 서비스로 대체 가능 |
| 관리자 PC | 웹브라우저로 관제 화면 접속 |

- 이미지·영상·오디오는 WebSocket으로 전송하지 않습니다.
- 유일한 이미지 경로는 **관리자가 명시 요청하고 장치가 허용한 현장 사진 1장**이며,
  인증된 HTTPS PUT/GET으로 업로드되고 5분 후 삭제됩니다.
- 서버는 연결 상태를 메모리에만 보관합니다. 재시작하면 모든 장치가 오프라인이 되고
  진행 중이던 질의는 실패 처리됩니다(영구 재시도 큐 없음).

---

## 2. 접속 주소

| 구분 | 주소 | 비고 |
|---|---|---|
| 소스 저장소 | <https://gitlab.aigov.go.kr/skjang74/edge-vlm-platform> | GitLab |
| 시험용 웹 관제 | <https://www.skjlab.xyz> | 운영/시험 서버 (**내부적으로 아래로 포워딩됨**) |
| 로컬 웹 관제 | <http://localhost:8000> | 소스 실행 시 |
| 상태 확인 | <http://localhost:8000/health> | `{"status":"ok"}` |
| 장치 WebSocket | `wss://<호스트>/ws/v1/devices/{device_id}` | 로컬은 `ws://localhost:8000/...` |
| Android APK | `AndroidApp/release/app-release.apk` | 릴리스 빌드 |
| Android 디버그 APK | `AndroidApp/app-debug.apk` | 디버그 빌드 |

- 시험용 웹 관제의 테스트 계정은 운영 담당자에게 문의하세요.
  **별도 제출한 구동안내서에서 임시 계정 확인**

---

## 3. 주요 기능

### 3.1 스마트폰 엣지 AI

- **로컬 VLM 분석**: 촬영한 영상을 기기 안에서 분석해 텍스트 설명 생성 (영상 미전송)
- **자동 주기 보고**: 설정한 간격으로 촬영 → 분석 → `report` 전송
- **이벤트 규칙**: 규칙별 프롬프트 결과에 `[yes]`가 포함되면 `event` 전송 및 로컬 SMS 알림
- **서버 질의 응답**: 서버 `query` 수신 → 즉시 ACK → 새 프레임 촬영 → 분석 → `query_result`
- **오프라인 큐**: `report`/`event`를 파일 큐에 저장하고 재연결 시 원본 `message_id`로 재전송
- **상태 하트비트**: 배터리·카메라·VLM 상태를 주기적으로 전송
- **포그라운드 서비스**: 화면이 꺼져도 감시가 유지되도록 카메라/데이터 동기화 서비스 유지
- **선택 확장**: 서버 발송 SMS(`sms_v1`), 서버 요청 현장 사진(`photo_v1`, 기본 OFF)
- **실시간 통신 로그**: 앱 하단에서 WebSocket/카메라/SMS/사진 동작 확인

### 3.2 서버 AI Agent

- **WebSocket 계약 v1.0**: `hello`/`hello_ack`, 5초 핸드셰이크, 64 KiB 제한,
  `(device_id, message_id)` 중복 제거, DB 커밋 후 ACK
- **비동기 질의**: `POST 202 + request_id` → `GET` 폴링, 장치당 1개 동시 질의,
  타임아웃/오프라인/재시작 처리
- **자연어 질의응답**: 로컬 LLM의 tool calling으로 장치·이력·이벤트 조회, 기간 비교,
  부분 답변과 출처 제공 (SSE 스트리밍)
- **자율 감시**: 자연어로 감시 Job 등록, 조건 평가, 일시정지/재개/취소/만료
- **알람**: warning/critical 이벤트 알람, 읽음/해제 상태 관리
- **선택 확장**: SMS 발송(속도 제한·중복 방지·결과 재전송), 현장 사진(≤2 MiB, 5분 보관)
- **가상 장치**: 실제 단말 없이 정상/지연/오류/중복/미응답 상황을 재현하는 CLI 시뮬레이터

### 3.3 관리자 웹

- 로그인/로그아웃, Bearer 토큰 세션
- **장치 현황**: 온라인 상태, 배터리, 카메라, VLM 상태, 최근 관찰 미리보기
- **보고·이벤트 타임라인**: 페이징, 상세 팝업, 기간별 이력 삭제
- **실시간 질의**: 장치 선택 → 질의 전송 → 상태 폴링 → 답변 표시
- **AI 현장눈과 대화**: 상황 분석, 변화 비교, 감시 생성/조회/제어, 출처 표시, 중지
- **감시 목록 / 최근 감시 알림**: 상태 필터, 읽음 처리
- 미해제 알람 패널, critical 경고음, 전체화면, 다크 테마
- 데스크톱·태블릿·모바일 반응형 레이아웃

---

## 4. AI 모델 구성

| 구분 | 스마트폰 엣지 AI | 중앙 서버 AI |
|---|---|---|
| 적용 모델 | `Gemma-4-E4B-it` | `Qwen3.5-122B-A10B` |
| 모델 유형 | VLM (시각언어모델) | LLM (대규모 언어모델) |
| 추론 엔진 | OlliteRT (LiteRT 기반) | llama.cpp |
| 연결 방식 | 로컬 OpenAI 호환 API | OpenAI 호환 API |
| 주요 역할 | 카메라 영상 분석, 텍스트 생성 | 자연어 질의응답, Agent 판단, Tool Calling |

- AI 모델을 변경할 때는 **OpenAI 호환 API 연결**과 **Tool Calling 지원**이 필수입니다.
- 중앙 서버 LLM 연결은 `config.json`의 `llm.base_url`, `llm.model`과
  환경변수 `LOCAL_LLM_API_KEY`로 설정합니다.
- 스마트폰 모델은 OlliteRT 앱에서 내려받아 실행하며, 모델명은 앱의 **LLM 모델명**에
  입력합니다.
- 모의데이터 파일은 별도로 필요하지 않습니다. 스마트폰이 실제로 촬영한 현장을
  분석한 텍스트로 주요 기능을 시연할 수 있습니다.

---

## 5. 사전 준비

### 5.1 실행 환경

| 구분 | 실행 환경 |
|---|---|
| 스마트폰 (엣지 AI) | Android 13 이상 권장 (앱 minSdk 24) |
| 중앙 웹서버 | Linux (Ubuntu 22.04 LTS 이상 권장) |
| AI 추론 서버 | Linux 기반 GPU 서버 (외부 LLM 서비스 활용 가능) |
| 관리자 PC | Windows, macOS, Linux |
| 웹브라우저 | Google Chrome, Firefox, Microsoft Edge |

### 5.2 필요 소프트웨어

| 구분 | 소프트웨어 | 용도 |
|---|---|---|
| 스마트폰 | AI 현장눈 Android 앱 | 카메라 영상 취득 및 로컬 VLM 분석 |
| 스마트폰 | OlliteRT + Gemma-4-E4B-it | 로컬 VLM 추론 서버 |
| 중앙 웹서버 | Python 3.10 이상 (3.12 권장), FastAPI, Uvicorn | 웹서비스 및 WebSocket 통신 |
| 데이터베이스 | SQLite | 관찰 기록, 이벤트, 감시 작업 관리 |
| AI 추론 서버 | llama.cpp, Qwen3.5-122B-A10B | 서버 AI Agent 및 자연어 분석 |

### 5.3 권장 하드웨어 사양

| 구분 | 권장 사양 |
|---|---|
| 스마트폰 | Android 스마트폰, RAM 12 GB 이상 권장, 카메라 및 로컬 VLM 구동 지원<br>본 과제에서는 삼성 갤럭시 S25에서 시험 |
| 중앙 웹서버 | CPU 4코어 이상, RAM 8 GB 이상, 저장공간 20 GB 이상 |
| AI 추론 서버 | GPU 가속 환경 (모델에 따라 다름)<br>본 과제에서는 128 GB 통합 메모리 환경에서 시험 |

### 5.4 실행 방법 구분

| 구분 | 실행 방법 | 특징 |
|---|---|---|
| 방법 1 | 제공된 APK 및 운영 웹서버 이용 | 개발환경 없이 즉시 체험 |
| 방법 2 | 소스코드 직접 빌드·실행 | Android 앱 및 서버의 구현·동작 검증 |

---

## 6. 실행 방법 1 — 제공된 앱 + 운영 서버

### 6.1 스마트폰 로컬 VLM 실행환경 설치

① **OlliteRT 설치**

1. 스마트폰에서 OlliteRT GitHub Releases 페이지에 접속합니다.
   <https://github.com/NightMean/OlliteRT/releases>
2. 최신 버전(예: v0.9.7)을 선택하고 Assets에서 APK 파일을 내려받습니다.
3. Android용 APK를 설치합니다.
4. OlliteRT 앱을 실행하고 필요한 권한을 허용합니다.

② **Gemma 4 E4B 모델 다운로드**

1. OlliteRT 앱의 **Models** 화면을 엽니다.
2. 모델 목록에서 `Gemma-4-E4B-it`을 선택합니다.
3. **Download**를 눌러 모델 파일을 내려받습니다.

③ **로컬 VLM 추론 서버 실행**

1. OlliteRT에서 내려받은 `Gemma-4-E4B-it` 모델을 선택합니다.
2. 지원되는 경우 GPU 가속을 설정합니다.
3. **Start Server**를 눌러 로컬 추론 서버를 실행합니다.
4. **Status** 화면에서 실행 상태와 API 주소를 확인합니다.

### 6.2 AI 현장눈 Android 앱 설치 및 실행

1. 저장소에서 APK를 내려받습니다.
   - `AndroidApp/release/app-release.apk` (릴리스)
   - `AndroidApp/app-debug.apk` (디버그)
2. 스마트폰에 APK를 설치하고 실행합니다.
3. 카메라 접근 등 필요한 권한을 허용합니다.
4. 상단 톱니바퀴에서 **앱 및 모델 설정**을 열고 다음을 확인합니다.
   - **로컬 LLM API Endpoint URL**: OlliteRT Status 화면에 표시된 API 주소
   - **LLM 모델명**: `Gemma-4-E4B-it`
5. VLM 연결을 테스트합니다.
   1. 현장이나 특정 사진 앞에서 **📷 후면카메라**를 누릅니다.
   2. 질의 창에 `현장 설명해줘`를 입력하고 **🚀 VLM질의**를 누릅니다.
   3. 아래 VLM 응답 창을 누르면 전체 내용을 확인할 수 있습니다.
6. 서버 연결 설정을 엽니다. (`서버` 옆 **▼ 설정**)
   - **장치 ID**: 서버에서 프로비저닝한 장치 ID (예: `phone001`)
   - **서버 WSS**: 운영 서버 주소 (예: `wss://www.skjlab.xyz`)
   - **장치 토큰**: 서버에서 생성한 장치 인증 키
7. **서버 연결**을 눌러 연결하고 상단에서 온라인 상태를 확인합니다.
8. 자동 감시를 사용하려면 **자동 모니터링 & 주기 보고** 스위치를 ON으로 설정합니다.
9. 앱 맨 아래 **실시간 통신 로그**에서 보고 전송과 ACK를 확인합니다.


### 6.3 관리자 웹 관제 시스템 실행

1. 웹브라우저 주소창에 <https://www.skjlab.xyz>를 입력합니다.
2. 테스트용 계정으로 로그인합니다.
   - 사용자: `operator`
   - 비밀번호: 별도 제공
3. **장치 현황**(좌측 상단)에서 연결된 스마트폰을 확인합니다.
4. **보고·이벤트 타임라인**에서 VLM 분석 결과를 확인합니다.
5. **AI 현장눈과 대화**에서 현장에 자연어로 질의합니다.

### 6.4 주요 기능 체험

| 구분 | 자연어 명령 예시 |
|---|---|
| 현장 상황 확인 | "현재 1번 현장 상황을 알려줘." |
| 기간별 변화 분석 | "지난 1시간 동안 어떤 변화가 있었어?" |
| AI Agent 추가 관찰 | "현재 현장에 사람이 있는지 다시 확인해 줘." |
| 자율 감시 등록 | "앞으로 10분 동안 사람이 나타나면 알려줘. 010-XXXX-XXXX으로 알려줘." |
| 감시 작업 조회 | "현재 실행 중인 감시 작업을 보여줘." |

---

## 7. 실행 방법 2 — 소스코드 직접 실행

### 7.1 서버

```bash
# 1) 가상환경 및 의존성
python3 -m venv .venv
.venv/bin/pip install -r server/requirements.txt

# 2) 환경변수 준비 (.env는 템플릿이며 서버가 자동으로 읽지 않음)
cp .env.example .env
set -a; source .env; set +a

# 3) 장치 프로비저닝 (토큰 평문은 1회만 출력, DB에는 해시만 저장)
export EDGE_VLM_DB_PATH=./data/edge_vlm.db
.venv/bin/python -m server.app.provision --device-id phone001
```

```bash
# 4) 서버 실행 (단일 worker 고정)
EDGE_VLM_DB_PATH=./data/edge_vlm.db \
EDGE_VLM_ADMIN_USERNAME=admin \
EDGE_VLM_ADMIN_PASSWORD='<관리자-비밀번호>' \
LOCAL_LLM_API_KEY='<로컬-LLM-키>' \
.venv/bin/uvicorn server.app.main:app --host 0.0.0.0 --port 8000 --workers 1
```

- 브라우저에서 <http://localhost:8000>에 접속해 웹 화면을 확인합니다.
- **`--workers 1`은 필수입니다.** WebSocket 연결과 스케줄러가 프로세스 메모리에 있습니다.
- 개발 중 자동 재시작이 필요하면 `--reload`를 추가할 수 있습니다. 이때도 worker는 1개로
  유지하세요.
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

### 7.2 Android 앱 빌드 및 실행

1. Android Studio에서 `AndroidApp/` 디렉터리를 엽니다.
2. Gradle 동기화 후 `app` 구성을 실행합니다.
3. 앱 설정에서 서버 WSS, 장치 ID, 장치 토큰, 로컬 LLM API 주소, 모델명을 입력합니다.

```bash
cd AndroidApp
./gradlew assembleDebug        # 디버그 APK 빌드
./gradlew testDebugUnitTest    # JVM 단위 테스트
./gradlew connectedAndroidTest # 실기기/에뮬레이터 계측 테스트
```

> 개발 단계에서는 HTTP/WS 평문 통신을 허용합니다. 운영 배포에서는 HTTPS/WSS만
> 사용하고 평문 허용 설정을 제거하세요.

### 7.3 전체 시스템 통합 실행 순서

1. 중앙 LLM 추론 서버 실행 (외부 LLM 서비스 이용 시 불필요)
2. FastAPI 웹 서버 실행
3. 스마트폰 OlliteRT 실행 및 `Gemma-4-E4B-it` 모델 로딩
4. AI 현장눈 Android 앱 실행
5. Android 앱에서 WebSocket 서버 연결
6. 관리자 웹브라우저 접속
7. 장치 상태 및 분석 결과 확인
8. AI Agent 질의응답 및 감시 기능 테스트

### 7.4 로컬 LLM 연결 설정

`config.json`에서 중앙 LLM 연결을 설정하고, API 키는 환경변수로만 전달합니다.

```jsonc
{
  "server": { "heartbeat_interval_sec": 60 },
  "llm": {
    "api_type": "openai_compatible",
    "base_url": "http://127.0.0.1:9000/v1",
    "model": "Qwen3.5-122B",
    "api_key_env": "LOCAL_LLM_API_KEY"
  }
}
```

1. `config.json`의 `llm.base_url`에 LLM 서버 주소를 입력합니다.
2. `llm.model`에 모델 식별자(예: `Qwen3.5-122B`)를 입력합니다.
3. API 인증키는 환경변수 `LOCAL_LLM_API_KEY`에 설정합니다.
4. 서버를 재시작한 뒤 AI Agent의 자연어 질의응답과 Tool Calling을 확인합니다.

`runtime-config.json`은 감시 기본값/한도, 스케줄러 동시성, Agent 반복·도구·시간 한도,
SMS 속도 제한, 프롬프트 경로를 정의합니다. 값 변경 후에는 서버를 재시작해야 합니다.
프롬프트 상대 경로는 `runtime-config.json`이 있는 디렉터리 기준입니다.

---

## 8. 작동 방법

### ① 스마트폰 엣지 AI 현장 분석 및 자동 보고

1. 스마트폰에서 OlliteRT(`Gemma-4-E4B-it`)와 **AI 현장눈** 앱을 실행합니다.
2. 중앙 서버에 연결한 뒤 보고 프롬프트에 예: "현장에 사람이 몇 명이야?"를 입력합니다.
3. **자동 모니터링 & 주기 보고**를 활성화합니다.
4. 스마트폰 VLM이 카메라 영상을 자체 분석하고 결과를 텍스트로 서버에 전송합니다.
5. 관리자 웹에서 **장치 현황**과 **보고·이벤트 타임라인**을 확인합니다.

### ② AI Agent 기반 자연어 질의 및 현장 변화 분석

1. 관리자 웹의 **AI 현장눈과 대화**에서 자연어로 질의합니다.
   - "현재 1번 현장에 사람이 있어?"
   - "지난 1시간 동안 어떤 변화가 있었어?"
2. AI Agent가 과거 기록을 조회하고, 필요하면 스마트폰 VLM에 추가 질의해 결과를 종합합니다.
3. 답변과 함께 표시되는 **출처**(장치·기간·촬영/수신 시각)를 확인합니다.

### ③ 자연어 기반 자율 감시 및 알림

1. AI Agent에 "1번 현장에 앞으로 30분 동안 사람이 나타나면 알려줘"라고 입력합니다.
2. AI Agent가 감시 조건을 해석해 감시 작업(Job)을 등록합니다.
3. 조건을 충족하면 관리자 웹에 알림을 표시하고, 설정에 따라 SMS를 전송합니다.
4. **감시 목록**과 **최근 감시 알림**에서 실행 상태와 결과를 확인합니다.

### 관리자 웹 화면

| 영역 | 내용 |
|---|---|
| 상단바 | 온라인 현황, 미처리 알람, 현재 시각, 경고음, 전체화면, 다크 모드 |
| 장치 현황 | 장치별 온라인/배터리/카메라/VLM 상태, 최근 관찰 미리보기 |
| 알람 현황 | warning/critical 알람, 개별/전체 해제 |
| AI 현장눈과 대화 | 자연어 질의, 감시 생성·조회·제어, 출처·부분 답변·중지 |
| 감시 목록 / 알림 | 상태 필터, 일시정지/재개/취소, 읽음 처리 |
| 실시간 질의 | 장치 선택, 질의 전송, 결과 폴링 |
| 보고·이벤트 타임라인 | 최신 기록 우선 표시, 상세 팝업, 기간별 이력 삭제 |

---

## 9. 환경 설정

서버는 `EDGE_VLM_*` 환경변수를 **import 시점**에 읽습니다. 변경 후에는 항상 재시작하세요.
`.env`는 자동 로드되지 않습니다.

| 변수 | 기본값 | 설명 |
|---|---|---|
| `EDGE_VLM_DB_PATH` | `./data/edge_vlm.db` | SQLite 파일 경로 |
| `EDGE_VLM_ADMIN_USERNAME` | `admin` | 기본 관리자 계정명 |
| `EDGE_VLM_ADMIN_PASSWORD` | (없음) | 기본 관리자 비밀번호 |
| `EDGE_VLM_REQUIRE_ADMIN_AUTH` | `true` | 관리자 API 인증 필수 여부(로컬 개발 외 유지) |
| `EDGE_VLM_HELLO_TIMEOUT_SEC` | `5` | `hello` 수신 제한 시간 |
| `EDGE_VLM_MAX_MESSAGE_BYTES` | `65536` | WebSocket 메시지 최대 크기 |
| `EDGE_VLM_QUERY_TIMEOUT_DEFAULT_SEC` | `60` | 질의 기본 타임아웃 |
| `EDGE_VLM_CONFIG_PATH` | `./config.json` | LLM 설정 파일 경로 |
| `EDGE_VLM_RUNTIME_CONFIG_PATH` | `./runtime-config.json` | 운영 정책 설정 파일 경로 |
| `LOCAL_LLM_API_KEY` | (없음) | `config.json`의 `llm.api_key_env`가 가리키는 키 |

`EDGE_VLM_MONITOR_*`, `EDGE_VLM_AGENT_*` 값이 설정되면 `runtime-config.json`보다 우선합니다.
자세한 항목은 [`docs/runtime-configuration.md`](docs/runtime-configuration.md)를 참고하세요.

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
- **비밀정보**: API 키와 관리자/테스트 계정 비밀번호는 환경변수나 운영 담당자를 통해
  전달하고, 저장소·JSON·프롬프트에 커밋하지 마세요.
- **이미지 정책**: WebSocket은 텍스트 전용입니다. 현장 사진은 명시 요청·단말 허용·
  인증된 HTTPS·5분 보관 조건에서만 1장 업로드됩니다.
- **단일 worker**: Uvicorn worker를 1개로 유지하세요. 여러 worker를 쓰면 WebSocket 연결과
  스케줄러 상태가 분리됩니다.
- **백업**: 운영 데이터는 `EDGE_VLM_DB_PATH`의 SQLite 파일입니다. 서버를 중지한 뒤
  파일을 백업하세요.

---

## 12. 알려진 제약 사항

- **스마트폰 성능**: 원활한 로컬 VLM 실행을 위해 GPU 가속 기능이 탑재된 스마트폰이
  필요하며(CPU 대비 체감 성능 5배 이상), 기기 성능에 따라 분석 속도와 발열이 달라집니다.
- **AI 분석 정확도**: 조명, 촬영 각도, 가림 현상 등에 따라 VLM이 대상을 잘못 인식하거나
  놓칠 수 있습니다. 중요한 안전 판단에는 관리자 확인이 필요합니다.
- **실시간성**: 주기 분석과 VLM 추론 시간이 소요되므로 모든 상황을 즉시 감지하는 것은
  보장되지 않습니다. `event_driven` 감시는 보고가 도착해야 평가할 수 있고,
  `periodic_query`는 촬영 사이의 사건을 놓칠 수 있습니다.
- **MVP 한계**: 핵심 기능과 기술적 실현 가능성을 검증하기 위한 MVP입니다. 대규모·다중
  사용자 상용 운영을 위해서는 보완이 필요하며, 데이터베이스는 SQLite에서 PostgreSQL 등으로
  변경이 필요합니다.
- **단일 관리자 권한 모델**: 추가 계정을 만들어도 모든 장치·이력에 같은 범위로 접근합니다.
  계정별 ACL은 없습니다.
- **서버 재시작 시 상태 초기화**: 연결은 메모리에만 있어 재시작하면 모든 장치가
  오프라인이 되고 진행 중 질의는 실패합니다. 영구 재시도 큐는 없습니다.
- **알림 범위**: 열려 있는 관리자 웹에서만 표시됩니다. OS Push/문자/메일은 없습니다.
- **선택 확장**: SMS와 사진은 `sms_v1`/`photo_v1` 협상이 성공한 장치에서만 동작합니다.
  사진은 5분 후 삭제되며 영상·스트리밍은 지원하지 않습니다.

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
| [`docs/development.md`](docs/development.md) | 서버·웹·가상 장치 개발 상세, 요구사항→테스트 매핑 |
| [`AndroidApp/AGENTS.md`](AndroidApp/AGENTS.md) | Android 앱 구조·설정·개발 시 주의사항 |

