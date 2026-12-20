"""Save and fetch bracket groups and knockout slots."""
from ..config import logger
from ..services.teams import DEFAULT_PLAY_FORMAT, normalize_play_format
from .connection import db_conn
from .schedule_knockout import ensure_knockout_schedule_entries
from .schedule_removed import clear_removed_fixtures


def _iter_group_competitors(group: dict) -> list[dict[str, int | None]]:
    """Normalize group payload into person vs team competitor rows."""
    entries: list[dict[str, int | None]] = []
    seen: set[tuple] = set()

    def _add(player_id: int | None, team_id: int | None) -> None:
        key = (player_id, team_id)
        if key in seen:
            return
        seen.add(key)
        entries.append({"player_id": player_id, "team_id": team_id})

    for item in group.get("players") or []:
        if isinstance(item, dict):
            raw_team = item.get("team_id")
            raw_player = item.get("player_id") if item.get("player_id") is not None else item.get("id")
            if raw_team:
                _add(None, int(raw_team))
            elif raw_player:
                _add(int(raw_player), None)
            continue
        if item:
            _add(int(item), None)
    for item in group.get("teams") or []:
        if isinstance(item, dict):
            raw_team = item.get("team_id") if item.get("team_id") is not None else item.get("id")
            if raw_team:
                _add(None, int(raw_team))
            continue
        if item:
            _add(None, int(item))
    return entries

def save_bracket_groups(tournament_id: int, groups: list[dict]) -> bool:
    """Replace all bracket groups for a tournament.
    groups: [{"name": "A", "players": [player_id, ...], "teams": [team_id, ...]}, ...]
    """
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            # A group keeps its id when its name stays, so planned slots and played matches
            # stay linked; only groups that are gone are deleted.
            cursor.execute("SELECT id, name FROM bracket_groups WHERE tournament_id = ?", (tournament_id,))
            existing_ids = {str(row["name"]): int(row["id"]) for row in cursor.fetchall()}
            cursor.execute(
                "DELETE FROM bracket_group_players WHERE group_id IN "
                "(SELECT id FROM bracket_groups WHERE tournament_id = ?)",
                (tournament_id,)
            )
            wanted_names = {str(g.get("name") or "") for g in groups}
            for name, group_id in existing_ids.items():
                if name not in wanted_names:
                    cursor.execute("DELETE FROM bracket_groups WHERE id = ?", (group_id,))

            # Build player_id -> full name lookup
            cursor.execute(
                "SELECT id, last_name, name FROM players WHERE tournament_id = ?",
                (tournament_id,)
            )
            name_map = {}
            for row in cursor.fetchall():
                full = (row["name"] or "").strip()
                name_map[row["id"]] = full if full else (row["last_name"] or "").strip()

            cursor.execute(
                "SELECT id, display_name FROM tournament_teams WHERE tournament_id = ?",
                (tournament_id,),
            )
            team_map = {int(row["id"]): str(row["display_name"] or "") for row in cursor.fetchall()}

            members_by_group: dict[int, set] = {}
            for idx, g in enumerate(groups):
                category_id = g.get("tournament_category_id")
                play_format = normalize_play_format(g.get("play_format"))
                gid = existing_ids.get(str(g["name"]))
                if gid:
                    cursor.execute(
                        "UPDATE bracket_groups SET order_num = ?, tournament_category_id = ?, play_format = ? WHERE id = ?",
                        (idx, category_id, play_format, gid),
                    )
                else:
                    cursor.execute(
                        """
                        INSERT INTO bracket_groups (
                            tournament_id, name, order_num, tournament_category_id, play_format
                        ) VALUES (?, ?, ?, ?, ?)
                        """,
                        (tournament_id, g["name"], idx, category_id, play_format),
                    )
                    gid = cursor.lastrowid or 0
                members = members_by_group.setdefault(int(gid), set())
                for competitor in _iter_group_competitors(g):
                    team_id = competitor.get("team_id")
                    player_id = competitor.get("player_id")
                    if team_id:
                        pname = team_map.get(int(team_id), "")
                        if not pname:
                            continue
                        cursor.execute(
                            """
                            INSERT INTO bracket_group_players (group_id, player_id, player_name, team_id)
                            VALUES (?, NULL, ?, ?)
                            """,
                            (gid, pname, int(team_id)),
                        )
                        members.add(pname)
                        continue
                    if not player_id:
                        continue
                    pname = name_map.get(player_id, "")
                    if pname:
                        cursor.execute(
                            """
                            INSERT INTO bracket_group_players (group_id, player_id, player_name, team_id)
                            VALUES (?, ?, ?, NULL)
                            """,
                            (gid, player_id, pname),
                        )
                        members.add(pname)

            # Unplayed slots whose pair is no longer in that group go; everything else stays.
            cursor.execute(
                """
                SELECT id, bracket_group_id, player1_name, player2_name, match_id, status
                FROM tournament_schedule
                WHERE tournament_id = ? AND source_type IN ('group', 'group_rematch')
                """,
                (tournament_id,),
            )
            for row in cursor.fetchall():
                group_members = members_by_group.get(int(row["bracket_group_id"] or 0))
                pair_still_there = bool(
                    group_members
                    and row["player1_name"] in group_members
                    and row["player2_name"] in group_members
                )
                played = bool(row["match_id"]) or str(row["status"] or "") in {"completed", "in_progress", "live"}
                if not pair_still_there and not played:
                    cursor.execute("DELETE FROM tournament_schedule WHERE id = ?", (row["id"],))
            conn.commit()
            logger.info("bracket_groups_saved", tournament_id=tournament_id, count=len(groups))
        # A new draw means new fixtures: forget matches deleted from the previous one.
        clear_removed_fixtures(tournament_id)
        migrate_tournament_categories_from_legacy(tournament_id)
        ensure_group_schedule_entries(tournament_id)
        maybe_generate_knockout_from_completed_groups(tournament_id)
        return True
    except Exception as e:
        logger.error("save_bracket_groups_error", error=str(e))
        return False

