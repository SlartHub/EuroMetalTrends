"""Configuration loader with zero external dependencies (.env + environment)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def _load_dotenv(env_path: Path) -> None:
    """Load key=value pairs from a .env file without overriding existing env vars."""
    if not env_path.is_file():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


@dataclass(frozen=True)
class Settings:
    reddit_client_id: str
    reddit_client_secret: str
    reddit_access_token: str
    reddit_user_agent: str
    subreddits: tuple[str, ...]
    poll_interval_seconds: int
    db_path: Path
    host: str
    port: int
    force_demo: bool = False

    @property
    def has_reddit_credentials(self) -> bool:
        if self.force_demo:
            return False
        return bool(
            self.reddit_access_token
            or (self.reddit_client_id and self.reddit_client_secret)
        )

    @property
    def mode(self) -> str:
        return "live" if self.has_reddit_credentials else "demo"

    @property
    def combined_subreddit_path(self) -> str:
        return "+".join(self.subreddits)


def load_settings(base_dir: Path | None = None, force_demo: bool = False) -> Settings:
    root = base_dir or Path.cwd()
    _load_dotenv(root / ".env")

    raw_subs = os.environ.get(
        "TARGET_SUBREDDITS", "Hellfest,Metalleux,Wacken,downloadfestival"
    )
    subreddits = tuple(s.strip() for s in raw_subs.split(",") if s.strip())

    poll_interval = max(30, int(os.environ.get("POLL_INTERVAL_SECONDS", "180")))
    db_rel = os.environ.get("DB_PATH", "data/trends.sqlite3")
    db_path = Path(db_rel)
    if not db_path.is_absolute():
        db_path = root / db_path

    return Settings(
        reddit_client_id=os.environ.get("REDDIT_CLIENT_ID", "").strip(),
        reddit_client_secret=os.environ.get("REDDIT_CLIENT_SECRET", "").strip(),
        reddit_access_token=os.environ.get("REDDIT_ACCESS_TOKEN", "").strip(),
        reddit_user_agent=os.environ.get(
            "REDDIT_USER_AGENT",
            "linux:EuroMetalTrends:v0.1.0 (read-only community trends dashboard)",
        ).strip(),
        subreddits=subreddits,
        poll_interval_seconds=poll_interval,
        db_path=db_path,
        host=os.environ.get("HOST", "127.0.0.1").strip(),
        port=int(os.environ.get("PORT", "8080")),
        force_demo=force_demo,
    )
