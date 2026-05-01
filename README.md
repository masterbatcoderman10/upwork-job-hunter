# Upwork Job Hunter

Polls Upwork's `mostRecentJobsFeed` GraphQL API on a configurable interval, applies hard filters, enriches jobs with `jobAuthDetails`, and saves new jobs as timestamped JSON.

**What it does:** Runs an unattended polling loop. Extracts live auth tokens from your Firefox `cookies.sqlite`, launches a stealth browser (camoufox), fetches the job feed from inside the browser page, filters/ enriches/ deduplicates, and writes JSON.

**What it is NOT:** A notification system. A proposal generator. A tool that works without a live authenticated Firefox session.

---

## Prerequisites

- Python 3.9+
- Firefox running with the profile configured in `config.yaml`
- The Upwork tab must be open in that Firefox profile (session must be active)
- `cookies.sqlite` must be accessible (Firefox unlocks it while running)

## Quick Start

```bash
# 1. Clone / navigate to the project
cd ~/Documents/Projects/tools/upwork-job-hunter

# 2. Create venv and install
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# 3. Verify config
# Edit config.yaml — ensure firefox_profile matches your setup.
# The token will be auto-discovered; token_cookie_name is a hint/fallback.

# 4. Run once (verify it works before leaving it running)
python -m src.monitor --once --config ./config.yaml

# 5. Run as daemon (polls every interval_minutes)
python -m src.monitor --daemon --config ./config.yaml
```

---

## Key Constraints

### Token Rotation
The bearer token stored in `cookies.sqlite` **rotates on every Firefox restart**. This tool handles it by auto-discovering working tokens on each cycle. This means:

- Firefox must be running with the configured profile
- The Upwork tab should be open (or recently closed session is still valid)
- If tokens go stale, the tool retries 3 times with 5s backoff, then skips the cycle

### In-Browser Fetch Only
All GraphQL calls are executed via `page.evaluate(fetch(...))` from **inside the camoufox page context**. Raw HTTP replay (e.g. `requests`, `ctx.request`) hits Cloudflare 403. This is not a bug — it's the only working pattern.

---

## CLI

```bash
python -m src.monitor --once          # single poll, exits
python -m src.monitor --daemon        # loop forever (default)
python -m src.monitor --config /path/to/config.yaml --once
```

## Output

Each poll cycle writes `output/poll_<timestamp>.json`:

```json
{
  "poll_timestamp": "2026-04-24T12:00:00Z",
  "poll_duration_seconds": 4.2,
  "paging": { "total": 1973, "returned": 100, "offset": 0 },
  "filter_stats": { "total_in": 100, "after_tier": 42, ... },
  "filters": { "tier": ["tier1", "tier2"], ... },
  "counts": { "fetched": 100, "filtered": 42, "new": 12, "enriched": 12 },
  "jobs": [
    {
      "feed": { "id": "...", "ciphertext": "...", "title": "...", ... },
      "details": {
        "opening": { "job": { ..., "clientActivity": { "totalApplicants": 47 } } },
        "buyer": { "enterprise": false, "workHistory": [...] }
      }
    }
  ]
}
```

Old files are auto-pruned (`output_keep_last: 10` in config).

---

## Architecture

```
upwork-job-hunter/
├── config.yaml              # All configuration
├── output/                  # Timestamped JSON polls (auto-created)
├── jobs.db                  # SQLite dedupe store (auto-created)
├── src/
│   ├── __init__.py
│   ├── config.py            # YAML config loader + dataclasses
│   ├── auth.py              # Token extraction from cookies.sqlite + auto-discovery
│   ├── browser.py           # camoufox session + in-page gql_fetch
│   ├── queries.py            # All GraphQL query strings
│   ├── feed.py              # mostRecentJobsFeed acquisition
│   ├── details.py           # jobAuthDetails enrichment
│   ├── filters.py           # Phase 1 hard filters (tier, budget, hires, etc.)
│   ├── dedupe.py            # SQLite dedupe + change tracking
│   ├── output.py            # JSON serialization + rotation + pruning
│   ├── ws_server.py         # Phase 2 stub (no-op in Phase 1)
│   └── monitor.py           # Main polling loop entry point
├── pyproject.toml
├── requirements.txt
└── README.md
```

---

## Filters

All filters are applied pre-enrichment to reduce API volume:

| Field | Config key | Default | Notes |
|---|---|---|---|
| Talent tier | `filters.tier` | `["tier1", "tier2"]` | tier1=Top Rated, tier2=Rising Talent |
| Workload | `filters.workload` | `[]` (any) | e.g. `["Part-time", "Full-time"]` |
| Budget minimum | `filters.budget_min` | `null` | USD, applies to fixed-price jobs |
| Client hires min | `filters.hires_min` | `null` | client's total past hires |
| Categories | `filters.categories` | `[]` (any) | e.g. `["Web Development"]` |

---

## Troubleshooting

**"Firefox does not appear to be running"**
→ Start Firefox with the configured profile, then open upwork.com at least once.

**"Auth: no token with feed access found"**
→ The session expired. Open upwork.com in Firefox and log in again, then re-run.

**"TLS13_DOWNGRADE" or 403 errors**
→ The token is rate-limited or expired. Wait a few minutes and retry.

**Headless fails on first run**
→ Set `headless: false` in config.yaml and retry. Some environments block headless mode initially.

---

## Phase 2 (not yet implemented)

- Firefox extension WebSocket bridge for SSR-only fields (client star rating, hire rate, total paid, etc.)
- Notification delivery (Telegram, Discord)
- Proposal generation
- Tracking of already-applied jobs
