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

1. **Collector:** Lightweight scheduled poller querying combined Reddit API endpoints and public event/festival calendars.
2. **Classifier:** In-memory categorization of incoming public posts/comments into topic/type buckets.
3. **Aggregator & Storage:** Time-series database storing only aggregated counters and trend metrics.
4. **Web Dashboard:** Free public frontend displaying near real-time and historical community trend charts.

## License

This project is licensed under the [MIT License](LICENSE).
