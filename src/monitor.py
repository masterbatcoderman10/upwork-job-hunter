#!/usr/bin/env python3
"""Upwork Job Monitor — Phase 1 entry point.

Runs the polling loop per PRD Section 3.1:
  extract cookies → launch camoufox → verify auth → fetch feed (paged)
  → filter → dedupe → enrich → write JSON → sleep.

Usage:
    python -m src.monitor --once
    python -m src.monitor --daemon
    python -m src.monitor --config ./config.yaml --once
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

# Support both `python -m src.monitor` and direct `./src/monitor.py`.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from src.auth import extract_cookies, get_working_token
    from src.browser import browser_session, ensure_firefox_running
    from src.config import Config, load_config
    from src.dedupe import get_new_jobs, init_db, mark_all_seen
    from src.details import enrich_jobs
    from src.feed import fetch_all_feed
    from src.filters import apply_filters
    from src.output import write_poll_json
else:
    from .auth import extract_cookies, get_working_token
    from .browser import browser_session, ensure_firefox_running
    from .config import Config, load_config
    from .dedupe import get_new_jobs, init_db, mark_all_seen
    from .details import enrich_jobs
    from .feed import fetch_all_feed
    from .filters import apply_filters
    from .output import write_poll_json


log = logging.getLogger("upwork_monitor")


def _setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )


async def _verify_with_retries(page, cookies_sqlite: Path, cfg: Config) -> str | None:
    """Try get_working_token up to auth.verify_retries times."""
    for attempt in range(cfg.auth.verify_retries):
        token = await get_working_token(page, cookies_sqlite, cfg.token_cookie_name)
        if token:
            return token
        if attempt + 1 < cfg.auth.verify_retries:
            log.warning(
                "auth attempt %d/%d failed, retry in %.1fs",
                attempt + 1,
                cfg.auth.verify_retries,
                cfg.auth.verify_backoff_seconds,
            )
            await asyncio.sleep(cfg.auth.verify_backoff_seconds)
    return None


async def run_once(cfg: Config) -> bool:
    """Single poll cycle. Returns True on success, False on skipped/failure."""
    t0 = time.monotonic()
    poll_started = datetime.now(timezone.utc)

    ensure_firefox_running(cfg.firefox_profile)

    cookies_sqlite = cfg.cookies_sqlite_path
    try:
        cookies = extract_cookies(cookies_sqlite)
    except FileNotFoundError as e:
        log.error("cannot read cookies.sqlite: %s", e)
        return False

    conn = init_db(cfg.db_path)

    try:
        async with browser_session(cookies, headless=cfg.headless) as (_b, _c, page):
            token = await _verify_with_retries(page, cookies_sqlite, cfg)
            if not token:
                log.warning("auth failed after retries — skipping cycle")
                return False

            feed_results, paging = await fetch_all_feed(
                page, token, cfg.max_pages_per_cycle, cfg.stagger_delay_seconds
            )
            log.info("feed: fetched %d jobs (total=%d)", len(feed_results), paging["total"])

            filtered, fstats = apply_filters(feed_results, cfg.filters)

            new_jobs = get_new_jobs(conn, filtered)

            enriched = await enrich_jobs(
                page, token, new_jobs, cfg.stagger_delay_seconds
            )

            mark_all_seen(conn, new_jobs)

            duration = round(time.monotonic() - t0, 2)
            poll_data = {
                "poll_timestamp": poll_started.isoformat().replace("+00:00", "Z"),
                "poll_duration_seconds": duration,
                "paging": paging,
                "filter_stats": fstats.as_dict(),
                "filters": {
                    "tier": cfg.filters.tier,
                    "workload": cfg.filters.workload or None,
                    "budget_min": cfg.filters.budget_min,
                    "hires_min": cfg.filters.hires_min,
                    "categories": cfg.filters.categories or None,
                },
                "counts": {
                    "fetched": len(feed_results),
                    "filtered": len(filtered),
                    "new": len(new_jobs),
                    "enriched": sum(1 for x in enriched if x["details"]),
                },
                "jobs": enriched,
            }

            write_poll_json(
                cfg.output_dir,
                poll_data,
                max_bytes=cfg.output_max_bytes,
                keep_last=cfg.output_keep_last,
            )

            log.info(
                "cycle done in %.2fs: fetched=%d filtered=%d new=%d enriched=%d",
                duration,
                len(feed_results),
                len(filtered),
                len(new_jobs),
                poll_data["counts"]["enriched"],
            )
            return True
    finally:
        conn.close()


async def run_loop(cfg: Config) -> None:
    interval = cfg.interval_minutes * 60
    log.info("daemon loop start — interval=%ds", interval)
    while True:
        try:
            await run_once(cfg)
        except Exception:
            log.exception("run_once crashed — continuing after interval")
        log.info("sleeping %ds until next poll", interval)
        await asyncio.sleep(interval)


def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(description="Upwork Job Monitor (Phase 1)")
    ap.add_argument("--config", default="./config.yaml", help="path to config.yaml")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true", help="run single poll and exit")
    mode.add_argument("--daemon", action="store_true", help="run loop (default)")
    return ap.parse_args()


def main() -> int:
    args = _parse_args()
    cfg = load_config(args.config)
    _setup_logging(cfg.log_level)

    try:
        if args.once:
            ok = asyncio.run(run_once(cfg))
            return 0 if ok else 1
        asyncio.run(run_loop(cfg))
        return 0
    except KeyboardInterrupt:
        log.info("interrupted — shutting down")
        return 0


if __name__ == "__main__":
    sys.exit(main())
