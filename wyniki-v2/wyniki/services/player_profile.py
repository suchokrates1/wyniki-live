"""A player's public profile: who they are, each tournament they played, and the career sum.

The profile is reached either through one tournament entry or through the global player.
Results are found by name, because match history stores names and, from older umpire
apps, sometimes the surname alone; so "this player" means either form of the name.
Only tournaments the public may see count, and a class change made at a private
tournament is shown without naming it.
"""
from __future__ import annotations

from typing import Any

from ..database import classifications as classification_db
from ..database import (
    counting_history_for,
    counting_tournament_ids,
    get_full_bracket,
    get_row,
    phases_of_matches,
)
from ..database.entrant_profiles import judged_by_ids, own_match_sides, pair_match_sides
from ..database.entrant_reads import mismatch, same_side
from ..database.public_profiles import counting_history_of_matches
from ..db_models import Tournament
from .categories import normalize_player_classification
from .name_audio import public_url as name_audio_url
from .history_results import result_sets, result_winner
from .phase_codes import parse_phase
from .profile_place import finish_of
from .profile_subject import ProfileSubject, subject_from_entry, subject_from_global_player

MEDALS = ('gold', 'silver', 'bronze')


def _results_by_name(subject: ProfileSubject) -> list:
    """Every counting result under the full name, plus those stored under the surname alone."""
    results = counting_history_for(subject.full_name)
    if subject.last_name and subject.last_name != subject.full_name:
        seen = {m.id for m in results}
        results.extend(m for m in counting_history_for(subject.last_name) if m.id not in seen)
    return results


def _career_results(subject: ProfileSubject) -> tuple[list, dict[int, str]]:
    """Their counting results, and the name their side carries in each of their matches.

    Results are the matches of their entrants (stage 3.1). A result found by name stays when
    the ids cannot judge it (no match behind it, or a side without an entrant); one the ids
    reject, such as a namesake's, is left out and logged."""
    by_names = _results_by_name(subject)
    sides = own_match_sides([e.id for e in subject.entries])
    by_ids = counting_history_of_matches(sides)
    judged = judged_by_ids([(r.id, r.match_id, r.player_a, r.player_b) for r in [*by_names, *by_ids]])
    results = [r for r in by_ids if r.id in judged]
    seen = {r.id for r in results}
    results.extend(r for r in by_names if r.id not in seen and r.id not in judged)
    named = {r.id for r in by_names}
    rejected = sorted(r.id for r in by_names if r.id in judged and r.id not in seen)
    added = sorted(r.id for r in results if r.id not in named)
    if rejected or added:
        mismatch("profile_results", subject=subject.id, by_ids_only=added, by_names_only=rejected)
    return results, sides


def _group_placement(bracket: dict, subject: ProfileSubject) -> tuple[str | None, int | None, int | None]:
    """The group they played in, their place in it, and how many played there."""
    for group in (bracket or {}).get('groups', []):
        standings = group.get('standings', [])
        for index, row in enumerate(standings):
            if subject.is_named(row.get('name', '')):
                return group['name'], index + 1, len(standings)
    return None, None, None


def _match_rows(
    results: list, subject: ProfileSubject, live_phases: dict[int, str], sides: dict[int, str],
    *, doubles: bool = False,
) -> list[dict[str, Any]]:
    """One tournament's results, oldest first, each told from the profile player's side."""
    rows = []
    for result in sorted(results, key=lambda r: r.ended_ts or ''):
        # a walkover has no sets: the winner recorded with it decides
        winner = result_winner(result) or (
            result.winner_name if result.winner_name in (result.player_a, result.player_b) else None
        )
        side = sides.get(result.match_id) if result.match_id else None
        # their side by their entrant's name in that match, else (singles) by their own name
        # the exact name first: an opponent saved under a shared surname also "matches" by surname
        on_a, on_b = same_side(result.player_a, side, surname=False), same_side(result.player_b, side, surname=False)
        if on_a == on_b:
            on_a, on_b = same_side(result.player_a, side), same_side(result.player_b, side)
        if on_a != on_b:
            is_a = on_a
        elif doubles:
            continue  # their pair's side cannot be told: left out rather than shown reversed
        else:
            is_a = subject.is_named(result.player_a)
        sets = result_sets(result)
        if not is_a:
            sets = [{'g1': s['g2'], 'g2': s['g1'], 'tb': s.get('tb'), 'stb': s.get('stb', False)} for s in sets]
        # a knockout result saved as "Pucharowa" takes the round name of the live match it came from
        phase = (result.phase or '').strip()
        live_phase = (live_phases.get(result.match_id) or '').strip()
        code = parse_phase(phase)
        # "Pucharowa" names a knockout match and not its round: the live match has the round
        unnamed_knockout = code is not None and code.stage == "knockout" and not code.round and not code.category
        if live_phase and (not phase or unnamed_knockout):
            phase = live_phase
        shown = parse_phase(phase)
        rows.append({
            'opponent': result.player_b if is_a else result.player_a,
            'score': sets,
            'won': winner == (result.player_a if is_a else result.player_b),
            'phase': phase,
            'stage': shown.stage if shown else None,
            'draw': shown.draw if shown else None,
            'round': shown.round if shown else None,
            'category': result.category or '',
            'date': result.ended_ts or '',
            'duration': result.duration_seconds or 0,
            # the page links the match to its result and statistics in the tournament's history
            'match_id': getattr(result, 'match_id', None) or None,
        })
        if doubles:  # the pair they played in
            rows[-1]['side'] = result.player_a if is_a else result.player_b
    return rows


