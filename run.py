#!/usr/bin/env python3
"""Entrypoint for EuroMetalTrends dashboard & Reddit read-only poller."""

from __future__ import annotations

import argparse
import logging
import signal
import sys
from pathlib import Path

# Allow running directly without installing the package
ROOT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT_DIR / "src"))

from eurometaltrends.config import load_settings
from eurometaltrends.poller import TrendPoller
from eurometaltrends.server import TrendHTTPServer
from eurometaltrends.storage import AggregatedStore


def main() -> None:
    parser = argparse.ArgumentParser(description="EuroMetalTrends community dashboard")
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Force simulated demo mode even if Reddit credentials exist in .env",
    )
    parser.add_argument("--port", type=int, help="Override HTTP server port")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    settings = load_settings(base_dir=ROOT_DIR, force_demo=args.demo)
    if args.port:
        from dataclasses import replace

        settings = replace(settings, port=args.port)

    store = AggregatedStore(settings.db_path)
    poller = TrendPoller(settings, store)
    poller.start()

    server = TrendHTTPServer((settings.host, settings.port), settings, store, poller)

    def _shutdown(*_args) -> None:
        logging.info("Shutting down EuroMetalTrends...")
        poller.stop()
        server.shutdown()

    signal.signal(signal.SIGINT, _shutdown)
    signal.signal(signal.SIGTERM, _shutdown)

    logging.info(
        "EuroMetalTrends running in %s mode on http://%s:%d (subreddits: %s)",
        settings.mode.upper(),
        settings.host,
        settings.port,
        ", ".join(f"r/{s}" for s in settings.subreddits),
    )

    try:
        server.serve_forever()
    finally:
        poller.stop()
        server.server_close()
        store.close()


if __name__ == "__main__":
    main()
