"""Runs the sources in a thread pool: each on its own interval with a hard timeout. A refresh never overlaps itself;
a source still running from an earlier refresh (hung) is not started again and shows as unknown until it ends."""

from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor, wait

from egbar import rules
from egbar.config import Config
from egbar.model import SourceResult, Status
from egbar.sources import Context, Source, all_sources
from egbar.state import State

log = logging.getLogger(__name__)


class Collector:
    def __init__(self, cfg: Config, state: State, sources: list[Source] | None = None, workers: int = 16) -> None:
        self.cfg = cfg
        self.state = state
        self.sources = sources if sources is not None else all_sources()
        self.results: dict[str, SourceResult] = {}
        self._last_start: dict[str, float] = {}
        self._inflight: dict[str, Future[SourceResult]] = {}
        self._pool = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="egbar-source")
        self._refresh_lock = threading.Lock()
        self._lock = threading.Lock()

    def _due(self, s: Source, now: float, force: bool) -> bool:
        if s.name in self._inflight:
            return False
        last = self._last_start.get(s.name)
        return force or last is None or now - last >= s.interval(self.cfg)

    def _run_one(self, s: Source) -> SourceResult:
        try:
            r = s.check(Context(self.cfg, self.state))
        except Exception as e:  # the source has a bug or met data it did not expect: unknown, never a crash
            log.warning("source %s failed: %s", s.name, type(e).__name__)
            return SourceResult.fail(s.name, f"check failed ({type(e).__name__})")
        r.checked_at = time.time()
        return r

    def _finished(self, name: str, fut: Future[SourceResult]) -> None:
        """A hung source that finally ends: keep its answer for the next screen update."""
        with self._lock:
            if self._inflight.get(name) is fut:
                del self._inflight[name]
                try:
                    self.results[name] = fut.result()
                except Exception as e:
                    self.results[name] = SourceResult.fail(name, f"check failed ({type(e).__name__})")

    def refresh(self, force: bool = False, only: set[str] | None = None) -> Status | None:
        """Run what is due (or everything with force) and return a fresh Status; None if a refresh is running."""
        if not self._refresh_lock.acquire(blocking=False):
            return None
        try:
            now = time.monotonic()
            with self._lock:
                due = [s for s in self.sources if (only is None or s.name in only) and self._due(s, now, force)]
                started: list[tuple[Source, Future[SourceResult]]] = []
                for s in due:
                    self._last_start[s.name] = now
                    fut = self._pool.submit(self._run_one, s)
                    self._inflight[s.name] = fut
                    started.append((s, fut))
            deadline = time.monotonic() + max((s.timeout for s, _ in started), default=0)
            for s, fut in started:
                remaining = min(s.timeout, max(0.0, deadline - time.monotonic()))
                wait([fut], timeout=remaining)
                with self._lock:
                    if fut.done():
                        self._inflight.pop(s.name, None)
                        self.results[s.name] = fut.result()
                    else:
                        self.results[s.name] = SourceResult.fail(s.name, f"took longer than {s.timeout:g} s")
                        fut.add_done_callback(lambda f, n=s.name: self._finished(n, f))
            with self._lock:
                snapshot = dict(self.results)
            return rules.build(snapshot, self.state, self.cfg)
        finally:
            self._refresh_lock.release()

    def rebuild(self) -> Status:
        """A new Status from the last answers, without checking again (after a choice in the panel)."""
        with self._lock:
            snapshot = dict(self.results)
        return rules.build(snapshot, self.state, self.cfg)

    def shutdown(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
