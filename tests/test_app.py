"""Unit tests for EuroMetalTrends classifier, aggregated storage, and HTTP server."""

from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT_DIR / "src"))

from eurometaltrends.classifier import classify_text
from eurometaltrends.config import Settings
from eurometaltrends.poller import TrendPoller
from eurometaltrends.server import TrendHTTPServer
from eurometaltrends.storage import AggregatedStore, ClassifiedEvent


class ClassifierTests(unittest.TestCase):
    def test_categories_detected(self) -> None:
        self.assertEqual(classify_text("Interview exclusive du chanteur"), "interview")
        self.assertEqual(classify_text("Officiel : nouvel album annoncé !"), "news")
        self.assertEqual(classify_text("Nouvelle tournée européenne 2026 au Zénith"), "tour")
        self.assertEqual(classify_text("Hellfest running order et camping"), "festival")
        self.assertEqual(classify_text("Quelqu'un sait où garer sa voiture ?"), "question")
        self.assertEqual(classify_text("Unpopular opinion about guitar tone"), "discussion")


class StoragePrivacyAndAggregationTests(unittest.TestCase):
    def test_deduplication_and_no_raw_text_columns(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.sqlite3"
            store = AggregatedStore(db_path)
            now = time.time()
            ev = ClassifiedEvent(
                thing_id="t3_abc123",
                subreddit="Hellfest",
                kind="post",
                category="festival",
                created_utc=now,
                score=42,
            )
            # Duplicate insertion must be ignored
            self.assertEqual(store.record_events([ev, ev]), 1)
            summary = store.get_dashboard_summary(subreddit="Hellfest", hours=24)
            self.assertEqual(summary["totals"]["items"], 1)
            self.assertEqual(summary["totals"]["posts"], 1)
            self.assertEqual(summary["totals"]["score"], 42)
            store.close()

            # Verify database schema contains no raw text or author columns
            conn = sqlite3.connect(str(db_path))
            cols = {
                row[1]
                for table in ("hourly_metrics", "seen_items")
                for row in conn.execute(f"PRAGMA table_info({table})").fetchall()
            }
            conn.close()
            for forbidden in ("title", "body", "selftext", "author", "username", "text"):
                self.assertNotIn(forbidden, cols)


class ServerDemoModeTests(unittest.TestCase):
    def test_health_and_stats_endpoints(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            settings = Settings(
                reddit_client_id="",
                reddit_client_secret="",
                reddit_access_token="",
                reddit_user_agent="test:EuroMetalTrends:v0.1.0",
                subreddits=("Hellfest", "Metalleux", "Wacken", "downloadfestival"),
                poll_interval_seconds=180,
                db_path=Path(tmp) / "demo.sqlite3",
                host="127.0.0.1",
                port=0,
                force_demo=True,
            )
            store = AggregatedStore(settings.db_path)
            poller = TrendPoller(settings, store)
            poller.start()
            server = TrendHTTPServer(("127.0.0.1", 0), settings, store, poller)
            port = server.server_address[1]
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()

            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=5) as r:
                    health = json.loads(r.read().decode("utf-8"))
                self.assertTrue(health["ok"])
                self.assertEqual(health["status"]["mode"], "demo")

                with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/stats?hours=24", timeout=5) as r:
                    stats = json.loads(r.read().decode("utf-8"))
                self.assertGreater(stats["totals"]["items"], 0)
                self.assertEqual(
                    stats["status"]["combined_endpoint"],
                    "/r/Hellfest+Metalleux+Wacken+downloadfestival/new",
                )

                with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as r:
                    html = r.read().decode("utf-8")
                self.assertIn("Euro<span class=\"accent\">Metal</span>Trends", html)
            finally:
                poller.stop()
                server.shutdown()
                server.server_close()
                store.close()


if __name__ == "__main__":
    unittest.main()
