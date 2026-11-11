"""SQLite persistence. Protocol SS10 tables + M1 startup reset (SRV-005, P-15)."""
from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import threading
from datetime import datetime, timezone

_lock = threading.Lock()


def utcnow_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


SCHEMA = """
CREATE TABLE IF NOT EXISTS devices (
  device_id TEXT PRIMARY KEY,
  name TEXT DEFAULT '',
  token_hash TEXT NOT NULL,
  last_seen_at TEXT,
  connection_state TEXT NOT NULL DEFAULT 'offline',
  app_version TEXT
);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  device_id TEXT NOT NULL,
  message_id TEXT NOT NULL,
  type TEXT NOT NULL,
  payload_json TEXT NOT NULL,
  device_timestamp TEXT,
  received_at TEXT NOT NULL,
  UNIQUE(device_id, message_id)
);
CREATE TABLE IF NOT EXISTS queries (
  request_id TEXT PRIMARY KEY,
  device_id TEXT NOT NULL,
  prompt TEXT NOT NULL,
  status TEXT NOT NULL,
  answer TEXT,
  error_code TEXT,
  created_at TEXT NOT NULL,
  completed_at TEXT,
  expires_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS device_status (
  device_id TEXT PRIMARY KEY,
  payload_json TEXT NOT NULL,
  received_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS monitor_jobs (
  job_id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL,
  device_id TEXT NOT NULL REFERENCES devices(device_id),
  condition_text TEXT NOT NULL,
  mode TEXT NOT NULL CHECK(mode IN ('event_driven','periodic_query')),
  interval_seconds INTEGER,
  starts_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('active','paused','expired','cancelled')),
  confirmations INTEGER NOT NULL CHECK(confirmations >= 1),
  cooldown_seconds INTEGER NOT NULL CHECK(cooldown_seconds >= 0),
  trigger_policy TEXT NOT NULL CHECK(trigger_policy = 'false_to_true'),
  last_condition_state TEXT NOT NULL DEFAULT 'unknown'
    CHECK(last_condition_state IN ('true','false','unknown')),
  last_evaluated_at TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  idempotency_key TEXT NOT NULL,
  request_hash TEXT NOT NULL,
  UNIQUE(owner_id, idempotency_key),
  CHECK((mode='event_driven' AND interval_seconds IS NULL) OR
        (mode='periodic_query' AND interval_seconds > 0))
);
CREATE INDEX IF NOT EXISTS monitor_jobs_owner_created ON monitor_jobs(owner_id, created_at DESC, job_id);
CREATE INDEX IF NOT EXISTS monitor_jobs_device_status ON monitor_jobs(device_id, status, mode);
CREATE TABLE IF NOT EXISTS monitor_runs (
  run_id TEXT PRIMARY KEY,
  job_id TEXT NOT NULL REFERENCES monitor_jobs(job_id),
  observation_id TEXT NOT NULL,
  device_id TEXT NOT NULL,
  match TEXT NOT NULL CHECK(match IN ('true','false','unknown')),
  evidence TEXT NOT NULL DEFAULT '',
  reason TEXT NOT NULL DEFAULT '',
  evaluated_at TEXT NOT NULL,
  UNIQUE(job_id, observation_id)
);
CREATE TABLE IF NOT EXISTS monitor_alerts (
  alert_id TEXT PRIMARY KEY,
  job_id TEXT NOT NULL REFERENCES monitor_jobs(job_id),
  run_id TEXT NOT NULL UNIQUE REFERENCES monitor_runs(run_id),
  created_at TEXT NOT NULL,
  read_at TEXT
);
CREATE TABLE IF NOT EXISTS monitor_observations (
  queue_id INTEGER PRIMARY KEY AUTOINCREMENT,
  job_id TEXT NOT NULL REFERENCES monitor_jobs(job_id),
  message_row_id INTEGER NOT NULL,
  message_id TEXT NOT NULL,
  generation INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','done','skipped')),
  created_at TEXT NOT NULL,
  finished_at TEXT,
  error_code TEXT,
  UNIQUE(job_id, message_row_id)
);
CREATE INDEX IF NOT EXISTS monitor_observations_pending ON monitor_observations(status, queue_id);
CREATE TABLE IF NOT EXISTS monitor_checks (
  check_id TEXT PRIMARY KEY,
  job_id TEXT NOT NULL REFERENCES monitor_jobs(job_id),
  generation INTEGER NOT NULL,
  request_id TEXT NOT NULL UNIQUE,
  scheduled_at TEXT NOT NULL,
  started_at TEXT NOT NULL,
  completed_at TEXT,
  status TEXT NOT NULL CHECK(status IN ('running','ready','done','skipped','interrupted')),
  answer TEXT,
  capture_timestamp TEXT,
  received_at TEXT,
  error_code TEXT,
  UNIQUE(job_id, scheduled_at)
);
CREATE INDEX IF NOT EXISTS monitor_checks_status ON monitor_checks(status, job_id);
CREATE TABLE IF NOT EXISTS monitor_sms_actions (
  alert_id TEXT PRIMARY KEY REFERENCES monitor_alerts(alert_id),
  job_id TEXT NOT NULL REFERENCES monitor_jobs(job_id),
  owner_id TEXT NOT NULL,
  generation INTEGER NOT NULL,
  expires_at TEXT NOT NULL,
  request_id TEXT UNIQUE,
  status TEXT NOT NULL CHECK(status IN ('queued','dispatching','skipped','pending','accepted','sent','failed','expired','unknown')),
  error_code TEXT,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS monitor_sms_actions_status ON monitor_sms_actions(status);
CREATE TABLE IF NOT EXISTS sms_requests (
  request_id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL,
  request_key TEXT NOT NULL,
  device_id TEXT NOT NULL REFERENCES devices(device_id),
  command_message_id TEXT NOT NULL UNIQUE,
  recipient TEXT NOT NULL,
  body TEXT NOT NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('pending','accepted','sent','failed','expired','unknown')),
  error_code TEXT,
  processed_at TEXT,
  UNIQUE(owner_id, request_key)
);
CREATE INDEX IF NOT EXISTS sms_requests_device_created ON sms_requests(device_id, created_at);
CREATE TABLE IF NOT EXISTS sms_results (
  device_id TEXT NOT NULL,
  message_id TEXT NOT NULL,
  request_id TEXT NOT NULL REFERENCES sms_requests(request_id),
  payload_json TEXT NOT NULL,
  received_at TEXT NOT NULL,
  PRIMARY KEY(device_id, message_id)
);
CREATE TABLE IF NOT EXISTS photo_requests (
  request_id TEXT PRIMARY KEY,
  owner_id TEXT NOT NULL,
  request_key TEXT NOT NULL,
  device_id TEXT NOT NULL REFERENCES devices(device_id),
  command_message_id TEXT NOT NULL UNIQUE,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  status TEXT NOT NULL CHECK(status IN ('pending','accepted','completed','failed','timed_out')),
  error_code TEXT,
  completed_at TEXT,
  capture_timestamp TEXT,
  content_expires_at TEXT,
  sha256 TEXT,
  byte_length INTEGER,
  width INTEGER,
  height INTEGER,
  available INTEGER NOT NULL DEFAULT 0 CHECK(available IN (0,1)),
  upload_error_code TEXT,
  UNIQUE(owner_id, device_id, request_key)
);
CREATE INDEX IF NOT EXISTS photo_requests_device_status ON photo_requests(device_id,status);
"""

