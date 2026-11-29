"""Aggregated-only SQLite storage.

By design, this module NEVER stores raw post/comment text, URLs, or Reddit usernames.
It stores only:
- Hourly aggregated metrics by (bucket_hour, subreddit, kind, category)
- A short-lived deduplication table of Reddit thing IDs (e.g. 't3_abc') pruned after 48h
"""

from __future__ import annotations

import sqlite3
import threading
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .classifier import CATEGORIES


@dataclass(frozen=True)
class ClassifiedEvent:
    """Minimal anonymized representation of a classified Reddit item."""

    thing_id: str
    subreddit: str
    kind: str  # "post" or "comment"
    category: str
    created_utc: float
    score: int = 1


class AggregatedStore:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS hourly_metrics (
                    bucket_hour TEXT NOT NULL,
                    subreddit   TEXT NOT NULL,
                    kind        TEXT NOT NULL,
                    category    TEXT NOT NULL,
                    item_count  INTEGER NOT NULL DEFAULT 0,
                    score_sum   INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (bucket_hour, subreddit, kind, category)
                );

                CREATE TABLE IF NOT EXISTS seen_items (
                    thing_id    TEXT PRIMARY KEY,
                    seen_at_utc REAL NOT NULL
                );
                """
            )

    @staticmethod
    def _to_hour_bucket(created_utc: float) -> str:
        dt = datetime.fromtimestamp(created_utc, tz=timezone.utc)
        return dt.strftime("%Y-%m-%dT%H:00Z")

    def record_events(self, events: list[ClassifiedEvent]) -> int:
        """Record new classified events into hourly aggregates. Returns count added."""
        if not events:
            return 0
        now = time.time()
        inserted = 0
        with self._lock, self._conn:
            for ev in events:
                cur = self._conn.execute(
                    "INSERT OR IGNORE INTO seen_items (thing_id, seen_at_utc) VALUES (?, ?)",
                    (ev.thing_id, now),
                )
                if cur.rowcount == 0:
                    continue
                bucket = self._to_hour_bucket(ev.created_utc)
                self._conn.execute(
                    """
                    INSERT INTO hourly_metrics (bucket_hour, subreddit, kind, category, item_count, score_sum)
                    VALUES (?, ?, ?, ?, 1, ?)
                    ON CONFLICT (bucket_hour, subreddit, kind, category)
                    DO UPDATE SET
                        item_count = item_count + 1,
                        score_sum = score_sum + excluded.score_sum
                    """,
                    (bucket, ev.subreddit, ev.kind, ev.category, ev.score),
                )
                inserted += 1

            # Prune deduplication entries older than 48h
            cutoff = now - 48 * 3600
            self._conn.execute("DELETE FROM seen_items WHERE seen_at_utc < ?", (cutoff,))
        return inserted

    def get_dashboard_summary(self, subreddit: str | None = None, hours: int = 24) -> dict:
        """Return aggregated metrics ready for the dashboard frontend."""
        cutoff_dt = datetime.fromtimestamp(time.time() - hours * 3600, tz=timezone.utc)
        cutoff_bucket = cutoff_dt.strftime("%Y-%m-%dT%H:00Z")

        where = ["bucket_hour >= ?"]
        params: list[object] = [cutoff_bucket]
        if subreddit and subreddit != "all":
            where.append("subreddit = ?")
            params.append(subreddit)
        where_sql = " AND ".join(where)

        with self._lock:
            totals_row = self._conn.execute(
                f"""
                SELECT
                    COALESCE(SUM(item_count), 0) AS total_items,
                    COALESCE(SUM(CASE WHEN kind = 'post' THEN item_count ELSE 0 END), 0) AS total_posts,
                    COALESCE(SUM(CASE WHEN kind = 'comment' THEN item_count ELSE 0 END), 0) AS total_comments,
                    COALESCE(SUM(score_sum), 0) AS total_score
                FROM hourly_metrics
                WHERE {where_sql}
                """,
                params,
            ).fetchone()

            by_sub_rows = self._conn.execute(
                """
                SELECT subreddit, SUM(item_count) AS count, SUM(score_sum) AS score
                FROM hourly_metrics
                WHERE bucket_hour >= ?
                GROUP BY subreddit
                ORDER BY count DESC
                """,
                (cutoff_bucket,),
            ).fetchall()

            by_cat_rows = self._conn.execute(
                f"""
                SELECT category, SUM(item_count) AS count
                FROM hourly_metrics
                WHERE {where_sql}
                GROUP BY category
                ORDER BY count DESC
                """,
                params,
            ).fetchall()

            timeline_rows = self._conn.execute(
                f"""
                SELECT
                    bucket_hour,
                    SUM(CASE WHEN kind = 'post' THEN item_count ELSE 0 END) AS posts,
                    SUM(CASE WHEN kind = 'comment' THEN item_count ELSE 0 END) AS comments,
                    SUM(item_count) AS total
                FROM hourly_metrics
                WHERE {where_sql}
                GROUP BY bucket_hour
                ORDER BY bucket_hour ASC
                """,
                params,
            ).fetchall()

        cat_map = {cat: 0 for cat in CATEGORIES}
        for row in by_cat_rows:
            cat_map[row["category"]] = int(row["count"])

        return {
            "window_hours": hours,
            "filter_subreddit": subreddit or "all",
            "totals": {
                "items": int(totals_row["total_items"]),
                "posts": int(totals_row["total_posts"]),
                "comments": int(totals_row["total_comments"]),
                "score": int(totals_row["total_score"]),
            },
            "by_subreddit": [
                {
                    "subreddit": r["subreddit"],
                    "count": int(r["count"]),
                    "score": int(r["score"]),
                }
                for r in by_sub_rows
            ],
            "by_category": [
                {"category": cat, "count": cat_map[cat]}
                for cat in sorted(cat_map, key=lambda c: cat_map[c], reverse=True)
            ],
            "timeline": [
                {
                    "bucket_hour": r["bucket_hour"],
                    "posts": int(r["posts"]),
                    "comments": int(r["comments"]),
                    "total": int(r["total"]),
                }
                for r in timeline_rows
            ],
        }

    def close(self) -> None:
        with self._lock:
            self._conn.close()
