"""J3 bounded consumer of durable report/event work. Single worker, no scheduler."""
from __future__ import annotations

import asyncio
import json
import logging

from . import monitor_jobs
from .db import Database, _lock
from .monitor_evaluator import ConditionEvaluator, Observation, unknown

log = logging.getLogger("edge-vlm.monitor")


class EventMonitor:
    def __init__(self, store: Database, llm_lock: asyncio.Lock) -> None:
        self.store = store
        self.evaluator = ConditionEvaluator(store, llm_lock=llm_lock)
        self.task: asyncio.Task | None = None
        self.wakeup = asyncio.Event()

    def start(self) -> None:
        if self.task is None or self.task.done():
            self.task = asyncio.create_task(self._run(), name="monitor-events")

    async def stop(self) -> None:
        if self.task is not None:
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
            self.task = None

    def notify(self) -> None:
        self.wakeup.set()

    def _discard(self, queue_id: int, reason: str) -> None:
        with _lock, self.store.conn:
            self.store.conn.execute(
                "UPDATE monitor_observations SET status='skipped',finished_at=?,error_code=?"
                " WHERE queue_id=? AND status='pending'", (monitor_jobs.utcnow().isoformat(), reason, queue_id))

    async def process_batch(self) -> int:
        self.evaluator.jobs.expire()
        with _lock:
            ids = [row[0] for row in self.store.conn.execute(
                "SELECT queue_id FROM monitor_observations WHERE status='pending' ORDER BY queue_id LIMIT 16")]
        for queue_id in ids:
            with _lock:
                entry = self.store.conn.execute(
                    "SELECT q.*,j.owner_id FROM monitor_observations q"
                    " JOIN monitor_jobs j ON j.job_id=q.job_id WHERE q.queue_id=? AND q.status='pending'",
                    (queue_id,)).fetchone()
                source = self.store.conn.execute(
                    "SELECT * FROM messages WHERE id=? AND message_id=?",
                    (entry["message_row_id"], entry["message_id"])).fetchone() if entry is not None else None
            if entry is None or source is None:
                self._discard(queue_id, "SOURCE_MISSING")
                continue
            record = dict(source)
            decision = None
            try:
                record["payload"] = json.loads(record.pop("payload_json"))
                obs = Observation.from_record(record)
            except (ValueError, TypeError, KeyError, OverflowError):
                # Unknown extension fields can be malformed even on valid wire messages.
                obs = Observation(observation_id=f"message:{source['id']}", device_id=source["device_id"],
                                  observed_at=source["received_at"])
                decision = unknown("OBSERVATION_INVALID")
            await self.evaluator.evaluate_event(entry["job_id"], obs, owner_id=entry["owner_id"],
                                                event=dict(entry), decision=decision)
        return len(ids)

    async def _run(self) -> None:
        while True:
            self.wakeup.clear()
            try:
                count = await self.process_batch()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                # A transaction failure leaves work pending; never log source/exception bodies.
                log.warning("monitor_batch_failed kind=%s", type(exc).__name__)
                count = 0
            if count:
                await asyncio.sleep(0)  # yield to sockets and admin requests between batches
                continue
            try:
                await asyncio.wait_for(self.wakeup.wait(), timeout=0.5)
            except TimeoutError:
                pass  # also recover committed work whose wakeup was lost
