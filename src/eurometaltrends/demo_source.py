"""Simulated feed generator for local DEMO mode (before Reddit API token is set)."""

from __future__ import annotations

import math
import random
import time
import uuid

from .classifier import classify_text
from .storage import ClassifiedEvent

_SAMPLE_ITEMS: list[tuple[str, str, str]] = [
    ("Hellfest", "Running order 2026 : vos conflits d'horaires sur la Mainstage ?", "Festival"),
    ("Hellfest", "Officiel : nouvel album annoncé pour Gojira avant Clisson !", "News"),
    ("Hellfest", "Des conseils pour le camping et les bracelets cashless ?", "Question"),
    ("Hellfest", "Interview exclusive du programmateur sur la Warzone et Temple", "Interview"),
    ("Metalleux", "Nouvelle tournée européenne de Landmvrks + dates au Zénith", "Tour"),
    ("Metalleux", "Sortie du nouveau single aujourd'hui, vos avis ?", "News"),
    ("Metalleux", "Quelqu'un sait où trouver des billets pour le concert à l'Olympia ?", "Question"),
    ("Metalleux", "Podcast et entretien avec le batteur sur l'enregistrement", "Interview"),
    ("Metalleux", "Quel est votre meilleur souvenir de live cette année ?", ""),
    ("Wacken", "Wacken 2026 lineup update and festival ground map", "Festival"),
    ("Wacken", "Anyone know how to book the shuttle from Hamburg?", "Question"),
    ("Wacken", "New album premiere and official music video drop", "News"),
    ("downloadfestival", "Download 2026 European tour dates and ticket info", "Tour"),
    ("downloadfestival", "Band Q&A / interview before the mainstage set", "Interview"),
    ("downloadfestival", "Festival camping tips for first-timers?", "Question"),
    ("downloadfestival", "Unpopular opinion about modern metal production", ""),
]


class DemoDataSource:
    """Produces realistic classified events for Hellfest, Metalleux, Wacken, downloadfestival."""

    def __init__(self, subreddits: tuple[str, ...]) -> None:
        self._subreddits = subreddits
        self._rng = random.Random(42)

    def generate_initial_history(self, hours: int = 24) -> list[ClassifiedEvent]:
        """Seed 24h of realistic aggregated activity so charts look alive immediately."""
        now = time.time()
        events: list[ClassifiedEvent] = []
        for h in range(hours, 0, -1):
            base_ts = now - h * 3600
            # Simulate European daytime/evening wave
            wave = 1.0 + 0.6 * math.sin((24 - h) * math.pi / 12.0)
            n_items = max(3, int(round(8 * wave + self._rng.randint(-2, 4))))
            for _ in range(n_items):
                ev = self._make_event(base_ts + self._rng.uniform(0, 3500))
                events.append(ev)
        return events

    def generate_live_tick(self) -> list[ClassifiedEvent]:
        """Produce a small batch of new simulated events for near real-time SSE demo."""
        now = time.time()
        count = self._rng.randint(2, 5)
        return [self._make_event(now - self._rng.uniform(0, 30)) for _ in range(count)]

    def _make_event(self, created_utc: float) -> ClassifiedEvent:
        candidates = [
            item for item in _SAMPLE_ITEMS if item[0] in self._subreddits
        ] or _SAMPLE_ITEMS
        sub, text, flair = self._rng.choice(candidates)
        kind = "post" if self._rng.random() < 0.28 else "comment"
        # Classify transiently and immediately discard the text
        category = classify_text(title=text, flair=flair)
        prefix = "t3" if kind == "post" else "t1"
        return ClassifiedEvent(
            thing_id=f"{prefix}_demo_{uuid.uuid4().hex[:10]}",
            subreddit=sub,
            kind=kind,
            category=category,
            created_utc=created_utc,
            score=self._rng.randint(1, 45 if kind == "post" else 18),
        )
