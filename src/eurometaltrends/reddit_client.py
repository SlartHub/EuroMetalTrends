"""Read-only Reddit OAuth2 API client.

Supports:
- Standard OAuth2 application-only flow (client_id + client_secret -> Bearer token)
- Direct pre-issued Bearer token (REDDIT_ACCESS_TOKEN)

Strictly read-only: only performs GET requests on combined public multireddit
endpoints (/r/sub1+sub2/.../new and /comments), honors X-Ratelimit-* headers,
and classifies post/comment text transiently in memory before discarding it.
"""

from __future__ import annotations

import base64
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass

from .classifier import classify_text
from .config import Settings
from .storage import ClassifiedEvent

logger = logging.getLogger(__name__)

TOKEN_URL = "https://www.reddit.com/api/v1/access_token"
API_BASE = "https://oauth.reddit.com"


@dataclass
class RateLimitState:
    used: float | None = None
    remaining: float | None = None
    reset_seconds: float | None = None
    last_updated_utc: float | None = None

    def to_dict(self) -> dict:
        return {
            "used": self.used,
            "remaining": self.remaining,
            "reset_seconds": self.reset_seconds,
            "last_updated_utc": self.last_updated_utc,
        }


class RedditReadOnlyClient:
    """Minimal, zero-dependency, read-only Reddit Data API client."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._access_token: str | None = settings.reddit_access_token or None
        self._token_expires_at: float = float("inf") if self._access_token else 0.0
        self.rate_limit = RateLimitState()

    def _ensure_token(self) -> str:
        """Obtain or refresh an OAuth2 read-only Bearer token."""
        if self._access_token and time.time() < self._token_expires_at - 60:
            return self._access_token

        if not (self._settings.reddit_client_id and self._settings.reddit_client_secret):
            raise RuntimeError(
                "Missing Reddit OAuth credentials. Set REDDIT_CLIENT_ID & "
                "REDDIT_CLIENT_SECRET (or REDDIT_ACCESS_TOKEN) in .env."
            )

        raw_creds = (
            f"{self._settings.reddit_client_id}:{self._settings.reddit_client_secret}"
        ).encode("utf-8")
        basic = base64.b64encode(raw_creds).decode("ascii")
        body = urllib.parse.urlencode({"grant_type": "client_credentials"}).encode("utf-8")

        req = urllib.request.Request(
            TOKEN_URL,
            data=body,
            method="POST",
            headers={
                "Authorization": f"Basic {basic}",
                "User-Agent": self._settings.reddit_user_agent,
                "Content-Type": "application/x-www-form-urlencoded",
            },
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            payload = json.loads(resp.read().decode("utf-8"))

        self._access_token = payload["access_token"]
        expires_in = int(payload.get("expires_in", 3600))
        self._token_expires_at = time.time() + expires_in
        logger.info("Obtained Reddit OAuth2 token (expires in %ds)", expires_in)
        return self._access_token

    def _get_json(self, path: str, params: dict[str, str | int] | None = None) -> dict:
        """Perform an authenticated read-only GET request and update rate-limit state."""
        # Respect low remaining rate limit proactively
        if (
            self.rate_limit.remaining is not None
            and self.rate_limit.remaining < 5
            and self.rate_limit.reset_seconds
        ):
            wait = min(float(self.rate_limit.reset_seconds), 60.0)
            logger.warning("Rate limit low (%.0f remaining); sleeping %.1fs", self.rate_limit.remaining, wait)
            time.sleep(wait)

        token = self._ensure_token()
        query = f"?{urllib.parse.urlencode(params)}" if params else ""
        url = f"{API_BASE}{path}{query}"

        req = urllib.request.Request(
            url,
            method="GET",
            headers={
                "Authorization": f"Bearer {token}",
                "User-Agent": self._settings.reddit_user_agent,
                "Accept": "application/json",
            },
        )

        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                self._update_rate_limit(resp.headers)
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            self._update_rate_limit(exc.headers)
            if exc.code == 401 and not self._settings.reddit_access_token:
                # Token expired unexpectedly; clear and retry once
                self._access_token = None
                self._token_expires_at = 0.0
                token = self._ensure_token()
                req.remove_header("Authorization")
                req.add_header("Authorization", f"Bearer {token}")
                with urllib.request.urlopen(req, timeout=15) as resp:
                    self._update_rate_limit(resp.headers)
                    return json.loads(resp.read().decode("utf-8"))
            raise

    def _update_rate_limit(self, headers) -> None:
        if not headers:
            return
        try:
            used = headers.get("x-ratelimit-used")
            remaining = headers.get("x-ratelimit-remaining")
            reset = headers.get("x-ratelimit-reset")
            if used is not None:
                self.rate_limit.used = float(used)
            if remaining is not None:
                self.rate_limit.remaining = float(remaining)
            if reset is not None:
                self.rate_limit.reset_seconds = float(reset)
            self.rate_limit.last_updated_utc = time.time()
        except ValueError:
            pass

    def fetch_latest_events(self, limit: int = 50) -> list[ClassifiedEvent]:
        """Poll combined multireddit /new and /comments endpoints (2 GET calls total).

        Text is classified transiently in memory and immediately discarded.
        """
        multi = self._settings.combined_subreddit_path
        events: list[ClassifiedEvent] = []

        # 1. Recent submissions across all target subreddits
        posts_payload = self._get_json(f"/r/{multi}/new", {"limit": limit})
        for child in posts_payload.get("data", {}).get("children", []):
            data = child.get("data", {})
            thing_id = data.get("name")
            subreddit = data.get("subreddit")
            if not thing_id or not subreddit:
                continue
            category = classify_text(
                title=data.get("title") or "",
                body=data.get("selftext") or "",
                flair=data.get("link_flair_text") or "",
            )
            events.append(
                ClassifiedEvent(
                    thing_id=thing_id,
                    subreddit=subreddit,
                    kind="post",
                    category=category,
                    created_utc=float(data.get("created_utc") or time.time()),
                    score=int(data.get("score") or 1),
                )
            )

        # 2. Recent comments across all target subreddits
        comments_payload = self._get_json(f"/r/{multi}/comments", {"limit": limit})
        for child in comments_payload.get("data", {}).get("children", []):
            data = child.get("data", {})
            thing_id = data.get("name")
            subreddit = data.get("subreddit")
            if not thing_id or not subreddit:
                continue
            category = classify_text(
                title=data.get("link_title") or "",
                body=data.get("body") or "",
            )
            events.append(
                ClassifiedEvent(
                    thing_id=thing_id,
                    subreddit=subreddit,
                    kind="comment",
                    category=category,
                    created_utc=float(data.get("created_utc") or time.time()),
                    score=int(data.get("score") or 1),
                )
            )

        return events
