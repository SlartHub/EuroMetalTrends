# EuroMetalTrends *(WIP)*

> A free, non-commercial community dashboard visualizing activity trends, discussion spikes, and seasonal highlights across the French and European metalhead community.

*Project status: Early development — currently requesting Reddit Data API access.*

## Overview

**EuroMetalTrends** helps metal fans in France and Europe discover what the community is talking about, track seasonal peaks around European festivals, tour announcements, and album releases, and follow overall community activity through public, interactive charts.

## Reddit API Usage

This application follows Reddit's Data API Terms and Responsible Builder Policy:

- **100% Read-Only:** Uses the official Reddit OAuth API exclusively to read public content. It never submits posts, comments, votes, or sends private messages.
- **Targeted Public Subreddits (Initial Scope):**
  - `r/Hellfest`
  - `r/Metalleux`
  - `r/Wacken`
  - `r/downloadfestival`
- **Low-Impact Polling:** Fetches new posts and comments periodically (every few minutes) using combined multireddit endpoints (`/r/Hellfest+Metalleux+Wacken+downloadfestival/new` and `/comments`), keeping traffic to only a couple of requests per minute—well within Reddit's API rate limits.
- **Compliant Requests:** Uses a descriptive, compliant `User-Agent` and strictly respects `X-Ratelimit-*` response headers with backoff handling.

## Data Handling & Privacy

- **Transient Text Classification:** Post and comment text is processed transiently in memory solely to classify high-level content types (e.g., news, questions, interviews, festival discussions, tour announcements).
- **Aggregated Storage Only:** Only anonymized, aggregated time-series metrics (activity volumes, category counts, and event trends) are persisted. Raw user-generated text is not stored or mirrored.
- **No User Tracking or Profiling:** No personal user data, individual histories, or cross-platform user matching are collected or stored.
- **No AI/ML Training:** No Reddit data is used to train or fine-tune any AI or machine learning models.
- **Non-Commercial:** This is a free, open community project.

## Planned Architecture

1. **Collector (`reddit_client.py` / `poller.py`):** Lightweight scheduled poller querying combined Reddit API endpoints (`/r/Hellfest+Metalleux+Wacken+downloadfestival/new` and `/comments`) with OAuth2 read-only credentials and strict `X-Ratelimit-*` handling.
2. **Transient Classifier (`classifier.py`):** In-memory categorization of incoming public posts/comments into topic/type buckets (`news`, `interview`, `question`, `tour`, `festival`, `discussion`). Raw text is immediately discarded.
3. **Aggregated Storage (`storage.py`):** Local SQLite database storing only hourly aggregated counters and trend metrics (zero raw user text or usernames).
4. **Web Dashboard (`server.py` / `web/index.html`):** Free public frontend receiving near real-time updates via Server-Sent Events (SSE).

## Quickstart (Zero External Dependencies)

Requires **Python 3.10+** (standard library only).

### 1. Run in Demo Mode (no token required)

```bash
python3 run.py --demo
```

Open `http://127.0.0.1:8080` in your browser to preview the dashboard with simulated live events.

### 2. Connect Your Reddit OAuth2 Credentials

Once Reddit approves API access:

```bash
cp .env.example .env
```

Fill in either:
- `REDDIT_CLIENT_ID` and `REDDIT_CLIENT_SECRET` *(recommended — automatic OAuth2 app-only Bearer token refresh)*, or
- `REDDIT_ACCESS_TOKEN` *(direct pre-issued Bearer token)*

Update `REDDIT_USER_AGENT` with your compliant User-Agent string, then start:

```bash
python3 run.py
```

### 3. Run Tests

```bash
python3 -m unittest discover -s tests -v
```

## License

This project is licensed under the [MIT License](LICENSE).
