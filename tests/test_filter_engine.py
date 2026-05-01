"""Tests for filter_engine — quality filters applied post-enrichment."""
from __future__ import annotations

import pytest
from src.filter_engine import (
    _should_skip,
    filter_jobs,
    FilterEngineStats,
    score_job,
    QualityScore,
)


def _make_job(
    *,
    is_payment_verified: bool = True,
    total_charges_amount: float = 100.0,
    total_hired: int = 0,
    total_applicants: int = 0,
    total_invited: int = 0,
    budget_amount: float = 50.0,
    pref_freelancer_location_mandatory: bool = False,
) -> dict:
    """Scaffold a minimal enriched job dict for testing."""
    return {
        "feed": {
            "prefFreelancerLocationMandatory": pref_freelancer_location_mandatory,
        },
        "details": {
            "buyer": {
                "enterprise": False,
                "isPaymentMethodVerified": is_payment_verified,
                "info": {
                    "stats": {
                        "totalCharges": {"amount": total_charges_amount},
                    },
                    "jobs": {"openCount": 2},
                },
            },
            "opening": {
                "job": {
                    "budget": {"amount": budget_amount, "currencyCode": "USD"},
                    "clientActivity": {
                        "totalHired": total_hired,
                        "totalApplicants": total_applicants,
                        "totalInvitedToInterview": total_invited,
                    },
                },
                "qualifications": {
                    "locationCheckRequired": False,
                },
            },
        },
    }


class TestShouldSkip:
    def test_passes_full_golden_job(self):
        job = _make_job(
            is_payment_verified=True,
            total_charges_amount=500.0,
            total_hired=0,
            total_applicants=0,
        )
        assert _should_skip(job) is None

    def test_skips_unverified_payment(self):
        job = _make_job(is_payment_verified=False)
        assert _should_skip(job) == "unverified_payment"

    def test_skips_location_mandatory(self):
        job = _make_job(pref_freelancer_location_mandatory=True)
        assert _should_skip(job) == "location_mandatory"

    def test_skips_low_hire_rate(self):
        # 10 applicants, 0 hires → hire rate 0% (< 10%)
        job = _make_job(total_hired=0, total_applicants=10)
        assert _should_skip(job) == "low_hire_rate"

    def test_skips_invites_sent(self):
        job = _make_job(total_invited=3, total_hired=0, total_applicants=0)
        assert _should_skip(job) == "invites_sent"

    def test_skips_already_hired(self):
        job = _make_job(total_hired=1, total_applicants=0)
        assert _should_skip(job) == "hires"

    def test_skips_interviewing(self):
        # applicants but no hires and no invites = actively reviewing
        job = _make_job(total_applicants=5, total_hired=0, total_invited=0)
        assert _should_skip(job) == "interviewing"

    def test_skips_budget_under_5(self):
        job = _make_job(budget_amount=3.0, total_applicants=0)
        assert _should_skip(job) == "budget_too_low"

    def test_passes_budget_exactly_5(self):
        job = _make_job(budget_amount=5.0, total_applicants=0)
        assert _should_skip(job) is None

    def test_passes_zero_budget_hourly_job(self):
        # Hourly jobs have 0 fixed budget — don't filter them out
        job = _make_job(budget_amount=0, total_applicants=0)
        assert _should_skip(job) is None

    def test_check_order_prefers_payment_verified(self):
        # Payment check fires before budget check
        job = _make_job(is_payment_verified=False, budget_amount=3.0)
        assert _should_skip(job) == "unverified_payment"


class TestFilterJobs:
    def test_stats_tracking(self):
        jobs = [
            _make_job(is_payment_verified=False),    # skip: unverified_payment
            _make_job(is_payment_verified=True, total_applicants=0),  # pass
            _make_job(budget_amount=2.0, total_applicants=0),  # skip: budget_too_low
        ]
        passed, all_jobs, stats = filter_jobs(jobs)
        assert stats.total == 3
        assert stats.passed == 1
        assert stats.skipped["unverified_payment"] == 1
        assert stats.skipped["budget_too_low"] == 1

    def test_empty_list(self):
        passed, all_jobs, stats = filter_jobs([])
        assert stats.total == 0
        assert stats.passed == 0


class TestScoreJob:
    def test_high_spender(self):
        job = _make_job(
            total_charges_amount=5000.0,
            total_hired=0,
            total_applicants=0,
        )
        qs = score_job(job)
        # 30 (spent) + 25 (verified) + 5 (open_jobs)
        assert qs.total == 60.0
        assert any("has_spent" in r for r in qs.reasons)

    def test_payment_verified_only(self):
        job = _make_job(
            is_payment_verified=True,
            total_charges_amount=0,
            total_hired=0,
            total_applicants=0,
        )
        qs = score_job(job)
        # 25 verified + 5 open_jobs
        assert qs.total == 30.0
        assert any("payment_verified" in r for r in qs.reasons)

    def test_high_hires(self):
        job = _make_job(
            is_payment_verified=True,
            total_charges_amount=0,
            total_hired=15,
            total_applicants=0,
        )
        qs = score_job(job)
        # 25 verified + 20 high_hires(15) + 5 open_jobs
        assert qs.total == 50.0

    def test_zero_signals(self):
        job = _make_job(
            is_payment_verified=False,
            total_charges_amount=0,
            total_hired=0,
            total_applicants=0,
        )
        # Overwrite info to have no open jobs
        job["details"]["buyer"]["info"]["jobs"] = {"openCount": 0}
        qs = score_job(job)
        assert qs.total == 0.0
