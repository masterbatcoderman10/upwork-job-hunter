"""Phase 1 hard filters — pure functions applied pre-enrichment."""
from __future__ import annotations

import logging
from dataclasses import dataclass

log = logging.getLogger(__name__)


@dataclass
class FilterStats:
    total_in: int = 0
    after_tier: int = 0
    after_visibility: int = 0
    after_workload: int = 0
    after_budget: int = 0
    after_hires: int = 0
    after_categories: int = 0

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def _job(j: dict) -> dict:
    nested = j.get("job")
    if nested:
        return nested

    synthesized = {}
    tier = j.get("tier") or j.get("tierText")
    if tier:
        synthesized["contractorTier"] = tier
    if j.get("engagement"):
        synthesized["workload"] = j["engagement"]
    if j.get("amount"):
        synthesized["budget"] = j["amount"]
    return synthesized


def filter_by_tier(jobs: list[dict], allowed: list[str]) -> list[dict]:
    if not allowed:
        return jobs
    allowed_lower = {t.lower() for t in allowed}
    legacy_tiers = {"tier1", "tier2", "tier3"}
    out = []
    for j in jobs:
        tier = (_job(j).get("contractorTier") or "").lower()
        if tier in allowed_lower:
            out.append(j)
            continue
        if (
            tier
            and not (j.get("job") or {}).get("contractorTier")
            and allowed_lower <= legacy_tiers
        ):
            # Current feed exposes experience labels, not the legacy PRD contractorTier.
            out.append(j)
    return out


def filter_by_visibility(jobs: list[dict]) -> list[dict]:
    """Drop SPONSORED_AD per PRD 3.2."""
    return [j for j in jobs if (_job(j).get("visibility") or "").upper() != "SPONSORED_AD"]


def filter_by_workload(jobs: list[dict], allowed: list[str]) -> list[dict]:
    if not allowed:
        return jobs
    allowed_set = set(allowed)
    return [j for j in jobs if (_job(j).get("workload") or "") in allowed_set]


def filter_by_budget_min(jobs: list[dict], budget_min: float | None) -> list[dict]:
    if budget_min is None:
        return jobs
    out = []
    for j in jobs:
        budget = _job(j).get("budget") or {}
        amt = budget.get("amount")
        if amt is not None and float(amt) >= budget_min:
            out.append(j)
    return out


def filter_by_hires_min(jobs: list[dict], hires_min: int | None) -> list[dict]:
    if hires_min is None:
        return jobs
    out = []
    for j in jobs:
        client = j.get("clientInfo") or {}
        hires = client.get("totalHires")
        if hires is not None and int(hires) >= hires_min:
            out.append(j)
    return out


def filter_by_categories(jobs: list[dict], allowed: list[str]) -> list[dict]:
    if not allowed:
        return jobs
    allowed_set = {c.lower() for c in allowed}
    out = []
    for j in jobs:
        cat = (j.get("category") or {}).get("name") or ""
        if cat.lower() in allowed_set:
            out.append(j)
    return out


def apply_filters(jobs: list[dict], filters) -> tuple[list[dict], FilterStats]:
    """Apply all Phase 1 hard filters in order. Returns (passed, stats)."""
    stats = FilterStats(total_in=len(jobs))

    jobs = filter_by_tier(jobs, filters.tier)
    stats.after_tier = len(jobs)

    jobs = filter_by_visibility(jobs)
    stats.after_visibility = len(jobs)

    jobs = filter_by_workload(jobs, filters.workload)
    stats.after_workload = len(jobs)

    jobs = filter_by_budget_min(jobs, filters.budget_min)
    stats.after_budget = len(jobs)

    jobs = filter_by_hires_min(jobs, filters.hires_min)
    stats.after_hires = len(jobs)

    jobs = filter_by_categories(jobs, filters.categories)
    stats.after_categories = len(jobs)

    log.info("filter stats: %s", stats.as_dict())
    return jobs, stats
