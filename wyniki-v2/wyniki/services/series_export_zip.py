"""CSV, JSON, README and the ZIP a series download is made of. Nothing is stored."""
from __future__ import annotations

import csv
import io
import json
import zipfile
from datetime import UTC, datetime
from typing import Any

FORMULA_START = ("=", "+", "-", "@", "\t", "\r")

TOURNAMENT_CSV = (
    "tournament_id", "name", "start_date", "end_date", "city", "country", "tier", "categories", "is_public",
)
PLAYER_CSV = (
    "tournament_id", "entry_id", "global_player_id", "first_name", "last_name", "country",
    "gender", "category", "team_id", "partner_entry_id",
)
MATCH_CSV = (
    "tournament_id", "match_id", "category", "phase", "round", "group",
    "side_a_entry_id", "side_a_team_id", "side_a_name",
    "side_b_entry_id", "side_b_team_id", "side_b_name", "sets",
    "winner_side", "winner_name", "ended", "court", "started_at", "ended_at", "status",
)
PLACING_CSV = ("tournament_id", "category", "place", "entry_id", "team_id", "name")

README = """Series export (format_version 1)

This ZIP is built when you ask for it. The server does not keep a copy.

series.json
  The same data as the CSV files, nested per tournament. Text is stored as typed.
  exported_at is UTC. format_version is 1.

tournaments.csv
  tournament_id, name, start_date, end_date, city, country, tier in this series,
  categories (joined with "; "), is_public (1 when the tournament is on the public site).
  Hidden, unlisted and simulation tournaments attached to the series are included.

players.csv
  One row per tournament entry: tournament_id, entry_id, global_player_id, first_name,
  last_name, country, gender, category. A doubles pair fills team_id and
  partner_entry_id so both member entry ids are on the row. A restricted country is empty.
  Names stay.

matches.csv
  tournament_id, match_id, category, phase, round, group,
  side_a_entry_id or side_a_team_id, side_a_name, side_b_entry_id or side_b_team_id,
  side_b_name, sets (the public score, including tie-breaks), winner_side (a, b, or
  empty), winner_name, ended (normal, walkover, retirement, bye, and the other words
  the scoring code uses), court, started_at and ended_at in UTC, status. Join a side
  to players.csv by entry_id, or to the pair by team_id. A match played on court and a
  result typed in the office are the same match row. A bye with no match row is listed
  once. An office result with no court leaves court empty. An abandoned start with no
  winner is left out.

placings.csv
  tournament_id, category (the tournament category label, not the player's class),
  place (a number, or a band such as W, F, SF on a tournament whose results were
  entered as bands), entry_id or team_id, name. A person who played singles and
  doubles has a singles row; the pair has its own row.

Left out, on purpose
  Birth date and age, photos, e-mails, phones, accounts, court PINs, umpire names and
  devices, IP or client data, push subscriptions, activity logs, internal notes,
  classification history and reviews.

CSV files are UTF-8 with a BOM, comma-separated, CRLF, English snake_case headers.
A text cell that starts with = + - @ tab or CR is prefixed with an apostrophe so a
spreadsheet does not treat it as a formula. series.json keeps the raw text.
"""


def csv_cell(value: Any) -> str:
    text = "" if value is None else str(value)
    if text[:1] in FORMULA_START:
        return "'" + text
    return text


def _csv_bytes(columns: tuple[str, ...], rows: list[dict[str, Any]]) -> bytes:
    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\r\n")
    writer.writerow(columns)
    for row in rows:
        writer.writerow([csv_cell(row.get(column, "")) for column in columns])
    return ("\ufeff" + buffer.getvalue()).encode("utf-8")


def _flat(payload: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    tournaments, players, matches, placings = [], [], [], []
    for tournament in payload["tournaments"]:
        tournaments.append({
            "tournament_id": tournament["id"],
            "name": tournament["name"],
            "start_date": tournament["start_date"],
            "end_date": tournament["end_date"],
            "city": tournament["city"],
            "country": tournament["country"],
            "tier": tournament["tier"],
            "categories": "; ".join(tournament["categories"]),
            "is_public": 1 if tournament["is_public"] else 0,
        })
        players.extend(tournament["players"])
        for match in tournament["matches"]:
            matches.append({**match, "sets": match.get("sets_text") or ""})
        placings.extend(tournament["placings"])
    return {"tournaments": tournaments, "players": players, "matches": matches, "placings": placings}


def zip_bytes(payload: dict[str, Any]) -> bytes:
    public = {key: payload[key] for key in ("format_version", "exported_at", "series", "tournaments")}
    flat = _flat(payload)
    raw = io.BytesIO()
    with zipfile.ZipFile(raw, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("series.json", json.dumps(public, ensure_ascii=False, indent=2) + "\n")
        archive.writestr("tournaments.csv", _csv_bytes(TOURNAMENT_CSV, flat["tournaments"]))
        archive.writestr("players.csv", _csv_bytes(PLAYER_CSV, flat["players"]))
        archive.writestr("matches.csv", _csv_bytes(MATCH_CSV, flat["matches"]))
        archive.writestr("placings.csv", _csv_bytes(PLACING_CSV, flat["placings"]))
        archive.writestr("README.txt", README)
    return raw.getvalue()


def download_name(slug: str, when: datetime | None = None) -> str:
    day = (when or datetime.now(UTC)).strftime("%Y-%m-%d")
    safe = "".join(ch if ch.isalnum() or ch in "-_" else "-" for ch in (slug or "series"))
    return f"{safe}-export-{day}.zip"