# E-28: 추가 로그인 계정은 기존 데이터 소유자와 별개다.
SCHEMA += """
CREATE TABLE IF NOT EXISTS admin_accounts (
  username TEXT PRIMARY KEY,
  password_hash TEXT NOT NULL
);
-- E-33: 원본 보관 정리와 독립적인 공통 확인 표식이다.
CREATE TABLE IF NOT EXISTS event_alarm_acknowledgements (
  device_id TEXT NOT NULL,
  message_id TEXT NOT NULL,
  acknowledged_at TEXT NOT NULL,
  PRIMARY KEY(device_id, message_id)
);
"""

# J2 additive migration for existing J1 files; definitions are constant SQL.
MONITOR_EVALUATOR_COLUMNS = {
    "monitor_alerts": {"deleted_at": "TEXT"},  # E-35 retain alert/SMS dedup records.
    "photo_requests": {"upload_error_code": "TEXT"},  # E-23 additive diagnostics for existing files.
    "monitor_jobs": {
        "query_prompt": "TEXT",  # E-30: 단말 관찰 질문과 서버 알림 조건을 분리한다.
        "sms_action_json": "TEXT",  # E-26 explicitly authorized conditional SMS.
        "deleted_at": "TEXT",  # E-24 list removal; retain history and idempotency tombstones.
        "consecutive_matches": "INTEGER NOT NULL DEFAULT 0 CHECK(consecutive_matches >= 0)",
        "condition_latched": "INTEGER NOT NULL DEFAULT 0 CHECK(condition_latched IN (0,1))",
        "last_triggered_at": "TEXT",
        "last_observed_at": "TEXT",
        "evaluation_generation": "INTEGER NOT NULL DEFAULT 0",
        "next_run_at": "TEXT",
    },
    "monitor_runs": {
        "observed_at": "TEXT",
        "should_alert": "INTEGER NOT NULL DEFAULT 0 CHECK(should_alert IN (0,1))",
        "applied": "INTEGER NOT NULL DEFAULT 1 CHECK(applied IN (0,1))",
    },
}


