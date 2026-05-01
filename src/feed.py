"""mostRecentJobsFeed acquisition with paging."""
from __future__ import annotations

import logging
from typing import Any

from .browser import gql_fetch
from .queries import FEED_ALIAS, FEED_OPERATION, FEED_QUERY

log = logging.getLogger(__name__)

PAGE_LIMIT = 100


async def fetch_feed_page(
    page, token: str, offset: int, limit: int = PAGE_LIMIT
) -> dict[str, Any]:
    if offset:
        log.debug("feed offset=%d ignored; live schema currently supports limit only", offset)
    variables: dict[str, Any] = {"limit": limit}
    resp = await gql_fetch(
        page,
        token,
        FEED_QUERY,
        variables=variables,
        operation_name=FEED_OPERATION,
        alias=FEED_ALIAS,
    )
    if resp.get("errors"):
        log.error("feed errors @ offset=%d: %s", offset, resp["errors"])
    return resp


async def fetch_all_feed(
    page,
    token: str,
    max_pages: int,
    stagger_delay: float = 2.0,
) -> tuple[list[dict], dict]:
    """Return (results, paging_summary).

    paging_summary keys: total, returned, offset(=0), pages_fetched.
    """
    results: list[dict] = []
    paging_total = 0
    last_result_set_ts = None

    for i in range(1):
        offset = 0
        resp = await fetch_feed_page(page, token, offset, PAGE_LIMIT)
        data = (resp.get("data") or {}).get("mostRecentJobsFeed") or {}
        page_results = data.get("results") or []
        paging = data.get("paging") or {}

        page_total = int(paging.get("total") or 0)
        if page_total:
            paging_total = page_total
        last_result_set_ts = paging.get("resultSetTs") or last_result_set_ts

        log.info(
            "feed page %d: got=%d total=%d offset=%d",
            i + 1,
            len(page_results),
            paging_total,
            offset,
        )

        if not page_results:
            break
        results.extend(page_results)

        if max_pages > 1 and paging_total > len(results):
            log.info(
                "feed pagination skipped: live schema exposes no offset argument "
                "(returned=%d total=%d)",
                len(results),
                paging_total,
            )
        break

    summary = {
        "total": paging_total,
        "returned": len(results),
        "offset": 0,
        "pages_fetched": 1 if results or paging_total else 0,
        "result_set_ts": last_result_set_ts,
    }
    return results, summary
