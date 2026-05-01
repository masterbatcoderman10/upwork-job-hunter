"""YAML config loader with validation and defaults."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass
class FiltersConfig:
    tier: list[str] = field(default_factory=lambda: ["tier1", "tier2"])
    workload: list[str] = field(default_factory=list)
    budget_min: float | None = None
    hires_min: int | None = None
    categories: list[str] = field(default_factory=list)


@dataclass
class AuthConfig:
    verify_retries: int = 3
    verify_backoff_seconds: float = 5.0


@dataclass
class Config:
    interval_minutes: int = 15
    max_pages_per_cycle: int = 5
    headless: bool = True
    stagger_delay_seconds: float = 2.0

    firefox_profile: str = "6rd2ksu0.default-release"
    token_cookie_name: str = "50d34a0esb"

    output_dir: str = "./output"
    output_max_bytes: int = 10 * 1024 * 1024
    output_keep_last: int = 10

    db_path: str = "./jobs.db"

    filters: FiltersConfig = field(default_factory=FiltersConfig)
    auth: AuthConfig = field(default_factory=AuthConfig)

    log_level: str = "INFO"

    # Hardcoded real user Firefox path — works regardless of what $HOME resolves to
    REAL_FIREFOX_BASE = Path("/Users/mali/Library/Application Support/Firefox/Profiles")

    @property
    def firefox_profile_path(self) -> Path:
        return self.REAL_FIREFOX_BASE / self.firefox_profile

    @property
    def cookies_sqlite_path(self) -> Path:
        return self.firefox_profile_path / "cookies.sqlite"


def _to_int_or_none(v: Any) -> int | None:
    if v is None:
        return None
    return int(v)


def _to_float_or_none(v: Any) -> float | None:
    if v is None:
        return None
    return float(v)


def load_config(path: str | Path = "./config.yaml") -> Config:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"Config file not found: {p}")

    with p.open("r") as f:
        raw: dict[str, Any] = yaml.safe_load(f) or {}

    filters_raw = raw.get("filters") or {}
    filters = FiltersConfig(
        tier=list(filters_raw.get("tier") or []),
        workload=list(filters_raw.get("workload") or []),
        budget_min=_to_float_or_none(filters_raw.get("budget_min")),
        hires_min=_to_int_or_none(filters_raw.get("hires_min")),
        categories=list(filters_raw.get("categories") or []),
    )

    auth_raw = raw.get("auth") or {}
    auth = AuthConfig(
        verify_retries=int(auth_raw.get("verify_retries", 3)),
        verify_backoff_seconds=float(auth_raw.get("verify_backoff_seconds", 5.0)),
    )

    cfg = Config(
        interval_minutes=int(raw.get("interval_minutes", 15)),
        max_pages_per_cycle=int(raw.get("max_pages_per_cycle", 5)),
        headless=bool(raw.get("headless", True)),
        stagger_delay_seconds=float(raw.get("stagger_delay_seconds", 2.0)),
        firefox_profile=str(raw.get("firefox_profile", "6rd2ksu0.default-release")),
        token_cookie_name=str(raw.get("token_cookie_name", "50d34a0esb")),
        output_dir=str(raw.get("output_dir", "./output")),
        output_max_bytes=int(raw.get("output_max_bytes", 10 * 1024 * 1024)),
        output_keep_last=int(raw.get("output_keep_last", 10)),
        db_path=str(raw.get("db_path", "./jobs.db")),
        filters=filters,
        auth=auth,
        log_level=str(raw.get("log_level", "INFO")),
    )

    if cfg.interval_minutes <= 0:
        raise ValueError("interval_minutes must be positive")
    if cfg.max_pages_per_cycle <= 0:
        raise ValueError("max_pages_per_cycle must be positive")

    return cfg