def fetch_bracket_groups(tournament_id: int) -> list[dict]:
    """Get all bracket groups with players for a tournament."""
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, name, order_num, tournament_category_id, play_format
                FROM bracket_groups
                WHERE tournament_id = ?
                ORDER BY order_num
                """,
                (tournament_id,),
            )
            groups = []
            for g in cursor.fetchall():
                cursor.execute(
                    "SELECT player_id, player_name, team_id, entrant_id FROM bracket_group_players WHERE group_id = ?",
                    (g["id"],),
                )
                players = [
                    {
                        "player_id": r["player_id"],
                        "name": r["player_name"],
                        "team_id": r["team_id"],
                        "entrant_id": r["entrant_id"],
                    }
                    for r in cursor.fetchall()
                ]
                play_format = g["play_format"] if "play_format" in g.keys() else DEFAULT_PLAY_FORMAT
                groups.append({
                    "id": g["id"],
                    "name": g["name"],
                    "tournament_category_id": g["tournament_category_id"],
                    "play_format": normalize_play_format(play_format),
                    "players": players,
                })
            return groups
    except Exception as e:
        logger.error("fetch_bracket_groups_error", error=str(e))
        return []

def save_bracket_knockout(tournament_id: int, slots: list[dict]) -> bool:
    """Save knockout bracket slots."""
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            cursor.execute("DELETE FROM bracket_knockout WHERE tournament_id = ?", (tournament_id,))
            for slot in slots:
                cursor.execute(
                    "INSERT INTO bracket_knockout (tournament_id, phase, position, "
                    "player1_name, player2_name, winner_name, score_summary, finish_reason, result_note, winner_to, loser_to) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (tournament_id, slot["phase"], slot.get("position", 1),
                     slot.get("player1_name"), slot.get("player2_name"),
                     slot.get("winner_name"), slot.get("score_summary"),
                     slot.get("finish_reason", "normal"), slot.get("result_note"),
                     slot.get("winner_to"), slot.get("loser_to"))
                )
            conn.commit()
            logger.info("bracket_knockout_saved", tournament_id=tournament_id, count=len(slots))
        ensure_knockout_schedule_entries(tournament_id)
        return True
    except Exception as e:
        logger.error("save_bracket_knockout_error", error=str(e))
        return False

def fetch_bracket_knockout(tournament_id: int) -> list[dict]:
    """Get knockout bracket slots."""
    try:
        with db_conn() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT id, phase, position, player1_name, player2_name, winner_name, score_summary, finish_reason, result_note, "
                "winner_to, loser_to, entrant1_id, entrant2_id "
                "FROM bracket_knockout WHERE tournament_id = ? ORDER BY phase, position",
                (tournament_id,)
            )
            return [dict(r) for r in cursor.fetchall()]
    except Exception as e:
        logger.error("fetch_bracket_knockout_error", error=str(e))
        return []


# Imported last: categories imports fetch_bracket_groups from this module.
from .categories import migrate_tournament_categories_from_legacy  # noqa: E402
# Imported last: schedule_group reads groups through fetch_bracket_groups.
from .schedule_group import ensure_group_schedule_entries  # noqa: E402
# maybe_generate reads groups through this module, so the import stays last.
from .knockout_generate import maybe_generate_knockout_from_completed_groups  # noqa: E402
