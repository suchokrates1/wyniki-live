"""Which series the current public request is for, from the Host header alone.

The lookup uses Flask's request.host without the port. X-Forwarded-Host is not
read. No matching series means no scope, which is the unscoped public site. A
failed lookup is left to raise: falling back to every tournament would leak.
"""
from __future__ import annotations

import time

from flask import request

from ..database.series import tournament_in_series
from ..database.series_host import court_ids_of_series, host_without_port, series_id_for_host

COURT_CACHE_SECONDS = 3.0


def current_series_id() -> int | None:
    """The series of this request's host, or None when the host is not a series host."""
    return series_id_for_host(host_without_port(request.host))


def tournament_on_this_host(tournament_id: int) -> bool:
    """True when this host has no series, or the tournament belongs to that series."""
    series_id = current_series_id()
    if series_id is None:
        return True
    return tournament_in_series(int(tournament_id), [series_id])


def series_on_this_host(series: list[dict]) -> list[dict]:
    """On a series host, keep only that series. Any other host leaves the list as it is."""
    series_id = current_series_id()
    if series_id is None:
        return series
    return [item for item in series if int(item.get("id") or 0) == int(series_id)]


class SeriesCourtGate:
    """Courts of one series, refreshed every few seconds so a live stream can see attachments."""

    def __init__(self, series_id: int | None, ttl: float = COURT_CACHE_SECONDS):
        self.series_id = series_id
        self.ttl = ttl
        self._ids: set[str] | None = None
        self._loaded_at = 0.0

    def allows(self, court_id: str) -> bool:
        if self.series_id is None:
            return True
        now = time.monotonic()
        if self._ids is None or now - self._loaded_at >= self.ttl:
            self._ids = court_ids_of_series(self.series_id)
            self._loaded_at = now
        return str(court_id) in self._ids
