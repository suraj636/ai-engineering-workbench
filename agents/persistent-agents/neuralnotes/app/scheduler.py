from __future__ import annotations

import asyncio
import logging
from datetime import datetime, time, timedelta
from typing import Any, Callable

from .config import Settings
from .service import NeuralNotesService
from .utils import parse_iso, utc_now

logger = logging.getLogger("neuralnotes.scheduler")


class AlwaysOnScheduler:
    """Small asyncio scheduler for alerts, digests, dreaming, and heartbeat.

    Due checks inspect persisted state, so a restart catches up on a missed
    schedule instead of waiting for the next day.
    """

    def __init__(
        self,
        service: NeuralNotesService,
        settings: Settings,
        *,
        clock: Callable[[], datetime] | None = None,
    ):
        self.service = service
        self.settings = settings
        self._clock = clock or (lambda: utc_now().astimezone(self.settings.tz))
        self._task: asyncio.Task[None] | None = None
        self._stop = asyncio.Event()
        self._lock = asyncio.Lock()
        self.last_tick_at: str | None = None
        self.last_error: str | None = None
        self.running = False

    def _now_local(self) -> datetime:
        now = self._clock()
        if now.tzinfo is None:
            return now.replace(tzinfo=self.settings.tz)
        return now.astimezone(self.settings.tz)

    def _digest_time(self) -> time:
        return time.fromisoformat(self.service.effective_schedule()["digest_time"])

    def _dream_time(self) -> time:
        return time.fromisoformat(self.service.effective_schedule()["dream_time"])

    def alerts_due(self) -> bool:
        if not self.service.sources.alerts:
            return False
        if self.service.store.list_pending_articles(
            "alerts", max_attempts=self.service.policy.config.max_retries_per_article
        ):
            return True
        now = utc_now()
        interval = timedelta(minutes=self.service.effective_schedule()["alerts_poll_minutes"])
        for source in self.service.sources.alerts:
            row = self.service.store.get_source(source.id, "alerts")
            if not row or not row.get("baseline_done"):
                return True
            last = parse_iso(row.get("last_polled_at"))
            if last is None or now - last >= interval:
                return True
        return False

    def digest_due(self) -> bool:
        now = self._now_local()
        if now.time() < self._digest_time():
            return False
        today = now.strftime("%Y-%m-%d")
        return self.service.store.get_state("last_digest_date") != today

    def dream_due(self) -> bool:
        now = self._now_local()
        if now.time() < self._dream_time():
            return False
        today = now.strftime("%Y-%m-%d")
        return self.service.store.get_state("last_dream_date") != today

    def heartbeat_due(self) -> bool:
        last = parse_iso(self.service.store.get_state("last_heartbeat_at"))
        if last is None:
            return True
        interval = timedelta(minutes=self.service.effective_schedule()["heartbeat_minutes"])
        return utc_now() - last >= interval

    def next_digest_at(self) -> datetime:
        now = self._now_local()
        digest_time = self._digest_time()
        today_candidate = now.replace(
            hour=digest_time.hour,
            minute=digest_time.minute,
            second=0,
            microsecond=0,
        )
        today = now.strftime("%Y-%m-%d")
        if self.service.store.get_state("last_digest_date") == today:
            return today_candidate + timedelta(days=1)
        if now < today_candidate:
            return today_candidate
        return now

    def next_dream_at(self) -> datetime:
        now = self._now_local()
        dream_time = self._dream_time()
        today_candidate = now.replace(
            hour=dream_time.hour,
            minute=dream_time.minute,
            second=0,
            microsecond=0,
        )
        today = now.strftime("%Y-%m-%d")
        if self.service.store.get_state("last_dream_date") == today:
            return today_candidate + timedelta(days=1)
        if now < today_candidate:
            return today_candidate
        return now

    def next_heartbeat_at(self) -> datetime:
        last = parse_iso(self.service.store.get_state("last_heartbeat_at"))
        if last is None:
            return self._now_local()
        interval = timedelta(minutes=self.service.effective_schedule()["heartbeat_minutes"])
        return (last + interval).astimezone(self.settings.tz)

    def next_alert_poll_at(self) -> datetime | None:
        if not self.service.sources.alerts:
            return None
        interval = timedelta(minutes=self.service.effective_schedule()["alerts_poll_minutes"])
        now = utc_now()
        soonest: datetime | None = None
        for source in self.service.sources.alerts:
            row = self.service.store.get_source(source.id, "alerts")
            last = parse_iso(row.get("last_polled_at")) if row else None
            if last is None or not (row and row.get("baseline_done")):
                return now.astimezone(self.settings.tz)
            candidate = last + interval
            if soonest is None or candidate < soonest:
                soonest = candidate
        return soonest.astimezone(self.settings.tz) if soonest else None

    async def tick(self) -> dict[str, Any]:
        async with self._lock:
            self.last_tick_at = utc_now().astimezone(self.settings.tz).isoformat()
            results: dict[str, Any] = {}
            if self.service.is_paused():
                self.last_error = None
                return {"paused": True}
            try:
                if self.alerts_due():
                    result = await asyncio.to_thread(self.service.poll_alerts, surface="scheduler")
                    results["alerts"] = {"status": result.status, "stats": result.stats}
                if self.digest_due():
                    result = await asyncio.to_thread(self.service.run_digest, surface="scheduler")
                    results["digest"] = {"status": result.status, "stats": result.stats}
                if self.dream_due():
                    result = await asyncio.to_thread(self.service.run_dreaming, surface="scheduler")
                    results["dream"] = {"status": result.status, "stats": result.stats}
                if self.heartbeat_due():
                    result = await asyncio.to_thread(self.service.run_heartbeat, surface="scheduler")
                    results["heartbeat"] = {"status": result.status, "stats": result.stats}
                self.last_error = None
            except Exception as exc:  # noqa: BLE001 - keep the always-on loop alive
                self.last_error = f"{type(exc).__name__}: {exc}"
                logger.exception("scheduler tick failed")
            return results

    async def _loop(self) -> None:
        self.running = True
        while not self._stop.is_set():
            await self.tick()
            try:
                await asyncio.wait_for(self._stop.wait(), timeout=self.settings.scheduler_tick_seconds)
            except asyncio.TimeoutError:
                continue
        self.running = False

    def start(self) -> None:
        if self._task and not self._task.done():
            return
        self._stop.clear()
        self._task = asyncio.create_task(self._loop(), name="neuralnotes-scheduler")

    async def stop(self) -> None:
        self._stop.set()
        if self._task:
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

    def status(self) -> dict[str, Any]:
        return {
            "running": self.running,
            "paused": self.service.is_paused(),
            "last_tick_at": self.last_tick_at,
            "last_error": self.last_error,
            "next_digest_at": self.next_digest_at().isoformat(),
            "next_dream_at": self.next_dream_at().isoformat(),
            "next_heartbeat_at": self.next_heartbeat_at().isoformat(),
            "next_alert_poll_at": (
                self.next_alert_poll_at().isoformat() if self.next_alert_poll_at() else None
            ),
        }
