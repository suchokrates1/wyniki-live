"""Email reporting for completed matches and tournaments."""
from __future__ import annotations

import json
import smtplib
from datetime import datetime, UTC
from email.message import EmailMessage
from email.utils import formataddr
from html import escape
from typing import Any
from collections.abc import Iterable

from ..config import logger
from .phase_codes import GROUP_PHASE
from ..database import (
    fetch_app_settings,
    fetch_court_history,
    fetch_tournament,
    get_full_bracket,
    mark_tournament_summary_sent,
    upsert_app_settings,
)

SMTP_SETTING_KEYS = [
    "smtp_host",
    "smtp_port",
    "smtp_username",
    "smtp_password",
    "smtp_use_tls",
    "smtp_from_email",
    "smtp_from_name",
]


def get_email_settings() -> dict[str, Any]:
    """SMTP settings with normalized defaults, the password readable: for sending only.
    A password stored before encryption is sealed here, the first time it is read."""
    from .secret_box import is_sealed, open_sealed, seal

    raw = fetch_app_settings(SMTP_SETTING_KEYS)
    if raw.get("smtp_password") and not is_sealed(raw["smtp_password"]):
        upsert_app_settings({"smtp_password": seal(raw["smtp_password"])})
    raw["smtp_password"] = open_sealed(raw.get("smtp_password"))
    return {
        "smtp_host": (raw.get("smtp_host") or "").strip(),
        "smtp_port": int(raw.get("smtp_port") or 587),
        "smtp_username": (raw.get("smtp_username") or "").strip(),
        "smtp_password": raw.get("smtp_password") or "",
        "smtp_use_tls": str(raw.get("smtp_use_tls") or "true").lower() in {"1", "true", "yes", "on"},
        "smtp_from_email": (raw.get("smtp_from_email") or "").strip(),
        "smtp_from_name": (raw.get("smtp_from_name") or "Wyniki Live").strip() or "Wyniki Live",
    }


def public_email_settings() -> dict[str, Any]:
    """What the admin's form gets: everything but the password, and whether one is set."""
    config = get_email_settings()
    password = config.pop("smtp_password")
    return {**config, "smtp_password": "", "smtp_password_set": bool(password)}


def save_email_settings(settings_dict: dict[str, Any]) -> None:
    """Persist SMTP settings. The password is stored encrypted; an empty one keeps the stored
    password (the form never holds it), smtp_password_clear takes it away."""
    from .secret_box import seal

    password = settings_dict.get("smtp_password") or ""
    payload = {
        "smtp_host": (settings_dict.get("smtp_host") or "").strip(),
        "smtp_port": str(settings_dict.get("smtp_port") or "587").strip(),
        "smtp_username": (settings_dict.get("smtp_username") or "").strip(),
        "smtp_use_tls": "true" if settings_dict.get("smtp_use_tls", True) else "false",
        "smtp_from_email": (settings_dict.get("smtp_from_email") or "").strip(),
        "smtp_from_name": (settings_dict.get("smtp_from_name") or "Wyniki Live").strip(),
    }
    if password:
        payload["smtp_password"] = seal(password)
    elif settings_dict.get("smtp_password_clear"):
        payload["smtp_password"] = ""
    upsert_app_settings(payload)


def _smtp_ready(config: dict[str, Any]) -> bool:
    return bool(config.get("smtp_host") and config.get("smtp_from_email"))


