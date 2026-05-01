"""Token + cookie extraction from Firefox cookies.sqlite, plus live token discovery.

The working bearer token rotates on Firefox restart. We handle this by:
  1. Using `token_cookie_name` hint as a fast path.
  2. Falling back to scanning all OAuth-shaped cookies and testing each
     against `user-context` and `mostRecentJobsFeed` until one has feed scope.
"""
from __future__ import annotations

import logging
import shutil
import sqlite3
import tempfile
from pathlib import Path

from .browser import gql_fetch
from .queries import (
    AUTH_ALIAS,
    AUTH_VERIFY_QUERY,
    FEED_ALIAS,
    FEED_AUTH_PROBE_QUERY,
    FEED_OPERATION,
)

log = logging.getLogger(__name__)

OAUTH_HINTS = ("oauth", "token", "visitor", "auth", "sb", "asb", "vt")


def _copy_cookies_db(cookies_sqlite: Path) -> Path:
    if not cookies_sqlite.exists():
        raise FileNotFoundError(f"cookies.sqlite not found: {cookies_sqlite}")
    tmp = Path(tempfile.mkdtemp()) / "cookies.sqlite"
    shutil.copy2(cookies_sqlite, tmp)
    return tmp


def extract_cookies(cookies_sqlite: Path) -> list[dict]:
    """Return Upwork cookies shaped for camoufox's ctx.add_cookies."""
    tmp = _copy_cookies_db(cookies_sqlite)
    conn = sqlite3.connect(tmp)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT name, value, host, path, isSecure FROM moz_cookies "
            "WHERE host LIKE '%upwork%'"
        ).fetchall()
    finally:
        conn.close()
    return [
        {
            "name": r["name"],
            "value": r["value"],
            "domain": r["host"],
            "path": r["path"] or "/",
            "secure": bool(r["isSecure"]),
        }
        for r in rows
    ]


def extract_candidate_tokens(cookies_sqlite: Path) -> dict[str, str]:
    """Return {cookie_name: value} for OAuth-shaped cookies."""
    tmp = _copy_cookies_db(cookies_sqlite)
    conn = sqlite3.connect(tmp)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT name, value FROM moz_cookies "
            "WHERE host LIKE '%upwork%' AND LENGTH(value) > 20"
        ).fetchall()
    finally:
        conn.close()
    return {
        r["name"]: r["value"]
        for r in rows
        if any(h in r["name"].lower() for h in OAUTH_HINTS)
    }


def get_token(cookies_sqlite: Path, name: str) -> str | None:
    tmp = _copy_cookies_db(cookies_sqlite)
    conn = sqlite3.connect(tmp)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute(
            "SELECT value FROM moz_cookies WHERE name = ?", (name,)
        ).fetchone()
    finally:
        conn.close()
    return row["value"] if row else None


async def verify_auth(page, token: str) -> tuple[bool, dict | None]:
    """Run user-context; return (ok, data). ok=True iff data.user.id present."""
    resp = await gql_fetch(
        page, token, AUTH_VERIFY_QUERY, alias=AUTH_ALIAS
    )
    if resp.get("errors"):
        log.debug("verify_auth errors: %s", resp["errors"])
        return False, resp
    user = (resp.get("data") or {}).get("user") or {}
    return bool(user.get("id")), resp


def _feed_probe_has_jobs(resp: dict | None) -> bool:
    if not resp or resp.get("errors"):
        return False

    feed = ((resp.get("data") or {}).get("mostRecentJobsFeed") or {})
    paging = feed.get("paging") or {}
    results = feed.get("results") or []

    try:
        total = int(paging.get("total") or 0)
    except (TypeError, ValueError):
        total = 0

    return total > 0 or bool(results)


async def verify_feed_auth(page, token: str) -> tuple[bool, dict | None]:
    """Run a tiny feed query; ok=True iff token has mostRecentJobsFeed scope."""
    resp = await gql_fetch(
        page,
        token,
        FEED_AUTH_PROBE_QUERY,
        variables={"limit": 1},
        operation_name=FEED_OPERATION,
        alias=FEED_ALIAS,
    )
    if resp.get("errors"):
        log.debug("verify_feed_auth errors: %s", resp["errors"])
        return False, resp
    return _feed_probe_has_jobs(resp), resp


async def verify_working_token(page, token: str) -> tuple[bool, dict[str, dict | None]]:
    """Confirm both identity and feed scope for a candidate token."""
    user_ok, user_resp = await verify_auth(page, token)
    if not user_ok:
        return False, {"user_context": user_resp, "feed": None}

    feed_ok, feed_resp = await verify_feed_auth(page, token)
    return feed_ok, {"user_context": user_resp, "feed": feed_resp}


async def get_working_token(
    page,
    cookies_sqlite: Path,
    hint_name: str | None = None,
) -> str | None:
    """Find a live feed token. Try hint first, then scan OAuth-shaped cookies."""
    if hint_name:
        hint_val = get_token(cookies_sqlite, hint_name)
        if hint_val:
            ok, _ = await verify_working_token(page, hint_val)
            if ok:
                log.info("Auth: using hinted token '%s'", hint_name)
                return hint_val
            log.warning(
                "Auth: hinted token '%s' lacks user/feed access, scanning...",
                hint_name,
            )

    candidates = extract_candidate_tokens(cookies_sqlite)
    for name, value in candidates.items():
        if name == hint_name:
            continue
        ok, _ = await verify_working_token(page, value)
        if ok:
            log.info("Auth: discovered working feed token '%s'", name)
            return value

    log.error("Auth: no token with feed access found among %d candidates", len(candidates))
    return None
