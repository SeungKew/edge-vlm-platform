# Edge VLM — 설계 결정 기록

프로토콜(`docs/edge_vlm_websocket_protocol_v1.0.md`)은 단일 진실 공급원이다. 아래 항목은
WS/장치↔서버 계약을 변경하지 않는 관리자 REST/UI 확장이며, 구현 전에 여기에 기록한다.

## E-01: 보고 조회 커서 페이지네이션 (2026-10-19, 채택)

- 내용: `GET /api/v1/reports?device_id={id}&limit=50`의 경로와 기존 파라미터는 유지하고,
  선택 파라미터 `before_id`(int, 기밀 키셋 커서: `id < before_id` 내림차순)를 추가한다.
- 근거: 프로토콜 §8.3 "장치 목록 및 보고 조회는 페이지/한도 등을 서버에서 검증한다"가
  페이징 확장을 예고. 경로·응답 구조 변경 없음(응답 `reports` 배열 유지).
- 영향 테스트: 신규 `server/tests/test_m2_admin_history.py` (페이지 순회 3+3/120건
  중복·누락 없음, 잘못된 `before_id` 422). 기존 P-01~P-15·M2 테스트 회귀 영향 없음(추가 파라미터는 선택값).

## E-02: 관리자 이력 전체 삭제 API (2026-10-19, 채택)

- 내용: `DELETE /api/v1/messages`(관리자 인증 필수). `messages`(report/event)와
  `queries` 이력을 삭제하고 `{deleted_messages, deleted_queries}`를 반환한다.
  `devices`·`token_hash`는 보존한다(삭제 후 장치 재등록 불필요, 재접속 가능).
- 근거: 관리자 UI "모든 기록 삭제" 요구. 프로토콜은 장치↔서버 WS 계약만 정의하며
  REST 관리 기능을 금지하지 않는다. SRV-005 보존정책(30일, P1)과 별개의 수동 삭제로 두고,
  자동 만료 삭제는 이번 범위에 포함하지 않는다.
- 영향 테스트: 동일 파일 — 무인증 401/오류토큰 403, 삭제 후 0건·토큰 재사용 재접속 성공,
  재시작(reset_for_startup) 후에도 삭제 유지. P-15 오프라인 초기화 로직과 독립(테스트로 확인).

## E-03: 장치 상태 스냅샷 저장 (2026-10-19, 채택)

- 내용: `status` 메시지(§5.6) 수신 시 서버가 `device_status` 테이블에 장치별 최신 스냅샷
  1행(payload + received_at)으로 저장하고, `GET /api/v1/devices` 응답에 선택 필드
  `status`(저장본 또는 null)를 **추가**한다. 기존 필드·경로·WS 계약 불변, `status`는
  best-effort(재전송 안 함)·무ACK 정책 유지 — 저장만 추가된다.
- 근거: 관제 화면(v0.2)에서 배터리/카메라/VLM 상태 상시 표시 요구. 재시작 후에도
  스냅샷은 유지(DB 영속). 서버 재시작 오프라인 초기화(P-15)는 소켓 상태에만 적용되고 스냅샷은 보존.
- 영향 테스트: 신규 `server/tests/test_m2_dashboard.py` (스냅샷 저장·갱신·무효 미저장·
  devices 응답 하위호환·UI 핀). 기존 39건 회귀 영향 없음(additive 필드).