def _send_email(
    subject: str,
    html_body: str,
    recipients: Iterable[str],
    *,
    from_name: str | None = None,
    from_email: str | None = None,
    reply_to: str | None = None,
) -> bool:
    """Send one HTML mail; the sender defaults to the SMTP settings, a caller may name its own."""
    config = get_email_settings()
    recipient_list = [address.strip() for address in recipients if address and address.strip()]

    if not recipient_list:
        return False
    if not _smtp_ready(config):
        logger.warning("smtp_not_configured", subject=subject)
        return False

    message = EmailMessage()
    from_name = from_name or config["smtp_from_name"]
    from_email = from_email or config["smtp_from_email"]
    message["Subject"] = subject
    # quoted: a name with a dot ("blindtennis.app") is not a valid bare display name, and Gmail
    # would show the bare address ("noreply") instead
    message["From"] = formataddr((from_name, from_email))
    message["To"] = ", ".join(recipient_list)
    if reply_to:
        message["Reply-To"] = reply_to
    message.set_content("This message contains HTML content. Please use an HTML-capable email client.")
    message.add_alternative(html_body, subtype="html")

    try:
        with smtplib.SMTP(config["smtp_host"], config["smtp_port"], timeout=20) as smtp:
            smtp.ehlo()
            if config["smtp_use_tls"]:
                smtp.starttls()
                smtp.ehlo()
            if config["smtp_username"]:
                smtp.login(config["smtp_username"], config["smtp_password"])
            smtp.send_message(message)
        logger.info("email_sent", subject=subject, recipients=recipient_list)
        return True
    except Exception as exc:
        logger.error("email_send_failed", subject=subject, error=str(exc))
        return False


def _render_score_line(score_a: list[Any], score_b: list[Any]) -> str:
    pairs = []
    for index, score in enumerate(score_a):
        if index >= len(score_b):
            break
        pairs.append(f"{score}:{score_b[index]}")
    return " ".join(pairs) if pairs else "-"


def _score_from_match(match: Any) -> str | None:
    """Every set on a match row or a history dict, a super tiebreak included.

    None when there is no set detail, so the caller can fall back."""
    raw = match.get("sets_history") if isinstance(match, dict) else getattr(match, "sets_history", None)
    try:
        sets = json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return None
    if not isinstance(sets, list):
        return None
    parts = []
    for item in sets:
        if not isinstance(item, dict):
            continue
        games_a, games_b = item.get("player1_games") or 0, item.get("player2_games") or 0
        tiebreak = item.get("tiebreak_loser_points")
        if not games_a and not games_b and tiebreak is None:
            continue  # a set the app opened but nobody played
        if item.get("is_super_tiebreak"):
            parts.append(f"[{games_a}:{games_b}]")
        elif tiebreak is not None:
            parts.append(f"{games_a}:{games_b}({tiebreak})")
        else:
            parts.append(f"{games_a}:{games_b}")
    return " ".join(parts) if parts else None


def send_match_report(match: Any, state: dict[str, Any], tournament: dict[str, Any] | None) -> bool:
    """Send a completed match report email for a tournament if configured."""
    if not tournament:
        return False

    report_email = (tournament.get("report_email") or "").strip()
    if not report_email:
        return False

    court_name = state.get("court_name") or match.court_id
    tournament_name = tournament.get("name") or "Tournament"
    # Prefer the finished match row: overlay may already show the next pair.
    player_a = match.player1_name or state.get("A", {}).get("full_name")
    player_b = match.player2_name or state.get("B", {}).get("full_name")
    # The court state is live: by the time this runs it may hold the next match, it has
    # three set columns whatever was played, and a super tiebreak is not in any of them.
    score_line = _score_from_match(match)
    if score_line is None:
        score_a = [state.get("A", {}).get(f"set{i}", 0) for i in [1, 2, 3]]
        score_b = [state.get("B", {}).get(f"set{i}", 0) for i in [1, 2, 3]]
        score_line = _render_score_line(score_a, score_b)
    duration_seconds = state.get("match_time", {}).get("seconds", 0)
    duration_minutes = round(duration_seconds / 60, 1) if duration_seconds else 0
    phase = match.phase or state.get("history_meta", {}).get("phase") or GROUP_PHASE
    category = state.get("history_meta", {}).get("category") or "-"

    subject = f"{tournament_name}: raport meczu {player_a} vs {player_b}"
    html_body = f"""
    <html><body style=\"font-family:Arial,sans-serif;color:#111;\">
      <h2 style=\"margin-bottom:4px;\">Raport meczu</h2>
      <p style=\"margin-top:0;color:#555;\">{escape(tournament_name)} | Kort {escape(str(court_name))}</p>
      <table cellpadding=\"8\" cellspacing=\"0\" style=\"border-collapse:collapse;border:1px solid #ddd;\">
        <tr><td><strong>Zawodnik A</strong></td><td>{escape(str(player_a))}</td></tr>
        <tr><td><strong>Zawodnik B</strong></td><td>{escape(str(player_b))}</td></tr>
        <tr><td><strong>Wynik</strong></td><td>{escape(score_line)}</td></tr>
        <tr><td><strong>Faza</strong></td><td>{escape(str(phase))}</td></tr>
        <tr><td><strong>Kategoria</strong></td><td>{escape(str(category))}</td></tr>
        <tr><td><strong>Czas</strong></td><td>{duration_minutes} min</td></tr>
        <tr><td><strong>Zakończono</strong></td><td>{escape(datetime.now(UTC).isoformat())}</td></tr>
      </table>
    </body></html>
    """
    return _send_email(subject, html_body, [report_email])


