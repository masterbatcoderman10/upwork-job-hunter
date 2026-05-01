"""Phase 2 WebSocket bridge — no-op stub in Phase 1.

Phase 2 contract (for reference, NOT implemented here):
  - Firefox extension connects to ws://localhost:9001
  - Extension → Python:  {type: "job_page_data", url: "...", html: "..."}
  - Python → Extension:  {type: "next_url", url: "..."}

The extension captures SSR-only fields (client star rating, hire rate, open
jobs, lifetime spend, member-since, etc.) by reading the rendered job page
DOM — these fields are NOT available via confirmed GraphQL (see PRD 2.6).

Phase 1 hooks inside monitor.py:
  - after feed fetch:         send URLs of filtered jobs to extension
  - after extension response: merge SSR payload into per-job details before
                              write_poll_json
"""
from __future__ import annotations

import logging

log = logging.getLogger(__name__)


class WSBridge:
    def __init__(self, host: str = "localhost", port: int = 9001):
        self.host = host
        self.port = port
        self._started = False

    async def start(self) -> None:
        log.debug("WSBridge.start (Phase 1 no-op) %s:%d", self.host, self.port)
        self._started = True

    async def stop(self) -> None:
        log.debug("WSBridge.stop (Phase 1 no-op)")
        self._started = False

    async def send(self, message: dict) -> None:
        log.debug("WSBridge.send (no-op): %s", message.get("type"))

    async def receive(self) -> dict | None:
        return None

    @property
    def connected(self) -> bool:
        return False
