"""Who a public profile is about, and which tournament entries are theirs.

A profile opens from a tournament entry or from the global player. Either way the
answer is one person with their names, their entrant ids (results are matched by
those), their details, and their entries in the tournaments the public may see.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..database import counting_entries_named, counting_entries_of_global_player, get_row
from ..database.entrant_profiles import entrant_ids_of
from ..db_models import GlobalPlayer, Player
from .categories import normalize_player_classification


@dataclass
class ProfileSubject:
    """The person the profile is about, and their entries in the tournaments that count."""

    id: int
    full_name: str
    first_name: str
    last_name: str
    gender: str
    category: str
    country: str
    global_id: int | None
    entries: list = field(default_factory=list)
    entrant_ids: set[int] = field(default_factory=set)
    photo_url: str = ''
    birth_date: str = ''
    age: int | None = None

    def plays(self, entrant_id: int | None) -> bool:
        """Whether this entrant is the person the profile is about."""
        if entrant_id is None:
            return False
        return int(entrant_id) in self.entrant_ids


def subject_from_global_player(global_id: int, series_id: int | None = None) -> ProfileSubject | None:
    gp = get_row(GlobalPlayer, global_id)
    if not gp:
        return None
    last_name = (gp.last_name or '').strip()
    entries = counting_entries_of_global_player(gp.id, series_id=series_id)
    if not entries and last_name:
        entries = counting_entries_named(gp.first_name, last_name, series_id=series_id)
    return ProfileSubject(
        id=global_id,
        full_name=gp.full_name,
        first_name=gp.first_name or '',
        last_name=last_name,
        gender=gp.gender or '',
        category=normalize_player_classification(gp.category or ''),
        country=(gp.country or '').upper(),
        global_id=gp.id,
        entries=entries,
        entrant_ids=entrant_ids_of([entry.id for entry in entries]),
        photo_url=gp.photo_url or '',
        birth_date=gp.birth_date or '',
        age=gp.age,
    )


def subject_from_entry(player_id: int, series_id: int | None = None) -> ProfileSubject | None:
    player = get_row(Player, player_id)
    if not player:
        return None
    tournament = player.tournament
    if tournament and (
        int(tournament.is_public or 0) != 1
        or int(tournament.stats_enabled or 0) != 1
        or int(tournament.is_simulation or 0) == 1
    ):
        return None
    if series_id is not None:
        from ..database.series import tournament_in_series

        if not player.tournament_id or not tournament_in_series(int(player.tournament_id), [int(series_id)]):
            return None
    last_name = (player.last_name or '').strip()
    gp = get_row(GlobalPlayer, player.global_player_id) if player.global_player_id else None
    if player.global_player_id:
        entries = counting_entries_of_global_player(player.global_player_id, series_id=series_id)
    elif last_name:
        entries = counting_entries_named(player.first_name, last_name, series_id=series_id)
    else:
        entries = [player] if series_id is None or (
            player.tournament_id and tournament_in_series(int(player.tournament_id), [int(series_id)])
        ) else []
    category = normalize_player_classification(player.category or '')
    if not category and gp:
        category = normalize_player_classification(gp.category or '')
    return ProfileSubject(
        id=player_id,
        full_name=player.full_name,
        first_name=player.first_name or '',
        last_name=last_name,
        gender=player.gender or '',
        category=category,
        country=(player.country or '').upper(),
        global_id=player.global_player_id or None,
        entries=entries,
        entrant_ids=entrant_ids_of([entry.id for entry in entries]),
        photo_url=(gp.photo_url or '') if gp else '',
        birth_date=(gp.birth_date or '') if gp else '',
        age=gp.age if gp else None,
    )