class Database:
    def __init__(self, path: str) -> None:
        self.path = path
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        with _lock, self.conn:
            self.conn.executescript(SCHEMA)
            for table, definitions in MONITOR_EVALUATOR_COLUMNS.items():
                existing = {row["name"] for row in self.conn.execute(f"PRAGMA table_info({table})")}
                for column, definition in definitions.items():
                    if column not in existing:
                        self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    # -- startup reset (P-15 / SRV-005): offline + fail unfinished queries --
    def reset_for_startup(self) -> None:
        now = utcnow_iso()
        with _lock, self.conn:
            self.conn.execute("UPDATE devices SET connection_state='offline'")
            self.conn.execute(
                "UPDATE sms_requests SET status='unknown', error_code='SMS_STATUS_UNKNOWN'"
                " WHERE status IN ('pending','accepted')"
            )
            self.conn.execute(
                "UPDATE queries SET status='failed', error_code='INTERNAL_ERROR',"
                " completed_at=? WHERE status IN ('pending','accepted')",
                (now,),
            )

    # -- devices --
    def upsert_device(self, device_id: str, token: str, name: str = "") -> None:
        with _lock, self.conn:
            self.conn.execute(
                "INSERT INTO devices (device_id, name, token_hash) VALUES (?,?,?)"
                " ON CONFLICT(device_id) DO UPDATE SET token_hash=excluded.token_hash,"
                " name=excluded.name",
                (device_id, name, hash_token(token)),
            )

    def get_device(self, device_id: str) -> dict | None:
        with _lock:
            row = self.conn.execute(
                "SELECT * FROM devices WHERE device_id=?", (device_id,)
            ).fetchone()
        return dict(row) if row else None

    def verify_device_token(self, device_id: str, token: str) -> bool:
        dev = self.get_device(device_id)
        if not dev:
            return False
        return secrets.compare_digest(dev["token_hash"], hash_token(token))

    def set_online(self, device_id: str, app_version: str | None) -> None:
        with _lock, self.conn:
            self.conn.execute(
                "UPDATE devices SET connection_state='online', last_seen_at=?,"
                " app_version=? WHERE device_id=?",
                (utcnow_iso(), app_version, device_id),
            )

    def set_offline(self, device_id: str) -> None:
        with _lock, self.conn:
            self.conn.execute(
                "UPDATE devices SET connection_state='offline', last_seen_at=?"
                " WHERE device_id=?",
                (utcnow_iso(), device_id),
            )

    def touch(self, device_id: str) -> None:
        with _lock, self.conn:
            self.conn.execute(
                "UPDATE devices SET last_seen_at=? WHERE device_id=?",
                (utcnow_iso(), device_id),
            )

    def list_devices(self) -> list[dict]:
        """E-03: additive field `status` (latest snapshot) on top of legacy fields."""
        with _lock:
            rows = self.conn.execute(
                "SELECT d.device_id, d.name, d.connection_state, d.last_seen_at,"
                " d.app_version, s.payload_json AS status_json, s.received_at AS status_received_at"
                " FROM devices d LEFT JOIN device_status s ON s.device_id = d.device_id"
                " ORDER BY d.device_id"
            ).fetchall()
        out = []
        for r in rows:
            d = {k: r[k] for k in ("device_id", "name", "connection_state", "last_seen_at", "app_version")}
            if r["status_json"]:
                st = json.loads(r["status_json"])
                st["received_at"] = r["status_received_at"]
                d["status"] = st
            else:
                d["status"] = None
            out.append(d)
        return out

    def latest_device_observations(self, monitor_owner: str) -> dict[str, dict]:
        """Admin display projection only; never insert monitor results as report/event."""
        with _lock:
            rows = self.conn.execute(
                "WITH observations AS ("
                " SELECT device_id,type AS source,type,message_id,device_timestamp,received_at,payload_json,"
                " NULL AS answer,NULL AS capture_timestamp,NULL AS request_id,NULL AS job_id,"
                " id AS row_key,0 AS priority FROM messages WHERE type IN ('report','event')"
                " UNION ALL"
                " SELECT q.device_id,'monitor_query','query_result',NULL,NULL,q.completed_at,NULL,"
                " q.answer,c.capture_timestamp,q.request_id,c.job_id,0,1"
                " FROM monitor_checks c JOIN queries q ON q.request_id=c.request_id"
                " JOIN monitor_jobs j ON j.job_id=c.job_id"
                " WHERE j.owner_id=? AND j.device_id=q.device_id AND q.status='completed'"
                " AND q.completed_at IS NOT NULL AND q.answer IS NOT NULL AND length(q.answer)>0"
                " AND c.answer IS NOT NULL AND c.status IN ('ready','done','skipped')"
                "), ranked AS (SELECT *,ROW_NUMBER() OVER (PARTITION BY device_id"
                " ORDER BY julianday(received_at) DESC,received_at DESC,priority DESC,row_key DESC,request_id DESC) AS rank"
                " FROM observations) SELECT * FROM ranked WHERE rank=1", (monitor_owner,)
            ).fetchall()
        latest = {}
        for row in rows:
            monitor = row["source"] == "monitor_query"
            payload = ({"answer": row["answer"], "capture_timestamp": row["capture_timestamp"]}
                       if monitor else json.loads(row["payload_json"]))
            item = {key: row[key] for key in ("device_id", "source", "type", "message_id", "received_at", "device_timestamp")}
            item["payload"] = payload
            if monitor:
                item.update(request_id=row["request_id"], job_id=row["job_id"])
            latest[row["device_id"]] = item
        return latest

    def store_status(self, device_id: str, payload: dict) -> None:
        with _lock, self.conn:
            self.conn.execute(
                "INSERT INTO device_status (device_id, payload_json, received_at) VALUES (?,?,?)"
                " ON CONFLICT(device_id) DO UPDATE SET payload_json=excluded.payload_json,"
                " received_at=excluded.received_at",
                (device_id, json.dumps(payload, ensure_ascii=False), utcnow_iso()),
            )

    # -- messages: returns True if inserted, False if duplicate --
    def insert_message(
        self,
        device_id: str,
        message_id: str,
        type_: str,
        payload: dict,
        device_timestamp: str,
    ) -> bool:
        received_at = utcnow_iso()
        with _lock, self.conn:
            cursor = self.conn.execute(
                "INSERT INTO messages (device_id, message_id, type, payload_json,"
                " device_timestamp, received_at) VALUES (?,?,?,?,?,?)"
                " ON CONFLICT(device_id, message_id) DO NOTHING",
                (device_id, message_id, type_, json.dumps(payload, ensure_ascii=False),
                 device_timestamp, received_at),
            )
            if cursor.rowcount == 0:
                return False
            if type_ in ("report", "event"):
                # J3: queue and source commit together; never infer in the receiver.
                self.conn.execute(
                    "INSERT INTO monitor_observations(job_id,message_row_id,message_id,generation,created_at)"
                    " SELECT job_id,?,?,evaluation_generation,? FROM monitor_jobs"
                    " WHERE device_id=? AND mode='event_driven' AND status='active'"
                    " AND julianday(starts_at)<=julianday(?) AND julianday(expires_at)>julianday(?)",
                    (cursor.lastrowid, message_id, received_at, device_id, received_at, received_at))
            return True

    def count_message(self, device_id: str, message_id: str) -> int:
        with _lock:
            row = self.conn.execute(
                "SELECT COUNT(*) c FROM messages WHERE device_id=? AND message_id=?",
                (device_id, message_id),
            ).fetchone()
        return int(row["c"])

    def list_reports(
        self,
        device_id: str | None,
        limit: int,
        types: tuple[str, ...] = ("report", "event"),
        before_id: int | None = None,
    ) -> list[dict]:
        q = "SELECT * FROM messages"
        args: list = []
        clauses = [f"type IN ({','.join('?' * len(types))})"]
        args.extend(types)
        if device_id:
            clauses.append("device_id=?")
            args.append(device_id)
        if before_id is not None:
            clauses.append("id<?")
            args.append(before_id)
        q += " WHERE " + " AND ".join(clauses) + " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        with _lock:
            rows = self.conn.execute(q, args).fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["payload"] = json.loads(d.pop("payload_json"))
            out.append(d)
        return out

    def reports_between(
        self, start: str, end: str, limit: int, *,
        device_id: str | None = None, types: tuple[str, ...] = ("report", "event"),
    ) -> list[dict]:
        """Receipt time [start, end), chronological; legacy defaults include all devices."""
        if not types:
            return []
        query = (
            f"SELECT * FROM messages WHERE type IN ({','.join('?' * len(types))})"
            " AND julianday(received_at)>=julianday(?)"
            " AND julianday(received_at)<julianday(?)"
        )
        args: list = [*types, start, end]
        if device_id is not None:
            query += " AND device_id=?"
            args.append(device_id)
        query += " ORDER BY julianday(received_at), id LIMIT ?"
        args.append(limit)
        with _lock:
            rows = self.conn.execute(query, args).fetchall()
        out = []
        for row in rows:
            item = dict(row)
            item["payload"] = json.loads(item.pop("payload_json"))
            out.append(item)
        return out

    # -- queries --
    def has_active_query(self, device_id: str) -> bool:
        with _lock:
            row = self.conn.execute(
                "SELECT 1 FROM queries WHERE device_id=? AND status IN ('pending','accepted') LIMIT 1",
                (device_id,),
            ).fetchone()
        return row is not None

    def create_query(
        self, request_id: str, device_id: str, prompt: str, expires_at: str
    ) -> None:
        with _lock, self.conn:
            self.conn.execute(
                "INSERT INTO queries (request_id, device_id, prompt, status,"
                " created_at, expires_at) VALUES (?,?,?,?,?,?)",
                (request_id, device_id, prompt, "pending", utcnow_iso(), expires_at),
            )

    def get_query(self, request_id: str) -> dict | None:
        with _lock:
            row = self.conn.execute(
                "SELECT * FROM queries WHERE request_id=?", (request_id,)
            ).fetchone()
        return dict(row) if row else None

    def set_query_accepted(self, request_id: str) -> bool:
        """pending -> accepted. Returns False if not pending (late/terminal)."""
        with _lock, self.conn:
            cur = self.conn.execute(
                "UPDATE queries SET status='accepted' WHERE request_id=?"
                " AND status='pending'",
                (request_id,),
            )
        return cur.rowcount == 1

    def finish_query(
        self, request_id: str, status: str, answer: str | None, error_code: str | None
    ) -> bool:
        """Terminal transition only; late results ignored (NFR-004)."""
        now = utcnow_iso()
        with _lock, self.conn:
            cur = self.conn.execute(
                "UPDATE queries SET status=?, answer=?, error_code=?,"
                " completed_at=? WHERE request_id=?"
                " AND status IN ('pending','accepted')",
                (status, answer, error_code, now, request_id),
            )
        return cur.rowcount == 1

    def sweep_timeouts(self) -> int:
        now = utcnow_iso()
        with _lock, self.conn:
            cur = self.conn.execute(
                "UPDATE queries SET status='timed_out', error_code='QUERY_TIMEOUT',"
                " completed_at=? WHERE status IN ('pending','accepted')"
                " AND expires_at <= ?",
                (now, now),
            )
        return cur.rowcount

    def _event_alarms_locked(self) -> dict:
        where = (" FROM messages m LEFT JOIN event_alarm_acknowledgements a"
                 " ON a.device_id=m.device_id AND a.message_id=m.message_id"
                 " WHERE m.type='event' AND json_extract(m.payload_json,'$.severity') IN ('warning','critical')"
                 " AND a.message_id IS NULL")

        def public(row: sqlite3.Row) -> dict:
            result = dict(row)
            result['payload'] = json.loads(result.pop('payload_json'))
            return result

        alarms = [public(row) for row in self.conn.execute('SELECT m.*' + where + ' ORDER BY m.id DESC LIMIT 50')]
        critical = self.conn.execute('SELECT m.*' + where + " AND json_extract(m.payload_json,'$.severity')='critical' ORDER BY m.id DESC LIMIT 1").fetchone()
        return {'alarms': alarms, 'critical': public(critical) if critical else None,
                'total': self.conn.execute('SELECT COUNT(*)' + where).fetchone()[0],
                'latest_id': self.conn.execute('SELECT COALESCE(MAX(id),0) FROM messages').fetchone()[0]}

    def list_event_alarms(self) -> dict:
        with _lock:
            return self._event_alarms_locked()

    def acknowledge_event_alarms(self, events: list[tuple[str, str]], *, all_events: bool = False) -> dict:
        """확인 COMMIT 후에만 공유 결과를 반환하며 원본은 보존한다."""
        with _lock, self.conn:
            now = utcnow_iso()
            if all_events:
                count = self.conn.execute(
                    "INSERT INTO event_alarm_acknowledgements(device_id,message_id,acknowledged_at)"
                    " SELECT device_id,message_id,? FROM messages WHERE type='event'"
                    " AND json_extract(payload_json,'$.severity') IN ('warning','critical')"
                    " ON CONFLICT(device_id,message_id) DO NOTHING", (now,)).rowcount
            else:
                registered = {row[0] for row in self.conn.execute('SELECT device_id FROM devices')}
                if any(device_id not in registered for device_id, _ in events):
                    raise ValueError('등록되지 않은 장치입니다.')
                count = 0
                for device_id, mid in set(events):
                    count += self.conn.execute(
                        'INSERT INTO event_alarm_acknowledgements(device_id,message_id,acknowledged_at) VALUES (?,?,?)'
                        ' ON CONFLICT(device_id,message_id) DO NOTHING', (device_id, mid, now)).rowcount
            result = {**self._event_alarms_locked(), 'acknowledged_count': count}
        return result

    def _cleanup_counts(self, cutoff: str, max_id: int) -> dict:
        row = self.conn.execute(
            "SELECT COALESCE(SUM(type='report'),0) AS reports, COALESCE(SUM(type='event'),0) AS events"
            " FROM messages WHERE type IN ('report','event') AND id<=?"
            " AND julianday(received_at)<julianday(?)", (max_id, cutoff)).fetchone()
        total = self.conn.execute("SELECT COUNT(*) FROM messages WHERE type IN ('report','event')").fetchone()[0]
        return {'reports': row['reports'], 'events': row['events'], 'total': total}

    def preview_message_cleanup(self, cutoff: str) -> dict:
        """E-32: 미리보기 시점의 ID 상한과 수신 시각 경계를 고정한다."""
        with _lock:
            max_id = self.conn.execute('SELECT COALESCE(MAX(id),0) FROM messages').fetchone()[0]
            return {'max_id': max_id, **self._cleanup_counts(cutoff, max_id)}

    def cleanup_old_messages(self, cutoff: str, max_id: int) -> dict:
        """질의/감시/SMS 원장을 건드리지 않고 고정된 이전 보고·이벤트만 정리한다."""
        with _lock, self.conn:
            counts = self._cleanup_counts(cutoff, max_id)
            deleted = self.conn.execute(
                "DELETE FROM messages WHERE type IN ('report','event') AND id<=?"
                " AND julianday(received_at)<julianday(?)", (max_id, cutoff)).rowcount
            remaining = self.conn.execute("SELECT COUNT(*) FROM messages WHERE type IN ('report','event')").fetchone()[0]
        return {'deleted_reports': counts['reports'], 'deleted_events': counts['events'],
                'deleted_messages': deleted, 'remaining_messages': remaining}

    def wipe_history(self) -> tuple[int, int]:
        """E-02: delete messages(history) + queries; devices/tokens preserved."""
        with _lock, self.conn:
            m = self.conn.execute("DELETE FROM messages").rowcount
            q = self.conn.execute("DELETE FROM queries").rowcount
        return int(m), int(q)

    def fail_device_queries(self, device_id: str) -> int:
        now = utcnow_iso()
        with _lock, self.conn:
            cur = self.conn.execute(
                "UPDATE queries SET status='failed', error_code='DEVICE_OFFLINE',"
                " completed_at=? WHERE device_id=? AND status IN ('pending','accepted')",
                (now, device_id),
            )
        return cur.rowcount
