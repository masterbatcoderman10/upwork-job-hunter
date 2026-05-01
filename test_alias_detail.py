#!/usr/bin/env python3
"""Test gql-query-get-auth-job-details vs gql-query-jobauthdetails — auth-first approach."""
import asyncio
import logging
import sqlite3
import shutil
import tempfile
from pathlib import Path

from camoufox import AsyncCamoufox

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
log = logging.getLogger(__name__)

FIREFOX_PROFILE = Path("/Users/mali/Library/Application Support/Firefox/Profiles/6rd2ksu0.default-release")
COOKIES_SQLITE = FIREFOX_PROFILE / "cookies.sqlite"
GRAPHQL_ENDPOINT = "https://www.upwork.com/api/graphql/v1"
DETAIL_ALIAS_NEW = "gql-query-get-auth-job-details"
DETAIL_ALIAS_OLD = "gql-query-jobauthdetails"
DETAIL_OPERATION = "JobAuthDetailsQuery"

FEED_DETAIL_QUERY = """
query JobAuthDetailsQuery($id: ID!) {
    jobAuthDetails(id: $id) {
        opening {
            job {
                description
                contractorTier
                workload
                budget { amount currencyCode }
                clientActivity {
                    lastBuyerActivity
                    totalApplicants
                    totalInvitedToInterview
                }
            }
            questions { question }
        }
        buyer {
            enterprise
            workHistory {
                status startDate endDate totalHours totalCharge
                feedback { comment score }
                feedbackToClient { comment score }
            }
        }
    }
}
"""

def extract_cookies(cookies_sqlite: Path):
    tmp = Path(tempfile.mkdtemp()) / "cookies.sqlite"
    shutil.copy2(cookies_sqlite, tmp)
    conn = sqlite3.connect(tmp)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT name, value, host, path, isSecure FROM moz_cookies "
            "WHERE host LIKE '%upwork%'"
        ).fetchall()
    finally:
        conn.close()
    return [{"name": r["name"], "value": r["value"], "domain": r["host"],
             "path": r["path"] or "/", "secure": bool(r["isSecure"])} for r in rows]

def get_token(cookies_sqlite: Path, name: str):
    tmp = Path(tempfile.mkdtemp()) / "cookies.sqlite"
    shutil.copy2(cookies_sqlite, tmp)
    conn = sqlite3.connect(tmp)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute("SELECT value FROM moz_cookies WHERE name = ?", (name,)).fetchone()
    finally:
        conn.close()
    return row["value"] if row else None

def extract_candidates(cookies_sqlite: Path):
    tmp = Path(tempfile.mkdtemp()) / "cookies.sqlite"
    shutil.copy2(cookies_sqlite, tmp)
    conn = sqlite3.connect(tmp)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            "SELECT name, value FROM moz_cookies "
            "WHERE host LIKE '%upwork%' AND LENGTH(value) > 20"
        ).fetchall()
    finally:
        conn.close()
    OAUTH_HINTS = ("token", "visitor", "auth", "sb", "asb", "vt")
    return {r["name"]: r["value"] for r in rows
            if any(h in r["name"].lower() for h in OAUTH_HINTS)}

async def gql_fetch(page, token: str, query: str,
                    variables: dict | None = None,
                    operation_name: str | None = None,
                    alias: str | None = None):
    url = GRAPHQL_ENDPOINT + (f"?alias={alias}" if alias else "")
    payload = {"token": token, "url": url, "query": query,
               "variables": variables or {}, "operation_name": operation_name}
    await page.evaluate("(d) => { window.__gql = d; }", payload)
    result = await page.evaluate(
        """async () => {
            const d = window.__gql;
            const body = { query: d.query, variables: d.variables };
            if (d.operation_name) body.operationName = d.operation_name;
            const r = await fetch(d.url, {
                method: "POST",
                headers: { "Authorization": "Bearer " + d.token, "Content-Type": "application/json" },
                body: JSON.stringify(body)
            });
            let json;
            try { json = await r.json(); } catch (e) { return { __http_status: r.status, __parse_error: String(e) }; }
            json.__http_status = r.status;
            return json;
        }"""
    )
    return result

