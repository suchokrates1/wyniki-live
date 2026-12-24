"""Admin API routes for global players management."""
import os
from flask import Blueprint, jsonify, request

from ..db_models import GlobalPlayer, Player, Tournament
from ..config import logger
from ..services import tournament_entries
from ..services.office_event_broker import emit_office_invalidation
from ..database import (
    add_row,
    entries_count_of_global_player,
    entries_named,
    entries_named_loosely,
    entries_of_global_player,
    global_player_count,
    search_global_players,
    classifications,
    commit_writes,
    delete_row,
    flush_writes,
    get_row,
    tournament_counts_for_players,
    tournament_players_grouped_by_name,
)

blueprint = Blueprint('admin_global_players', __name__, url_prefix='/admin/api/global-players')


@blueprint.after_request
def _emit_global_player_import_invalidation(response):
    if request.method in {"POST", "PUT", "PATCH", "DELETE"} and response.status_code < 400:
        tournament_id = (request.view_args or {}).get("tid")
        if tournament_id is not None:
            emit_office_invalidation(int(tournament_id), ["players", "groups", "dashboard"])
    return response


def _entry_counts_for_stats(entry: Player) -> bool:
    if not entry.tournament:
        return True
    return entry.tournament.stats_enabled is None or int(entry.tournament.stats_enabled) == 1


@blueprint.route('', methods=['GET'])
def list_global_players():
    """List all global players with optional filters."""
    q = request.args.get('q', '').strip()
    gender = request.args.get('gender', '').strip()
    category = request.args.get('category', '').strip()
    country = request.args.get('country', '').strip()

    players = search_global_players(
        q,
        gender=(classifications.normalize_gender(gender) or gender) if gender else "",
        category=category,
        country=country,
    )
    player_ids = [player.id for player in players]
    tournament_counts = tournament_counts_for_players(player_ids)

    result = []
    for gp in players:
        d = gp.to_dict()
        d['tournaments_count'] = tournament_counts.get(gp.id, 0)
        from ..services.player_restrictions import attach_flags
        result.append(attach_flags(d, gp.id))

    return jsonify(result)


@blueprint.route('', methods=['POST'])
def create_global_player():
    data = request.get_json(silent=True) or {}
    if not data:
        return jsonify({'error': 'No data provided'}), 400
    body, status = tournament_entries.create_global_player(data)
    return jsonify(body), status


@blueprint.route('/<int:gp_id>', methods=['GET'])
def get_global_player(gp_id: int):
    """Get a global player with career stats."""
    gp = get_row(GlobalPlayer, gp_id)
    if not gp:
        return jsonify({'error': 'Player not found'}), 404

    d = gp.to_dict()
    from ..services.player_restrictions import attach_flags
    attach_flags(d, gp.id)

    # Tournament entries
    entries = entries_of_global_player(gp_id)
    d['tournament_entries'] = [{
        'id': e.id,
        'tournament_id': e.tournament_id,
        'tournament_name': e.tournament.name if e.tournament else '',
        'category': e.category or '',
    } for e in entries]
    d['tournaments_count'] = sum(1 for entry in entries if _entry_counts_for_stats(entry))

    return jsonify(d)


@blueprint.route('/<int:gp_id>', methods=['PUT'])
def update_global_player(gp_id: int):
    body, status = tournament_entries.update_global_player(gp_id, request.get_json(silent=True) or {})
    return jsonify(body), status


@blueprint.route('/<int:gp_id>/classifications', methods=['GET'])
def get_classification_history(gp_id: int):
    """The player's sport class history, oldest first."""
    if not get_row(GlobalPlayer, gp_id):
        return jsonify({'error': 'Player not found'}), 404
    return jsonify({'history': classifications.fetch_classification_history(gp_id)})


@blueprint.route('/tournaments/<int:tid>/classification-review', methods=['GET'])
def get_classification_review(tid: int):
    """Players of a tournament who played outside their sport class."""
    if not get_row(Tournament, tid):
        return jsonify({'error': 'Tournament not found'}), 404
    return jsonify(classifications.classification_review(tid))


@blueprint.route('/tournaments/<int:tid>/classification-review', methods=['POST'])
def apply_classification_review(tid: int):
    """Body: { decisions: [{ global_player_id, decision: reclassify|play_up|skip, classification? }] }"""
    if not get_row(Tournament, tid):
        return jsonify({'error': 'Tournament not found'}), 404
    data = request.get_json(silent=True) or {}
    decisions = data.get('decisions')
    if not isinstance(decisions, list) or not decisions:
        return jsonify({'error': 'decisions are required'}), 400
    result = classifications.apply_classification_decisions(tid, decisions)
    status = 200 if result['applied'] or not result['errors'] else 422
    return jsonify(result), status


