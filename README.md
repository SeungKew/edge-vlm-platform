# Edge VLM — M2 (FastAPI + SQLite + 가상 장치 + 관리자 웹 UI)

M2까지 구현됨: M1(서버·DB·가상장치·P-01~P-15) + 동일 프로세스 제공 관리자 UI (`/`).
M3(Android)·M4(VLM)·M5(현장 시험)는 미구현. 통신 계약은 `docs/edge_vlm_websocket_protocol_v1.0.md`가 최우선.

## 요구사항→테스트 매핑 (원문 ID 그대로)

| 영역 | 구현 | 테스트 |
|---|---|---|
| SRV-001 장치 인증·접속 (P-01/P-02/P-13/P-15) | `server/app/main.py` WS 핸드셰이크, `db.py` 토큰 해시 검증 | `test_P01/P02/P13/P15` |
| SRV-002 검증·ACK·중복제거 (P-03/P-04/P-05/P-12) | `protocol.py` envelope/payload 검증, commit 후 ACK | `test_P03/P04/P05/P12` |
| SRV-003 비동기 질의 (P-06~P-10/P-14) | `POST 202` + WS `query` + `GET` 폴링, 0.5s 타임아웃 스위퍼 | `test_P06~P10/P14` |
| SRV-004 조회 | `GET /api/v1/devices`, `GET /api/v1/reports` | P-01/P-03/P-05에서 함께 검증 |
| SRV-005 재시작 복구 (P-15) | lifespan 시작 시 offline 초기화 + 미완료 질의 실패 처리 | `test_P15_restart_resets` |
| SRV-006 관리자 인증 | `POST /api/v1/auth/login` 단일 관리자 토큰 | `test_admin_auth_required` |
| AND-005~008 (가상) | `simulator/virtual_device.py` + 영속 미확인 큐 (P-11) | `test_simulator.py`, `test_P11` |

판단 기록: 미등록 `device_id` 질의는 명세에 코드가 없어 `404 + DEVICE_OFFLINE`로 응답 (오프라인은 `409`).

## 실행

```bash
python3 -m venv .venv && .venv/bin/pip install -r server/requirements.txt
cp .env.example .env   # 값만 예시, 실제 토큰 금지

# 장치 프로비저닝 (토큰 평문은 1회 출력, 서버는 해시만 저장)
EDGE_VLM_DB_PATH=./data/edge_vlm.db .venv/bin/python -m server.app.provision --device-id phone001

# 서버 (단일 worker 고정)
EDGE_VLM_DB_PATH=./data/edge_vlm.db EDGE_VLM_ADMIN_USERNAME=admin EDGE_VLM_ADMIN_PASSWORD=<pw> \
  .venv/bin/uvicorn server.app.main:app --host 127.0.0.1 --port 8000 --workers 1

# 가상 장치 (별도 터미널)
.venv/bin/python -m simulator.virtual_device --server ws://127.0.0.1:8000 \
  --device-id phone001 --token <TOKEN> --reports 2 --event
# 질의 모드: --mode normal|camera-fail|vlm-fail|busy|always-busy|slow|no-ack|no-result|no-hello
```

질의 예: `POST /api/v1/auth/login` → 토큰으로 `POST /api/v1/devices/phone001/queries`
`{"prompt":"...","timeout_sec":60}` → `202 {request_id}` → `GET /api/v1/queries/{id}` 1초 폴링.
브라우저 UI: 서버 기동 후 `http://127.0.0.1:8000/` 접속 → 로그인 → 장치 선택/질의/이력 조회.
(UI는 M1 REST 그대로 사용, 세션 대신 sessionStorage Bearer 토큰. 배터리/카메라/VLM 상태는 M1 미수집으로 `-` 표시.)

M2 확장(2026-10-19, `docs/decisions.md` E-01~E-03) 및 v0.2 관제 개편:
- 이력 페이징: `GET /api/v1/reports` 선택 파라미터 `before_id`(키셋 커서). "이전 기록 더 보기", 행 클릭 상세 모달.
- 이력 전체 삭제: `DELETE /api/v1/messages`(관리자 인증) — 보고/이벤트·질의 이력 삭제, 장치/토큰 보존. "삭제" 타이핑 확인. 되돌리기 불가.
- **관제화면 (v0.2)**: 한 화면 구성 — 상단바(온라인 현황·알람 배지·경고음 토글·전체화면), 장치 카드 그리드(배터리/카메라/VLM 스냅샷), 실시간 질의 패널, 통합 타임라인(신규 행 하이라이트), critical 이벤트 시 빨간 배너+Web Audio 경고음. devices 5s·타임라인 5s·질의 1s REST 폴링(브라우저↔서버 REST 유지, 배경 탭 중단า).
- E-03 스냅샷: `status` 최신값을 `device_status` 테이블에 저장(재시작에도 유지), `GET /api/v1/devices`에 선택 필드 `status` 추가. WS·재전송 정책 불변.
- **v0.2.1 (2026-10-19)**: 타임라인 시각 절대시각 `MM-DD HH:mm:ss`(로컬, 풀 ISO 툴팁), warning/critical **미해제 알람 패널** — 관리자가 개별 ✕/모두 해제할 때까지 화면에 고정(localStorage 영속 + 최근 50건 이력 복원, 복원분은 경고음 없음). warning 1음·critical 3음.
- **v0.2.2 (2026-10-19)**: 질의·답변 좌우 분할(모바일 세로 스택). 답변은 고정 높이 창에서 내부 스크롤 → 카드 높이 불변으로 타임라인이 밀리지 않음. 성공 시 상태 문구 없음(실패/진행 메시지는 유지), 새 답변은 창 상단부터.
- **v0.2.3 (2026-10-19)**: 실시간 질의 카드를 타임라인과 같은 전체 폭 행(장치현황+알람 아래)으로 확장, 답변 창 180px로 컴팩트화.
- **v0.2.4 (2026-10-19)**: 답변 창을 카드 최상단(제목 줄 높이)까지 올림 — 제목을 입력 열 안으로, 답변 열은 그리드 1행부터 2행 병합. 상단 빈 공간 제거(좁은 화면은 세로 스택 유지).
- **v0.2.5 (2026-10-19)**: 상단바 우측에 현재 시각 시계(`10-19 18:52`, 분 단위, 브라우저 로컬). 진입·5초 폴링·배경 탭 복귀 시 갱신, 서버 왕복 없음. `poll-info`의 "갱신" 시각과 혼동 없도록 분리 배치.

## 테스트

```bash
node --check web/app.js
.venv/bin/python -m pytest server/tests/ -q
```

## 결과 (2026-10-14, Python 3.12, 로컬)

- `47 passed` (2026-10-19 갱신, v0.2.2 질의 좌우 배치 핀 포함).
- 실 네트워크 e2e(uvicorn + CLI WS 클라이언트): 관제 서빙, status 스냅샷 저장·조회, report/event 저장, 커서 페이징, 전체 삭제 후 장치/토큰 보존 확인.
- 미실행: 실제 브라우저 조작(관제 알림음·배너 해제 등 UI 동작은 소스 핀+REST 순서로 검증, 실브라우저는 M5 현장 시험 권장).
