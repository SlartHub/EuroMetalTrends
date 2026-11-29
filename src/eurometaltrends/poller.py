"""Background poller and SSE event broadcaster."""

from __future__ import annotations

import logging
import queue
import threading
import time

from .config import Settings
from .demo_source import DemoDataSource
from .reddit_client import RateLimitState, RedditReadOnlyClient
from .storage import AggregatedStore

logger = logging.getLogger(__name__)


class TrendPoller:
    """Periodically polls Reddit (or demo generator) and notifies connected SSE clients."""

    def __init__(self, settings: Settings, store: AggregatedStore) -> None:
        self.settings = settings
        self.store = store
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._subscribers: set[queue.Queue[dict]] = set()
        self._sub_lock = threading.Lock()

        self._client = (
            RedditReadOnlyClient(settings) if settings.has_reddit_credentials else None
        )
        self._demo = DemoDataSource(settings.subreddits)

        self.last_poll_utc: float | None = None
        self.last_error: str | None = None
        self.total_polls: int = 0

    def subscribe(self) -> queue.Queue[dict]:
        q: queue.Queue[dict] = queue.Queue(maxsize=20)
        with self._sub_lock:
            self._subscribers.add(q)
        return q

    def unsubscribe(self, q: queue.Queue[dict]) -> None:
        with self._sub_lock:
            self._subscribers.discard(q)

    def _broadcast(self, payload: dict) -> None:
        with self._sub_lock:
            dead: list[queue.Queue[dict]] = []
            for q in self._subscribers:
                try:
                    q.put_nowait(payload)
                except queue.Full:
                    dead.append(q)
            for q in dead:
                self._subscribers.discard(q)

    def get_status(self) -> dict:
        rl = self._client.rate_limit if self._client else RateLimitState()
        return {
            "mode": self.settings.mode,
            "subreddits": list(self.settings.subreddits),
            "combined_endpoint": f"/r/{self.settings.combined_subreddit_path}/new",
            "poll_interval_seconds": (
                self.settings.poll_interval_seconds
                if self.settings.mode == "live"
                else 8
            ),
            "last_poll_utc": self.last_poll_utc,
            "total_polls": self.total_polls,
            "last_error": self.last_error,
            "rate_limit": rl.to_dict(),
        }

    def poll_once(self) -> int:
        """Execute a single poll cycle and broadcast updates if new items arrived."""
        try:
            if self._client is not None:
                events = self._client.fetch_latest_events()
            else:
                events = self._demo.generate_live_tick()

            added = self.store.record_events(events)
            self.last_poll_utc = time.time()
            self.total_polls += 1
            self.last_error = None

            if added > 0:
                self._broadcast(
                    {
                        "type": "update",
                        "added": added,
                        "timestamp": self.last_poll_utc,
                        "status": self.get_status(),
                    }
                )
            return added
        except Exception as exc:
            self.last_error = str(exc)
            logger.exception("Poll cycle failed: %s", exc)
            self._broadcast(
                {
                    "type": "status",
                    "status": self.get_status(),
                }
            )
            return 0

    def start(self) -> None:
        if self.settings.mode == "demo":
            summary = self.store.get_dashboard_summary(hours=24)
            if summary["totals"]["items"] == 0:
                seed = self._demo.generate_initial_history(hours=24)
                self.store.record_events(seed)
                logger.info("Seeded %d demo aggregated events", len(seed))

        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_loop, name="trend-poller", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=3)

    def _run_loop(self) -> None:
        # In demo mode, tick every 8s so the user can see live SSE updates immediately.
        # In live Reddit API mode, honor configured poll_interval_seconds (default 180s).
        interval = (
            self.settings.poll_interval_seconds
            if self.settings.mode == "live"
            else 8
        )
        while not self._stop_event.is_set():
            self.poll_once()
            self._stop_event.wait(interval)