@blueprint.route('/<int:gp_id>', methods=['DELETE'])
def delete_global_player(gp_id: int):
    """Delete a global player (only if no tournament entries)."""
    gp = get_row(GlobalPlayer, gp_id)
    if not gp:
        return jsonify({'error': 'Player not found'}), 404

    entries_count = entries_count_of_global_player(gp_id)
    if entries_count > 0:
        return jsonify({
            'error': f'Cannot delete: player has {entries_count} tournament entries. Unlink them first.'
        }), 409

    delete_row(gp)
    commit_writes()
    classifications.delete_classifications(gp_id)
    logger.info("global_player_deleted", id=gp_id)
    return jsonify({'message': 'Player deleted'})


@blueprint.route('/<int:gp_id>/photo', methods=['POST'])
def upload_photo(gp_id: int):
    """Upload a player photo (resized to max 200x200)."""
    gp = get_row(GlobalPlayer, gp_id)
    if not gp:
        return jsonify({'error': 'Player not found'}), 404
    from ..services.player_restrictions import photo_blocked
    blocked = photo_blocked(gp_id)
    if blocked:
        return jsonify({'error': blocked}), 409

    if 'photo' not in request.files:
        return jsonify({'error': 'No photo file provided'}), 400

    file = request.files['photo']
    if not file.filename:
        return jsonify({'error': 'Empty file'}), 400

    try:
        from PIL import Image
        from ..config import settings

        photo = Image.open(file.stream).convert('RGB')
        photo.thumbnail((200, 200), Image.Resampling.LANCZOS)

        # Store in /data/photos/ (persistent volume), not in static/
        data_dir = os.path.dirname(settings.database_path)
        photos_dir = os.path.join(data_dir, 'photos')
        os.makedirs(photos_dir, exist_ok=True)

        filename = f'{gp_id}.jpg'
        filepath = os.path.join(photos_dir, filename)
        photo.save(filepath, 'JPEG', quality=85)

        gp.photo_url = f'/data/photos/{filename}'
        commit_writes()

        logger.info("global_player_photo_uploaded", id=gp_id)
        return jsonify({'photo_url': gp.photo_url})
    except Exception as e:
        logger.error("photo_upload_error", id=gp_id, error=str(e))
        return jsonify({'error': 'Failed to process image'}), 500


@blueprint.route('/<int:gp_id>/photo', methods=['DELETE'])
def delete_photo(gp_id: int):
    """Delete a player photo."""
    gp = get_row(GlobalPlayer, gp_id)
    if not gp:
        return jsonify({'error': 'Player not found'}), 404

    if gp.photo_url:
        from ..config import settings
        data_dir = os.path.dirname(settings.database_path)
        filepath = os.path.join(data_dir, 'photos', f'{gp_id}.jpg')
        if os.path.exists(filepath):
            os.remove(filepath)
        gp.photo_url = None
        commit_writes()

    return jsonify({'message': 'Photo deleted'})


@blueprint.route('/migrate', methods=['POST'])
def migrate_existing_players():
    """One-time migration: create GlobalPlayer records from existing players.
    Groups by first_name+last_name, creates global records, links players."""
    # Check if already migrated
    existing = global_player_count()
    if existing > 0:
        return jsonify({'message': f'Already migrated ({existing} global players exist)', 'count': existing})

    # Group existing players by first_name + last_name
    groups = tournament_players_grouped_by_name()

    created = 0
    linked = 0
    skipped_names = []
    for g in groups:
        fn = (g.first_name or '').strip()
        ln = (g.last_name or '').strip()
        full = f"{fn} {ln}".strip()

        # Skip test entry
        if full.lower() == 'dawid suchodolski':
            skipped_names.append(full)
            continue

        gp = GlobalPlayer(
            first_name=fn,
            last_name=ln,
            gender=g.gender or '',
            country=g.country or '',
            category=g.category or '',
        )
        add_row(gp)
        flush_writes()  # get gp.id

        # Link all matching players
        matching = entries_named(fn, ln)
        for p in matching:
            p.global_player_id = gp.id
            linked += 1

        created += 1

    # Also delete the test player entries
    test_players = entries_named_loosely('dawid', 'suchodolski')
    for tp in test_players:
        delete_row(tp)

    commit_writes()
    logger.info("global_players_migrated", created=created, linked=linked, skipped=skipped_names)
    return jsonify({
        'message': f'Migration complete: {created} global players created, {linked} tournament entries linked',
        'created': created,
        'linked': linked,
        'skipped': skipped_names,
    })


# === Tournament player entry with global link ===

@blueprint.route('/tournaments/<int:tid>/add-global', methods=['POST'])
def add_global_to_tournament(tid: int):
    """Add a global player to a tournament. Body: { global_player_id: int, category: str (optional override) }"""
    tournament = get_row(Tournament, tid)
    if not tournament:
        return jsonify({'error': 'Tournament not found'}), 404
    if int(tournament.active or 0) != 1:
        return jsonify({'error': 'Tournament is inactive'}), 409
    body, status = tournament_entries.add_global_entry(tid, request.get_json(silent=True) or {})
    return jsonify(body), status
