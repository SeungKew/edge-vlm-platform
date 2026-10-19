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

M2 확장(2026-10-19, `docs/decisions.md` E-01/E-02):
- 이력 페이징: `GET /api/v1/reports` 선택 파라미터 `before_id`(키셋 커서). UI "이전 기록 더 보기"로 이어보기, 행 클릭 상세 모달.
- 이력 전체 삭제: `DELETE /api/v1/messages`(관리자 인증) — 보고/이벤트·질의 이력 삭제, 장치/토큰 보존. UI에서 "삭제" 타이핑 확인 후 실행. 되돌리기 불가.

## 테스트

```bash
node --check web/app.js
.venv/bin/python -m pytest server/tests/ -q
```

## 결과 (2026-10-14, Python 3.12, 로컬)

- `39 passed` (2026-10-19 갱신, M2 확장 8건 + Markdown 가독성 핀 포함): M1 24 + M2 7 + 히스토리 확장 8 (커서 페이징·삭제·권한·재시작 유지·UI 요소 핀).
- 실 네트워크 e2e(uvicorn + 시뮬레이터 CLI + UI와 동일 REST 순서): online 표시, 질의 `completed`, 보고 조회, 커서 페이지네이션, 전체 삭제 후 장치/토큰 보존 확인.
- 미실행: 실제 브라우저 클릭 조작 (헤드리스 환경, curl·TestClient로 동일 순서 검증으로 대체).
