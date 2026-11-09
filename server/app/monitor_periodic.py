"""J4 APScheduler 3.x dispatcher; SQLite owns schedules, no durable query retry."""
from __future__ import annotations

import asyncio
import logging
import math
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from . import config, monitor_jobs
from .db import Database, _lock
from .monitor_evaluator import ConditionEvaluator, Observation, unknown
from .monitor_jobs import MonitorService, next_check
from .queries import QueryError, QueryService

log = logging.getLogger("edge-vlm.monitor")


class PeriodicMonitor:
    def __init__(self, store: Database, queries: QueryService, llm_lock: asyncio.Lock, *,
                 timeout_sec: float | None = None) -> None:
        self.store = store
        self.queries = queries
        self.evaluator = ConditionEvaluator(store, llm_lock=llm_lock)
        self.jobs = MonitorService(store)
        self.timeout_sec = config.MONITOR_QUERY_TIMEOUT_SEC if timeout_sec is None else timeout_sec
        self.scheduler: AsyncIOScheduler | None = None
        self.tasks: dict[str, asyncio.Task] = {}
        self.closing = False

    def _gap(self, row: dict, now: datetime) -> None:
        self.store.conn.execute(
            "INSERT INTO monitor_runs(run_id,job_id,observation_id,device_id,match,evidence,reason,"
            "evaluated_at,observed_at,should_alert,applied) VALUES (?,?,?,?,'unknown','','SERVER_RESTART_GAP',?,?,0,0)",
            (str(uuid4()), row["job_id"], f"gap:{uuid4()}", row["device_id"], now.isoformat(), now.isoformat()))
        self.store.conn.execute(
            "UPDATE monitor_jobs SET consecutive_matches=0,last_condition_state='unknown',"
            "last_evaluated_at=? WHERE job_id=?", (now.isoformat(), row["job_id"]))

    def _restore(self) -> None:
        self.jobs.expire()
        now = monitor_jobs.utcnow()
        with _lock, self.store.conn:
            rows = self.store.conn.execute("SELECT * FROM monitor_jobs WHERE mode='periodic_query'").fetchall()
            for item in rows:
                row = dict(item)
                interrupted = self.store.conn.execute(
                    "UPDATE monitor_checks SET status='interrupted',completed_at=?,error_code='SERVER_RESTART_GAP'"
                    " WHERE job_id=? AND status IN ('running','ready')", (now.isoformat(), row["job_id"])).rowcount
                due = row["next_run_at"]
                if row["status"] != "active":
                    due = None
                elif interrupted or due is None or datetime.fromisoformat(due) <= now:
                    if interrupted or (due is not None and datetime.fromisoformat(due) <= now):
                        self._gap(row, now)
                    due = next_check(row["starts_at"], row["interval_seconds"], now)
                self.store.conn.execute("UPDATE monitor_jobs SET next_run_at=? WHERE job_id=?", (due, row["job_id"]))

    def start(self) -> None:
        if self.scheduler is not None and self.scheduler.running:
            return
        self.closing = False
        self._restore()
        # 0.5초마다 반복되는 정상 실행 로그만 줄이고 경고·오류는 유지한다.
        logging.getLogger('apscheduler.executors.default').setLevel(logging.WARNING)
        self.scheduler = AsyncIOScheduler(timezone=timezone.utc, event_loop=asyncio.get_running_loop())
        self.scheduler.add_job(self.tick, "interval", seconds=0.5, id="monitor-periodic-dispatch",
                               max_instances=1, coalesce=True, misfire_grace_time=1)
        self.scheduler.start()

    async def stop(self) -> None:
        self.closing = True
        if self.scheduler is not None and self.scheduler.running:
            self.scheduler.pause()
        tasks = list(self.tasks.values())
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        if self.scheduler is not None and self.scheduler.running:
            self.scheduler.shutdown(wait=False)
            await asyncio.sleep(0)

    async def drain(self) -> None:
        if self.tasks:
            await asyncio.gather(*list(self.tasks.values()))

    def _valid(self, check: dict) -> bool:
        with _lock:
            row = self.store.conn.execute("SELECT * FROM monitor_jobs WHERE job_id=?", (check["job_id"],)).fetchone()
        now = monitor_jobs.utcnow()
        return (row is not None and row["status"] == "active" and row["mode"] == "periodic_query"
                and row["evaluation_generation"] == check["generation"]
                and datetime.fromisoformat(row["starts_at"]) <= now < datetime.fromisoformat(row["expires_at"]))

    async def tick(self) -> None:
        if self.closing:
            return
        self.jobs.expire()
        now = monitor_jobs.utcnow()
        # Retry a failed DB commit from persisted evidence; never send the query again.
        with _lock:
            ready = self.store.conn.execute(
                "SELECT c.*,j.owner_id,j.device_id,j.condition_text,j.expires_at FROM monitor_checks c"
                " JOIN monitor_jobs j ON j.job_id=c.job_id WHERE c.status='ready' ORDER BY c.started_at LIMIT 32").fetchall()
        for entry in ready:
            check = dict(entry)
            if check["device_id"] not in self.tasks and len(self.tasks) < config.MONITOR_MAX_CONCURRENT:
                self.tasks[check["device_id"]] = asyncio.create_task(self._retry(check), name="monitor-check-retry")
        with _lock:
            due = self.store.conn.execute(
                "SELECT * FROM monitor_jobs WHERE mode='periodic_query' AND status='active'"
                " AND next_run_at<=? ORDER BY next_run_at,job_id LIMIT 32", (now.isoformat(),)).fetchall()
        for item in due:
            row = dict(item)
            with _lock, self.store.conn:
                claimed = self.store.conn.execute(
                    "UPDATE monitor_jobs SET next_run_at=NULL WHERE job_id=? AND status='active'"
                    " AND evaluation_generation=? AND next_run_at=?",
                    (row["job_id"], row["evaluation_generation"], row["next_run_at"])).rowcount
                if not claimed:
                    continue
                check = {"check_id": str(uuid4()), "job_id": row["job_id"], "generation": row["evaluation_generation"],
                         "request_id": str(uuid4()), "scheduled_at": row["next_run_at"], "started_at": now.isoformat(),
                         "status": "running"}
                self.store.conn.execute(
                    "INSERT INTO monitor_checks(check_id,job_id,generation,request_id,scheduled_at,started_at,status)"
                    " VALUES (?,?,?,?,?,?,?)", tuple(check.values()))
            check.update(device_id=row["device_id"], owner_id=row["owner_id"], condition_text=row["condition_text"],
                         query_prompt=row["query_prompt"],
                         expires_at=row["expires_at"])
            if row["device_id"] in self.tasks or len(self.tasks) >= config.MONITOR_MAX_CONCURRENT:
                await self._finish(check, error="DEVICE_BUSY" if row["device_id"] in self.tasks else "MONITOR_BUSY")
                self._reschedule(check)
            else:
                self.tasks[row["device_id"]] = asyncio.create_task(self._execute(check), name="monitor-check")

    def _reschedule(self, check: dict) -> None:
        now = monitor_jobs.utcnow()
        with _lock, self.store.conn:
            outcome = self.store.conn.execute("SELECT status FROM monitor_checks WHERE check_id=?", (check["check_id"],)).fetchone()
            if outcome is None or outcome["status"] not in ("done", "skipped"):
                return
            row = self.store.conn.execute("SELECT * FROM monitor_jobs WHERE job_id=?", (check["job_id"],)).fetchone()
            if row is not None and row["status"] == "active" and row["evaluation_generation"] == check["generation"]:
                due = next_check(row["starts_at"], row["interval_seconds"], now) if now < datetime.fromisoformat(row["expires_at"]) else None
                self.store.conn.execute("UPDATE monitor_jobs SET next_run_at=? WHERE job_id=?", (due, check["job_id"]))

    async def _retry(self, check: dict) -> None:
        try:
            await self._finish(check, answer=check["answer"], capture=check["capture_timestamp"], error=check["error_code"])
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log.warning("monitor_check_commit_failed kind=%s", type(exc).__name__)
        finally:
            self.tasks.pop(check["device_id"], None)
            if not self.closing:
                self._reschedule(check)

    async def _execute(self, check: dict) -> None:
        rid = check["request_id"]
        try:
            if not self._valid(check):
                await self._finish(check, error="JOB_INACTIVE")
                return
            remaining = (datetime.fromisoformat(check["expires_at"]) - monitor_jobs.utcnow()).total_seconds()
            timeout = max(0.001, min(self.timeout_sec, remaining, 120))
            try:
                async with asyncio.timeout(timeout):
                    await self.queries.submit(self.store, check["device_id"], check.get("query_prompt") or check["condition_text"],
                        max(1, math.ceil(timeout)), request_id=rid, track_result=True, guard=lambda: self._valid(check))
                    row = await self.queries.wait_result(self.store, rid)
                metadata = self.queries.pending.get(rid, {})
                payload = metadata.get("payload") or {}
                await self._finish(check, answer=row["answer"], capture=payload.get("capture_timestamp"),
                                   error=row["error_code"] if row["status"] != "completed" else None)
            except QueryError as exc:
                await self._finish(check, error=exc.code)
            except TimeoutError:
                self.store.finish_query(rid, "timed_out", None, "QUERY_TIMEOUT")
                await self._finish(check, error="QUERY_TIMEOUT")
        except asyncio.CancelledError:
            raise  # restore records an interrupted check; no retransmission
        except Exception as exc:
            log.warning("monitor_check_failed kind=%s", type(exc).__name__)
            with _lock:
                state = self.store.conn.execute("SELECT status FROM monitor_checks WHERE check_id=?", (check["check_id"],)).fetchone()
            if state is not None and state["status"] == "running":
                try:
                    await self._finish(check, error="CHECK_INTERNAL_ERROR")
                except Exception as retry_exc:
                    log.warning("monitor_check_record_failed kind=%s", type(retry_exc).__name__)
        finally:
            self.store.finish_query(rid, "failed", None, "INTERNAL_ERROR")
            self.queries.pending.pop(rid, None)
            self.tasks.pop(check["device_id"], None)
            if not self.closing:
                self._reschedule(check)

    async def _finish(self, check: dict, *, answer: str | None = None, capture: str | None = None,
                      error: str | None = None) -> None:
        now = monitor_jobs.utcnow()
        if not error and (not answer or not capture):
            error = "OBSERVATION_INCOMPLETE"
        try:
            obs = Observation(observation_id=f"query:{check['request_id']}", device_id=check["device_id"],
                              observed_at=capture or now, text=answer or "")
        except ValueError:
            error = "OBSERVATION_INVALID"
            obs = Observation(observation_id=f"query:{check['request_id']}", device_id=check["device_id"], observed_at=now)
        with _lock, self.store.conn:
            self.store.conn.execute(
                "UPDATE monitor_checks SET status='ready',answer=?,capture_timestamp=?,received_at=?,error_code=?"
                " WHERE check_id=? AND status='running'", (answer, capture, now.isoformat(), error, check["check_id"]))
        event = {**check, "kind": "periodic"}
        await self.evaluator.evaluate_event(check["job_id"], obs, owner_id=check["owner_id"], event=event,
                                            decision=unknown(error) if error else None)
