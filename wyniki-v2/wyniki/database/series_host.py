"""The hostname a series owns, and the lookups that turn a host into that series.

Stored hosts are lower case, with no scheme, port, path, trailing dot or leading
www. An empty host means the series is not bound to a name. Lookup strips a
leading www. as well, so www.tour.example finds the series stored as tour.example.
The main site's own address is not a series host. A failed lookup raises; callers
must not treat that as "no series".
"""
from __future__ import annotations

import re
import sqlite3
from typing import Any

from .connection import db_conn

_LABEL = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$")


class InvalidHost(ValueError):
    """The value cannot be stored as a series host."""

    def __init__(self, value: Any, reason: str = "Invalid host"):
        super().__init__(value)
        self.reason = reason


class HostTaken(ValueError):
    """Another series already owns this host."""


def normalize_series_host(value: Any) -> str:
    """Lower case, no scheme, no port, no path, no trailing dot, no leading www. Empty stays empty."""
    text = str(value or "").strip().lower()
    if not text:
        return ""
    if "://" in text:
        text = text.split("://", 1)[1]
    text = text.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    if text.startswith("["):
        end = text.find("]")
        text = text[1:end] if end != -1 else text
    elif text.count(":") == 1:
        host, port = text.rsplit(":", 1)
        if port.isdigit():
            text = host
    host = text.rstrip(".")
    if host.startswith("www.") and len(host) > 4:
        host = host[4:]
    return host


def _main_site_host() -> str:
    """The host of the main site, from settings. Empty when that address is unset."""
    from ..config import settings

    return normalize_series_host(settings.mail_base_url)


def validate_series_host(value: Any) -> str:
    """The normalised host, or '' to clear. Raises InvalidHost when it is not a hostname."""
    host = normalize_series_host(value)
    if host == "":
        if str(value or "").strip() == "":
            return ""
        raise InvalidHost(value)
    if len(host) > 253 or " " in host or ":" in host or "." not in host:
        raise InvalidHost(host)
    labels = host.split(".")
    if not labels or any(not _LABEL.fullmatch(label) for label in labels):
        raise InvalidHost(host)
    main = _main_site_host()
    if main and host == main:
        raise InvalidHost(host, "Host is the main site")
    return host


def host_without_port(request_host: str) -> str:
    """Flask's request.host, lower case, without the port, a trailing dot or a leading www."""
    return normalize_series_host(request_host)


def series_id_for_host(host: str) -> int | None:
    """The series bound to this host, or None. A leading www. matches the bare name."""
    name = host_without_port(host)
    if not name:
        return None
    candidates = [name]
    if name.startswith("www.") and len(name) > 4:
        candidates.append(name[4:])
    with db_conn() as conn:
        for candidate in candidates:
            row = conn.execute(
                "SELECT id FROM series WHERE host = ? AND host <> ''",
                (candidate,),
            ).fetchone()
            if row:
                return int(row[0])
    return None


def ensure_host_free(series_id: int, value: Any) -> str:
    """The normalised host, or '' to clear. Raises InvalidHost or HostTaken. Writes nothing."""
    host = validate_series_host(value)
    if host:
        with db_conn() as conn:
            taken = conn.execute(
                "SELECT id FROM series WHERE host = ? AND id <> ?",
                (host, int(series_id)),
            ).fetchone()
            if taken:
                raise HostTaken(host)
    return host


def set_series_host(series_id: int, value: Any) -> str:
    """Store the host of one series. '' clears it. Raises InvalidHost or HostTaken."""
    host = ensure_host_free(series_id, value)
    with db_conn() as conn:
        try:
            cursor = conn.execute("UPDATE series SET host = ? WHERE id = ?", (host, int(series_id)))
            conn.commit()
        except sqlite3.IntegrityError as exc:
            conn.rollback()
            raise HostTaken(host) from exc
        if cursor.rowcount == 0:
            raise LookupError(series_id)
    return host


def tournament_ids_of_series(series_id: int) -> set[int]:
    with db_conn() as conn:
        rows = conn.execute(
            "SELECT tournament_id FROM series_tournaments WHERE series_id = ?",
            (int(series_id),),
        ).fetchall()
    return {int(row[0]) for row in rows}


def court_ids_of_series(series_id: int) -> set[str]:
    """Courts whose tournament belongs to this series. A court with no tournament is left out."""
    with db_conn() as conn:
        rows = conn.execute(
            """
            SELECT c.kort_id
            FROM courts c
            JOIN series_tournaments st ON st.tournament_id = c.tournament_id
            WHERE st.series_id = ?
            """,
            (int(series_id),),
        ).fetchall()
    return {str(row[0]) for row in rows}
