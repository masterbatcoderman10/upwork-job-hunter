#!/usr/bin/env python3
"""Debug what's in camoufox sessionStorage vs real Firefox sessionStorage.

The extension works because it runs in the REAL Firefox. camoufox creates a
fresh browser context even when cookies are injected. We need to understand
what's different.
"""
import asyncio
import sqlite3
import shutil
import tempfile
import sys
from pathlib import Path

from camoufox import AsyncCamoufox

FIREFOX_PROFILE = Path("/Users/mali/Library/Application Support/Firefox/Profiles/6rd2ksu0.default-release")
COOKIES_SQLITE = FIREFOX_PROFILE / "cookies.sqlite"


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


async def main():
    cookies = extract_cookies(COOKIES_SQLITE)
    print(f"Cookies: {len(cookies)}")
    print(f"Cookie names: {[c['name'] for c in cookies if 'upwork' in c['domain']][:20]}")

    async with AsyncCamoufox(headless=False) as browser:
        ctx = await browser.new_context()
        await ctx.add_cookies(cookies)
        page = await ctx.new_page()

        print("\n=== Navigating to upwork.com ===")
        resp = await page.goto("https://www.upwork.com", wait_until="networkidle", timeout=30000)
        print(f"Final URL: {page.url}")
        print(f"Response status: {resp.status if resp else 'None'}")

        # Check all sessionStorage
        all_sess = await page.evaluate("() => JSON.stringify(Object.keys(sessionStorage).reduce((acc,k) => ({...acc,[k]: sessionStorage.getItem(k)}), {}))")
        import json
        sess = json.loads(all_sess)
        print(f"\nsessionStorage ({len(sess)} keys):")
        for k, v in sess.items():
            if 'token' in k.lower() or 'vt' in k.lower() or 'auth' in k.lower():
                print(f"  {k}: {v[:40]}...")

        print("\n=== Navigating to jobs page ===")
        resp2 = await page.goto("https://www.upwork.com/jobs", wait_until="networkidle", timeout=30000)
        print(f"Final URL: {page.url}")
        print(f"Response status: {resp2.status if resp2 else 'None'}")

        all_sess2 = await page.evaluate("() => JSON.stringify(Object.keys(sessionStorage).reduce((acc,k) => ({...acc,[k]: sessionStorage.getItem(k)}), {}))")
        sess2 = json.loads(all_sess2)
        print(f"\nsessionStorage ({len(sess2)} keys):")
        for k, v in sess2.items():
            print(f"  {k}: {v[:60]}...")

        print("\n=== Navigating to a real job page ===")
        resp3 = await page.goto("https://www.upwork.com/jobs/~022047961680505338458",
                                 wait_until="networkidle", timeout=30000)
        print(f"Final URL: {page.url}")
        print(f"Response status: {resp3.status if resp3 else 'None'}")

        all_sess3 = await page.evaluate("() => JSON.stringify(Object.keys(sessionStorage).reduce((acc,k) => ({...acc,[k]: sessionStorage.getItem(k)}), {}))")
        sess3 = json.loads(all_sess3)
        print(f"\nsessionStorage ({len(sess3)} keys):")
        for k, v in sess3.items():
            print(f"  {k}: {v[:60]}...")

        # Try to get a token - check ALL keys that might be tokens
        all_vals = await page.evaluate("""() => {
            const vals = {};
            for (let k of Object.keys(sessionStorage)) {
                const v = sessionStorage.getItem(k);
                if (v && v.length > 20 && (k.includes('token') || k.includes('vt') || k.includes('auth') || k.includes('visitor'))) {
                    vals[k] = v;
                }
            }
            return JSON.stringify(vals);
        }""")
        print(f"\nPotential token keys: {all_vals}")

        # Try fetching the job detail with current cookies only
        print("\n=== Try plain cookies.fetch (no Authorization header) ===")
        test_url = "https://www.upwork.com/api/graphql/v1?alias=gql-query-get-auth-job-details"
        test_result = await page.evaluate(f"""async () => {{
            const r = await fetch('{test_url}', {{
                method: 'POST',
                headers: {{ "Content-Type": "application/json" }},
                body: JSON.stringify({{
                    query: '{{ jobAuthDetails(id: "~022047961680505338458") {{ opening {{ job {{ description }} }} }} }}',
                    variables: {{}}
                }})
            }});
            return {{ status: r.status, ok: r.ok }};
        }}""")
        print(f"Without auth: {test_result}")


if __name__ == "__main__":
    asyncio.run(main())