async def verify_auth(page, token: str):
    AUTH_QUERY = "query { user { id rid nid } requestMetadata { sudo } }"
    resp = await gql_fetch(page, token, AUTH_QUERY, alias="user-context")
    if resp.get("errors"):
        return False
    user = (resp.get("data") or {}).get("user") or {}
    return bool(user.get("id"))

async def verify_feed(page, token: str):
    FEED_QUERY = """query MostRecentJobsFeedQuery($limit: Int) {
        mostRecentJobsFeed(limit: $limit) { results { id } paging { total } } }"""
    resp = await gql_fetch(page, token, FEED_QUERY,
                          variables={"limit": 1},
                          operation_name="MostRecentJobsFeedQuery",
                          alias="mostRecentJobsFeedQuery")
    if resp.get("errors"):
        return False
    feed = resp.get("data", {}).get("mostRecentJobsFeed", {})
    return bool(feed.get("paging", {}).get("total") or feed.get("results"))

async def get_working_token(page, cookies_sqlite: Path, hint_name: str | None = None):
    if hint_name:
        hint_val = get_token(cookies_sqlite, hint_name)
        if hint_val:
            log.info("Trying hinted token '%s': %s...", hint_name, hint_val[:20])
            if await verify_auth(page, hint_val) and await verify_feed(page, hint_val):
                log.info("Hinted token '%s' works!", hint_name)
                return hint_val
            log.warning("Hinted token '%s' auth OK but feed fails", hint_name)

    candidates = extract_candidates(cookies_sqlite)
    for name, value in candidates.items():
        if name == hint_name:
            continue
        log.info("Trying candidate '%s': %s...", name, value[:20])
        if await verify_auth(page, value) and await verify_feed(page, value):
            log.info("Found working token '%s'", name)
            return value
    log.error("No token with feed access found among %d candidates", len(candidates))
    return None

async def main():
    cookies = extract_cookies(COOKIES_SQLITE)
    log.info("Extracted %d cookies", len(cookies))

    job_id = "~022047961680505338458"

    async with AsyncCamoufox(headless=True) as browser:
        ctx = await browser.new_context()
        if cookies:
            await ctx.add_cookies(cookies)
        page = await ctx.new_page()

        await page.goto("https://www.upwork.com", wait_until="networkidle", timeout=30000)
        log.info("Page URL after nav: %s", page.url)

        token = await get_working_token(page, COOKIES_SQLITE, hint_name="50d34a0esb")
        if not token:
            log.error("No working token — cannot test")
            return
        log.info("Working token: %s...", token[:30])

        # Test both aliases
        for alias in [DETAIL_ALIAS_OLD, DETAIL_ALIAS_NEW]:
            log.info("\n=== alias=%s ===", alias)
            resp = await gql_fetch(page, token, FEED_DETAIL_QUERY,
                                  variables={"id": job_id},
                                  operation_name=DETAIL_OPERATION,
                                  alias=alias)
            log.info("  HTTP status: %s", resp.get("__http_status"))
            if resp.get("errors"):
                log.info("  GraphQL errors: %s", resp["errors"])
            if "data" in resp and resp["data"]:
                d = resp["data"].get("jobAuthDetails")
                if d:
                    job = d.get("opening", {}).get("job", {})
                    log.info("  SUCCESS! desc=%s", job.get("description", "")[:60])
                    log.info("  clientActivity=%s", job.get("clientActivity"))
                    log.info("  buyer.enterprise=%s", d.get("buyer", {}).get("enterprise"))
                else:
                    log.info("  data.jobAuthDetails is null: %s", resp["data"])
            else:
                log.info("  No data — full resp: %s", {k: v for k, v in resp.items() if k != "__http_status"})

if __name__ == "__main__":
    asyncio.run(main())
