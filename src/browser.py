"""camoufox browser session management + in-page GraphQL fetch.

Why in-browser fetch: raw HTTP replay hits Cloudflare 403.
The `page.evaluate(fetch(...))` pattern, with cookies injected from Firefox's
live cookies.sqlite, is the only confirmed working path (see PRD 6.2).
"""
from __future__ import annotations

import logging
import subprocess
from contextlib import asynccontextmanager
from typing import Any

from .queries import GRAPHQL_ENDPOINT

log = logging.getLogger(__name__)


def ensure_firefox_running(profile_hint: str | None = None) -> bool:
    """Warn if Firefox isn't running with the expected profile. Non-fatal."""
    try:
        out = subprocess.run(
            ["pgrep", "-f", "firefox"], capture_output=True, text=True, timeout=5
        )
        running = bool(out.stdout.strip())
    except Exception as e:
        log.warning("Could not check Firefox status: %s", e)
        return False

    if not running:
        log.warning("Firefox does not appear to be running — cookies may be stale")
        return False

    if profile_hint:
        try:
            out = subprocess.run(
                ["lsof", "-c", "firefox"], capture_output=True, text=True, timeout=5
            )
            if profile_hint not in out.stdout:
                log.warning(
                    "Firefox running but profile '%s' not detected via lsof",
                    profile_hint,
                )
        except Exception:
            pass
    return running


@asynccontextmanager
async def browser_session(cookies: list[dict], headless: bool = True):
    """Launch camoufox, inject cookies, navigate to upwork.com, yield the page.

    Yields:
        (browser, ctx, page) — use `page` for `page.evaluate(...)` fetch calls.
    """
    from camoufox import AsyncCamoufox  # lazy: unit tests don't need camoufox
    async with AsyncCamoufox(headless=headless) as browser:
        ctx = await browser.new_context()
        if cookies:
            await ctx.add_cookies(cookies)
        page = await ctx.new_page()
        await page.goto("https://www.upwork.com", wait_until="networkidle", timeout=30000)
        try:
            yield browser, ctx, page
        finally:
            try:
                await ctx.close()
            except Exception:
                pass


async def gql_fetch(
    page,
    token: str,
    query: str,
    variables: dict | None = None,
    operation_name: str | None = None,
    alias: str | None = None,
) -> dict[str, Any]:
    """Execute a GraphQL query from inside the authenticated page context."""
    url = GRAPHQL_ENDPOINT + (f"?alias={alias}" if alias else "")
    payload = {
        "token": token,
        "url": url,
        "query": query,
        "variables": variables or {},
        "operation_name": operation_name,
    }

    await page.evaluate("(d) => { window.__gql = d; }", payload)

    result = await page.evaluate(
        """async () => {
            const d = window.__gql;
            const body = { query: d.query, variables: d.variables };
            if (d.operation_name) body.operationName = d.operation_name;
            const r = await fetch(d.url, {
                method: "POST",
                headers: {
                    "Authorization": "Bearer " + d.token,
                    "Content-Type": "application/json"
                },
                body: JSON.stringify(body)
            });
            let json;
            try { json = await r.json(); }
            catch (e) { return { __http_status: r.status, __parse_error: String(e) }; }
            json.__http_status = r.status;
            return json;
        }"""
    )
    return result
