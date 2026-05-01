"""SQLite dedupe store — tracks seen jobs by (ciphertext, recno)."""
from __future__ import annotations

import json
import logging
import sqlite3
import time
from pathlib import Path

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS seen_jobs (
    ciphertext   TEXT NOT NULL,
    recno        TEXT NOT NULL,
    title        TEXT,
    published_on TEXT,
    fetched_at   TIMESTAMP,
    data_json    TEXT,
    PRIMARY KEY (ciphertext, recno)
);
"""


def init_db(db_path: str | Path) -> sqlite3.Connection:
    path = Path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    conn.commit()
    return conn


def _key(job: dict) -> tuple[str, str]:
    return (str(job.get("ciphertext") or ""), str(job.get("recno") or ""))


def is_new_job(conn: sqlite3.Connection, job: dict) -> bool:
    """True if (ciphertext, recno) unseen OR publishedOn differs (changed)."""
    ct, rn = _key(job)
    if not ct or not rn:
        return True
    pub = job.get("publishedOn")
    row = conn.execute(
        "SELECT published_on FROM seen_jobs WHERE ciphertext = ? AND recno = ?",
        (ct, rn),
    ).fetchone()
    if row is None:
        return True
    return (row["published_on"] or None) != (pub or None)


def mark_seen(conn: sqlite3.Connection, job: dict) -> None:
    ct, rn = _key(job)
    if not ct or not rn:
        return
    conn.execute(
        "INSERT OR REPLACE INTO seen_jobs "
        "(ciphertext, recno, title, published_on, fetched_at, data_json) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        (
            ct,
            rn,
            job.get("title"),
            job.get("publishedOn"),
            int(time.time()),
            json.dumps(job, ensure_ascii=False),
        ),
    )


def get_new_jobs(conn: sqlite3.Connection, jobs: list[dict]) -> list[dict]:
    new = [j for j in jobs if is_new_job(conn, j)]
    log.info("dedupe: %d new of %d incoming", len(new), len(jobs))
    return new


def mark_all_seen(conn: sqlite3.Connection, jobs: list[dict]) -> None:
    for j in jobs:
        mark_seen(conn, j)
    conn.commit()