def _doubles_results(subject: ProfileSubject) -> tuple[list, dict[int, str]]:
    """Their counting doubles results: the matches of the pairs they played in, by id, where the
    history row names the same two sides as the match (not an old link to a reused court row)."""
    sides = pair_match_sides([e.id for e in subject.entries])
    rows = counting_history_of_matches(sides)
    judged = judged_by_ids([(r.id, r.match_id, r.player_a, r.player_b) for r in rows])
    return [r for r in rows if r.id in judged], sides


def _tournament_rows(
    subject: ProfileSubject, results: list, sides: dict[int, str],
    doubles: tuple[list, dict[int, str]] = ([], {}),
) -> list[dict[str, Any]]:
    played_labels = classification_db.played_category_labels([e.id for e in subject.entries])
    entry_classes = {
        e.tournament_id: normalize_player_classification(e.category or '')
        for e in subject.entries if e.tournament_id
    }
    doubles_results, pair_sides = doubles
    live_phases = phases_of_matches(sorted({
        m.match_id for m in [*results, *doubles_results] if getattr(m, 'match_id', None)
    }))
    rows = []
    for tournament_id in {e.tournament_id for e in subject.entries if e.tournament_id}:
        tournament = get_row(Tournament, tournament_id)
        if not tournament:
            continue
        bracket = get_full_bracket(tournament_id)
        group_name, group_position, group_total = _group_placement(bracket, subject)
        medal, knockout_phase, place = finish_of(bracket, subject)
        matches = _match_rows([m for m in results if m.tournament_id == tournament_id], subject, live_phases, sides)
        # who the opponent is, so the page can link the name and show the country
        directory = (bracket or {}).get('players') or {}
        for match in matches:
            known = directory.get(match['opponent']) or {}
            match['opponent_global_id'] = known.get('global_player_id')
            match['opponent_country'] = known.get('country') or ''
        pairs = _match_rows(
            [m for m in doubles_results if m.tournament_id == tournament_id], subject, live_phases, pair_sides,
            doubles=True,
        )
        wins = sum(1 for m in matches if m['won'])
        category_label = played_labels.get(tournament_id, '')
        rows.append({
            'tournament_id': tournament_id,
            'tournament_name': tournament.name,
            # the category played in and the class held then: results stay with them
            'category_label': category_label,
            'category_classes': sorted(classification_db.classes_in_label(category_label)),
            'player_class': entry_classes.get(tournament_id, ''),
            'city': tournament.city or '',
            'start_date': tournament.start_date or '',
            'end_date': tournament.end_date or '',
            'group_name': group_name,
            'group_position': group_position,
            'group_total': group_total,
            'medal': medal,
            'place': place,
            'knockout_phase': knockout_phase,
            'matches_played': len(matches),
            'wins': wins,
            'losses': len(matches) - wins,
            'matches': matches,
            # doubles are told apart from singles and do not count in the singles numbers
            'doubles': pairs,
            'doubles_wins': sum(1 for m in pairs if m['won']),
            'doubles_losses': sum(1 for m in pairs if not m['won']),
        })
    return rows


def _career(tournaments: list[dict[str, Any]]) -> dict[str, Any]:
    matches = sum(t['matches_played'] for t in tournaments)
    wins = sum(t['wins'] for t in tournaments)
    medals = dict.fromkeys(MEDALS, 0)
    by_category: dict[str, dict[str, Any]] = {}
    for t in tournaments:
        if t['medal'] not in medals:
            continue
        medals[t['medal']] += 1
        key = '/'.join(t['category_classes']) or t['player_class'] or ''
        bucket = by_category.setdefault(key, {'category': key, **dict.fromkeys(MEDALS, 0)})
        bucket[t['medal']] += 1
    return {
        'tournaments': len(tournaments),
        'matches': matches,
        'wins': wins,
        'losses': matches - wins,
        'medals': medals,
        'medals_by_category': sorted(by_category.values(), key=lambda item: item['category']),
        'doubles': {
            'matches': sum(len(t['doubles']) for t in tournaments),
            'wins': sum(t['doubles_wins'] for t in tournaments),
            'losses': sum(t['doubles_losses'] for t in tournaments),
        },
    }


def _class_history(global_id: int | None) -> list[dict[str, Any]]:
    if not global_id:
        return []
    public_ids = counting_tournament_ids()
    history = []
    for row in classification_db.fetch_classification_history(global_id):
        public = row.get('tournament_id') in public_ids
        history.append({
            'classification': row['classification'],
            'previous_classification': row.get('previous_classification') or '',
            'effective_date': row.get('effective_date') or '',
            'source': row.get('source') or 'initial',
            'status': row.get('status') or 'confirmed',
            'tournament_id': row.get('tournament_id') if public else None,
            'tournament_name': row.get('tournament_name') if public else None,
        })
    return history


def build_player_profile(player_id: int, *, is_global: bool) -> dict[str, Any] | None:
    """The profile behind /api/players/<id>/profile, or None when the public may not see one."""
    subject = subject_from_global_player(player_id) if is_global else subject_from_entry(player_id)
    if not subject or not subject.entries:
        return None
    tournaments = _tournament_rows(subject, *_career_results(subject), _doubles_results(subject))
    return {
        'player': {
            'id': subject.id,
            'first_name': subject.first_name,
            'last_name': subject.last_name,
            'full_name': subject.full_name,
            'gender': subject.gender,
            'category': subject.category,
            'country': subject.country,
            'photo_url': subject.photo_url,
            'birth_date': subject.birth_date,
            'age': subject.age,
            'global_id': subject.global_id,
            'name_audio_url': name_audio_url(subject.global_id),
        },
        'career': _career(tournaments),
        'classification_history': _class_history(subject.global_id),
        'tournaments': sorted(tournaments, key=lambda t: t.get('start_date', ''), reverse=True),
    }