def _resolve_tournament_winner(bracket_data: dict[str, Any]) -> str | None:
    final_slots = bracket_data.get("knockout", {}).get("final", [])
    for slot in final_slots:
        if slot.get("winner"):
            return slot["winner"]

    groups = bracket_data.get("groups", [])
    if len(groups) == 1:
        standings = groups[0].get("standings", [])
        if standings:
            return standings[0].get("player")
    return None


def maybe_send_tournament_summary(tournament_id: int) -> bool:
    """Send the tournament summary once a winner is known and it wasn't sent before."""
    tournament = fetch_tournament(tournament_id)
    if not tournament:
        return False

    report_email = (tournament.get("report_email") or "").strip()
    if not report_email or tournament.get("summary_sent_at"):
        return False

    bracket_data = get_full_bracket(tournament_id)
    if bracket_data.get("error"):
        return False

    winner = _resolve_tournament_winner(bracket_data)
    if not winner:
        return False

    history = fetch_court_history(limit=200, tournament_id=tournament_id)
    tournament_name = tournament.get("name") or "Tournament"

    group_sections = []
    for group in bracket_data.get("groups", []):
        rows = []
        for standing in group.get("standings", []):
            rows.append(
                f"<tr><td>{escape(str(standing.get('player', '-')))}</td>"
                f"<td>{standing.get('wins', 0)}</td><td>{standing.get('losses', 0)}</td></tr>"
            )
        if rows:
            group_sections.append(
                f"<h3>Grupa {escape(str(group.get('name', '-')))}</h3>"
                "<table cellpadding='6' cellspacing='0' style='border-collapse:collapse;border:1px solid #ddd;'>"
                "<tr><th align='left'>Zawodnik</th><th>W</th><th>P</th></tr>"
                + "".join(rows)
                + "</table>"
            )

    recent_matches = []
    for match in history[:12]:
        recent_matches.append(
            "<tr>"
            f"<td>{escape(str(match.get('court_name') or match.get('kort_id') or '-'))}</td>"
            f"<td>{escape(str(match.get('player_a') or '-'))}</td>"
            f"<td>{escape(str(match.get('player_b') or '-'))}</td>"
            f"<td>{escape(_score_from_match(match) or _render_score_line(match.get('score_a') or [], match.get('score_b') or []))}</td>"
            "</tr>"
        )

    subject = f"{tournament_name}: podsumowanie turnieju"
    html_body = f"""
    <html><body style=\"font-family:Arial,sans-serif;color:#111;\">
      <h2 style=\"margin-bottom:4px;\">Podsumowanie turnieju</h2>
      <p style=\"margin-top:0;color:#555;\">{escape(tournament_name)}</p>
      <p><strong>Zwycięzca:</strong> {escape(str(winner))}</p>
      {''.join(group_sections) if group_sections else '<p>Brak tabel grupowych do pokazania.</p>'}
      <h3>Przebieg turnieju</h3>
      <table cellpadding=\"6\" cellspacing=\"0\" style=\"border-collapse:collapse;border:1px solid #ddd;\">
        <tr><th align=\"left\">Kort</th><th align=\"left\">Zawodnik A</th><th align=\"left\">Zawodnik B</th><th align=\"left\">Wynik</th></tr>
        {''.join(recent_matches) if recent_matches else '<tr><td colspan="4">Brak historii meczów.</td></tr>'}
      </table>
    </body></html>
    """

    if _send_email(subject, html_body, [report_email]):
        return mark_tournament_summary_sent(tournament_id)
    return False
