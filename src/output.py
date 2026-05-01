"""JSON output writer with size rotation + retention."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger(__name__)


def _timestamp() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _next_suffix(base: Path) -> int:
    stem = base.stem
    parent = base.parent
    existing = list(parent.glob(f"{stem}.*.json"))
    if not existing:
        return 1
    nums = []
    for f in existing:
        try:
            nums.append(int(f.stem.split(".")[-1]))
        except ValueError:
            continue
    return (max(nums) if nums else 0) + 1


def write_poll_json(
    output_dir: str | Path,
    poll_data: dict,
    max_bytes: int = 10 * 1024 * 1024,
    keep_last: int = 10,
) -> Path:
    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    base = out_dir / f"poll_{_timestamp()}.json"
    target = base
    payload = json.dumps(poll_data, ensure_ascii=False, indent=2)
    if len(payload.encode("utf-8")) > max_bytes:
        suffix = _next_suffix(base)
        target = out_dir / f"{base.stem}.{suffix}.json"
        log.info("output exceeds %d bytes, writing rotated file %s", max_bytes, target.name)

    target.write_text(payload, encoding="utf-8")
    log.info("wrote %s (%d bytes)", target.name, target.stat().st_size)

    _prune(out_dir, keep_last)
    return target


def _prune(out_dir: Path, keep_last: int) -> None:
    files = sorted(
        out_dir.glob("poll_*.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for stale in files[keep_last:]:
        try:
            stale.unlink()
            log.info("pruned old output: %s", stale.name)
        except OSError as e:
            log.warning("could not prune %s: %s", stale.name, e)
