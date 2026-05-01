"""jobAuthDetails enrichment for filtered feed jobs."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

from .browser import gql_fetch
from .queries import DETAIL_ALIAS, DETAIL_OPERATION, FEED_DETAIL_QUERY

log = logging.getLogger(__name__)


def _job_id(feed_job: dict) -> str | None:
    return feed_job.get("ciphertext") or feed_job.get("id")


async def fetch_job_details(page, token: str, feed_job: dict) -> dict | None:
    jid = _job_id(feed_job)
    if not jid:
        log.warning("skip details: no ciphertext/id on feed_job recno=%s", feed_job.get("recno"))
        return None

    resp = await gql_fetch(
        page,
        token,
        FEED_DETAIL_QUERY,
        variables={
            "id": jid,
            "isFreelancerOrAgency": True,
            "isLoggedIn": True,
        },
        operation_name=DETAIL_OPERATION,
        alias=DETAIL_ALIAS,
    )
    if resp.get("errors"):
        log.warning(
            "details errors id=%s: %s", jid, resp["errors"][0].get("message", "?")
        )
        return None
    data = (resp.get("data") or {}).get("jobAuthDetails")
    return data


async def enrich_jobs(
    page,
    token: str,
    jobs: list[dict],
    stagger_delay: float = 2.0,
) -> list[dict[str, Any]]:
    """Run fetch_job_details per job. Returns list of {feed, details} dicts."""
    out: list[dict[str, Any]] = []
    for i, job in enumerate(jobs):
        details = await fetch_job_details(page, token, job)
        out.append({"feed": job, "details": details})
        if i + 1 < len(jobs):
            await asyncio.sleep(stagger_delay)
    log.info("enriched %d/%d jobs", sum(1 for x in out if x["details"]), len(jobs))
    return out
