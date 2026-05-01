"""
Quality Filter Engine for Upwork jobs (post-enrichment).

Applies buyer-quality filters to enriched jobs and optionally updates
the dedupe state so filtered jobs are marked as "seen" — preventing
duplicate offers from appearing in future --filter runs.

Usage:
    python -m src.filter_engine --filter [--config ./config.yaml] [--input DIR]
    python -m src.filter_engine --filter --input ./output

With --filter:
  - Reads all jobs from the input JSON files
  - Applies quality filters
  - Writes filtered jobs to output/filtered_YYYYMMDD_HHMMSS.json
  - Marks all input jobs as "seen" in jobs.db so they won't be re-offered
  - Prints summary table

Without --filter:
  - Dry-run: shows filter stats without writing output or updating state
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

# Support both `python -m src.filter_engine` and direct execution.
if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from src.config import load_config
    from src.dedupe import init_db, mark_all_seen
else:
    from .config import load_config
    from .dedupe import init_db, mark_all_seen


log = logging.getLogger("filter_engine")


# ---------------------------------------------------------------------------
# Quality scoring helpers
# ---------------------------------------------------------------------------

@dataclass
class QualityScore:
    total: float = 0.0
    reasons: list[str] = field(default_factory=list)

    def add(self, pts: float, reason: str):
        self.total += pts
        self.reasons.append(reason)


def score_job(job: dict) -> QualityScore:
    """Return a quality score for a job based on buyer signals."""
    qs = QualityScore()
    details = job.get("details") or {}
    buyer = details.get("buyer") or {}
    opening = details.get("opening") or {}
    job_data = opening.get("job") or {}
    client_activity = job_data.get("clientActivity") or {}
    buyer_info = buyer.get("info") or {}

    # --- Positive signals ---
    # Has spent money (totalCharges > 0)
    stats = buyer_info.get("stats") or {}
    total_charges = stats.get("totalCharges") or {}
    amt = total_charges.get("amount", 0) or 0
    if amt > 0:
        qs.add(30.0, f"has_spent(${amt})")

    # Payment verified
    if buyer.get("isPaymentMethodVerified"):
        qs.add(25.0, "payment_verified")

    # Total hires (from clientActivity)
    total_hired = client_activity.get("totalHired") or 0
    if total_hired >= 10:
        qs.add(20.0, f"high_hires({total_hired})")
    elif total_hired >= 3:
        qs.add(10.0, f"decent_hires({total_hired})")

    # Open jobs (active engagement)
    jobs_data = buyer_info.get("jobs") or {}
    open_count = jobs_data.get("openCount") or 0
    if open_count > 0:
        qs.add(5.0, f"open_jobs({open_count})")

    return qs


# ---------------------------------------------------------------------------
# Hard filters (skip immediately)
# ---------------------------------------------------------------------------

SKIP_REASONS = {
    "unverified_payment": "buyer.payment_not_verified",
    "location_mandatory": "location_requirement_mandatory",
    "low_hire_rate": "low_hire_rate",
    "invites_sent": "invites_sent",
    "hires": "already_hired",
    "interviewing": "interviewing",
    "budget_too_low": "budget_under_5",
}


def _should_skip(job: dict) -> str | None:
    """
    Returns a skip reason string if the job should be skipped, else None.
    Check order matters — cheapest checks first.
    """
    details = job.get("details") or {}
    buyer = details.get("buyer") or {}
    opening = details.get("opening") or {}
    job_data = opening.get("job") or {}
    qualifications = opening.get("qualifications") or {}
    client_activity = job_data.get("clientActivity") or {}

    # 1. Unverified payment (skip if NOT verified)
    if not buyer.get("isPaymentMethodVerified"):
        return "unverified_payment"

    # 2. Location requirements (skip if location is mandatory per feed)
    feed = job.get("feed") or {}
    if feed.get("prefFreelancerLocationMandatory"):
        return "location_mandatory"

    # 3. Low hire rate — skip if totalHired > 0 AND totalApplicants > 5 AND hire rate < 10%
    total_applicants = client_activity.get("totalApplicants") or 0
    total_hired = client_activity.get("totalHired") or 0
    if total_applicants > 5 and total_hired < 1:
        return "low_hire_rate"

    # 4. Invites sent (totalInvitedToInterview > 0)
    total_invited = client_activity.get("totalInvitedToInterview") or 0
    if total_invited > 0:
        return "invites_sent"

    # 5. Hires (totalHired > 0 — already filled)
    if total_hired > 0:
        return "hires"

    # 6. Interviewing (totalApplicants > 0 and not low hire rate — means they're reviewing)
    if total_applicants > 0 and total_hired == 0 and total_invited == 0:
        return "interviewing"

    # 7. Budget < $5 (fixed budget)
    budget = job_data.get("budget") or {}
    budget_amount = budget.get("amount") or 0
    if budget_amount > 0 and budget_amount < 5:
        return "budget_too_low"

    return None


# ---------------------------------------------------------------------------
# Core filter logic
# ---------------------------------------------------------------------------

@dataclass
class FilterEngineStats:
    total: int = 0
    skipped: dict[str, int] = field(default_factory=dict)
    passed: int = 0

    def record_skip(self, reason: str):
        self.skipped[reason] = self.skipped.get(reason, 0) + 1

    def as_dict(self) -> dict:
        return {
            "total": self.total,
            "skipped": dict(self.skipped),
            "passed": self.passed,
        }


def filter_jobs(jobs: list[dict]) -> tuple[list[dict], list[dict], FilterEngineStats]:
    """
    Apply quality filters to enriched jobs.

    Returns:
        (passed_jobs, all_input_jobs, stats)
        - passed_jobs: jobs that passed all filters (for output)
        - all_input_jobs: every input job (for state update)
        - stats: filter statistics
    """
    stats = FilterEngineStats(total=len(jobs))
    passed = []

    for job in jobs:
        reason = _should_skip(job)
        if reason:
            stats.record_skip(reason)
        else:
            passed.append(job)

    stats.passed = len(passed)
    return passed, jobs, stats


# ---------------------------------------------------------------------------
# JSON reading
# ---------------------------------------------------------------------------

def load_jobs_from_dir(input_dir: Path) -> list[dict]:
    """Load all jobs from poll JSON files in a directory."""
    jobs = []
    json_files = sorted(input_dir.glob("poll_*.json"))
    for f in json_files:
        try:
            data = json.load(open(f))
            jobs.extend(data.get("jobs") or [])
        except (json.JSONDecodeError, OSError) as e:
            log.warning("failed to read %s: %s", f.name, e)
    return jobs


def load_jobs_from_files(file_paths: list[Path]) -> list[dict]:
    """Load all jobs from explicit list of JSON files."""
    jobs = []
    for f in file_paths:
        try:
            data = json.load(open(f))
            jobs.extend(data.get("jobs") or [])
        except (json.JSONDecodeError, OSError) as e:
            log.warning("failed to read %s: %s", f.name, e)
    return jobs


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------

def write_filtered_output(output_dir: Path, jobs: list[dict], stats: FilterEngineStats) -> Path:
    """Write filtered jobs to a timestamped JSON file."""
    output_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    out_path = output_dir / f"filtered_{ts}.json"

    # Score each passing job
    scored = []
    for j in jobs:
        qs = score_job(j)
        scored.append({"job": j, "quality_score": qs.total, "quality_reasons": qs.reasons})

    # Sort by quality score descending
    scored.sort(key=lambda x: x["quality_score"], reverse=True)

    payload = {
        "filter_timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "filter_stats": stats.as_dict(),
        "jobs": [{"job": item["job"], "quality_score": item["quality_score"], "quality_reasons": item["quality_reasons"]} for item in scored],
    }

    with open(out_path, "w") as f:
        json.dump(payload, f, indent=2, default=str)

    return out_path


def print_summary(stats: FilterEngineStats, passed: list[dict], output_path: Path | None, dry_run: bool):
    """Print a human-readable summary to stdout."""
    action = "DRY RUN" if dry_run else "WROTE"
    print(f"\n{'='*60}")
    print(f"  FILTER ENGINE — {'DRY RUN' if dry_run else 'LIVE'}")
    print(f"{'='*60}")
    print(f"  Total jobs examined : {stats.total}")
    print(f"  Passed filters     : {stats.passed}")
    print()

    if stats.skipped:
        print("  Skip breakdown:")
        for reason, count in sorted(stats.skipped.items(), key=lambda x: -x[1]):
            label = SKIP_REASONS.get(reason, reason)
            print(f"    {label:<35} {count:>4}")
    print()

    if passed and not dry_run:
        print(f"  {action}: {output_path}")
        print(f"  Passed jobs (sorted by quality score):")
        for item in passed[:10]:
            j = item["job"]
            feed = j.get("feed") or {}
            title = feed.get("title", "unknown")[:40]
            qs = item["quality_score"]
            reasons = ", ".join(item["quality_reasons"][:3]) or "no signals"
            print(f"    [{qs:>5.1f}] {title:<40} {reasons}")
        if len(passed) > 10:
            print(f"    ... and {len(passed) - 10} more")
    print(f"{'='*60}\n")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _parse_args() -> argparse.Namespace:
    ap = argparse.ArgumentParser(
        description="Upwork Quality Filter Engine — post-enrichment filtering with state update"
    )
    ap.add_argument(
        "--filter",
        action="store_true",
        help="Run filters and update dedupe state (without this flag: dry-run only)",
    )
    ap.add_argument(
        "--config",
        default="./config.yaml",
        help="Path to config.yaml (default: ./config.yaml)",
    )
    ap.add_argument(
        "--input",
        dest="input_dir",
        default=None,
        help="Directory containing poll JSON files (default: output_dir from config)",
    )
    return ap.parse_args()


def main() -> int:
    args = _parse_args()
    cfg = load_config(args.config)

    input_dir = Path(args.input_dir) if args.input_dir else Path(cfg.output_dir)
    output_dir = input_dir  # write filtered output next to inputs

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
    )

    log.info("Loading jobs from %s", input_dir)
    jobs = load_jobs_from_dir(input_dir)
    log.info("Loaded %d jobs", len(jobs))

    if not jobs:
        print("No jobs found in input directory.")
        return 0

    passed, all_jobs, stats = filter_jobs(jobs)

    # Score passed jobs for output
    scored = []
    for j in passed:
        qs = score_job(j)
        scored.append({"job": j, "quality_score": qs.total, "quality_reasons": qs.reasons})
    scored.sort(key=lambda x: x["quality_score"], reverse=True)

    output_path = None
    if args.filter:
        output_path = write_filtered_output(output_dir, passed, stats)
        log.info("Wrote filtered output to %s", output_path)

        # Update dedupe state: mark ALL input jobs as seen so they don't come back
        conn = init_db(cfg.db_path)
        mark_all_seen(conn, all_jobs)
        conn.close()
        log.info("Updated dedupe state for %d jobs", len(all_jobs))
    else:
        log.info("Dry run — no output written, no state updated")

    print_summary(stats, scored, output_path, dry_run=not args.filter)
    return 0


if __name__ == "__main__":
    sys.exit(main())
