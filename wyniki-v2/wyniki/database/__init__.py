"""Database access layer for v2 (package facade).

A new write goes through a function in this package. A request handler does not
open the ORM session itself and does not paste SQL. ORM commits live in
unit_of_work.py and ORM reads in orm_rows.py. Raw sqlite3 lives in the other
modules. One function does not use both.
"""
from __future__ import annotations


from .connection import (
    db_conn,
    init_db,
    fetch_app_settings,
    upsert_app_settings,
    _utc_now,
)

from .courts import (
    fetch_courts,
    fetch_courts_for_tournament,
    get_tournament_id_for_court,
    upsert_court,
    delete_court,
    rename_court,
    create_tournament_courts,
    sync_tournament_courts,
)

from .tournaments import (
    get_active_tournament_id,
    get_active_tournament_name,
    fetch_active_tournaments,
    fetch_umpire_active_tournaments,
    fetch_tournaments,
    fetch_tournament,
    insert_tournament,
    tournament_language,
    update_tournament,
    mark_tournament_summary_sent,
    delete_tournament,
    set_active_tournament,
    set_tournament_active_state,
    get_tournament_quick_info,
    save_tournament_quick_info,
    get_public_tournament_quick_info,
)

from .players import (
    _player_surname,
    fetch_players,
    fetch_players_for_active_tournaments,
    insert_player,
    update_player,
    delete_player,
    bulk_insert_players,
)

from .schedule_write import set_schedule_entry_court
from .schedule_notes import (
    DEFAULT_GROUP_SCHEDULE_NOTE_PL,
    apply_schedule_notes,
)
from .schedule_group import ensure_group_rematch_schedule_entries
from .schedule_prune import _schedule_entry_is_unplaced
from .schedule_read import (
    _schedule_match_result,
    fetch_tournament_schedule,
    find_suggested_schedule_match,
    build_public_schedule_payload,
)
from .schedule_write import (
    upsert_tournament_schedule_entries,
    update_tournament_schedule_entry,
    delete_tournament_schedule_entry,
)
from .schedule_publish import publish_tournament_schedule
from .schedule_group import ensure_group_schedule_entries
from .schedule_knockout import ensure_knockout_schedule_entries
from .schedule_link import (
    link_schedule_to_match,
    unlink_schedule_from_match,
)
from .schedule_autoscheduler import (
    get_autoscheduler_config,
    save_autoscheduler_config,
)
from .schedule_move import reflow_placed_schedule
from .schedule_place import (
    generate_autoschedule_proposal,
    apply_autoschedule_placements,
)
from .schedule_replace import (
    group_schedule_replace_hint,
    replace_unplayed_group_schedule,
)
from .schedule_move import (
    move_schedule_entry_with_cascade,
    unassign_schedule_entry,
)
from .schedule_replace import (
    delete_unassigned_schedule_entries,
    clear_schedule_day,
)
from .schedule_removed import clear_removed_fixtures

from .bracket_players import fetch_player_directory
from .bracket_phase import (
    detect_bracket_context,
    GROUP_PHASE,
    GROUP_REMATCH_PHASE,
    normalize_group_stage_phase,
    is_group_stage_phase,
    is_knockout_stage_phase,
)
from .bracket_progress import (
    expected_group_matches_count,
    count_finished_group_matches,
    count_group_knockout_progress,
    compute_groups_progress,
)
from .knockout_draw import _is_knockout_placeholder_name
from .knockout_seed import (
    _compute_provisional_knockout_slots_from_bracket,
    seed_knockout_rematch_for_groups,
    _compute_knockout_slots_from_bracket,
    seed_provisional_knockout_from_groups,
)
from .knockout_generate import maybe_generate_knockout_from_completed_groups
from .knockout_advance import advance_knockout
from .knockout_correct import (
    correct_knockout_result,
    knockout_correction_blocker,
    swap_knockout_players,
)
from .bracket_store import (
    save_bracket_groups,
    fetch_bracket_groups,
    save_bracket_knockout,
    fetch_bracket_knockout,
)
from .bracket_read import (
    _detect_knockout_result,
    get_full_bracket,
)
from .knockout_generate import generate_knockout_from_standings

from .categories import (
    fetch_tournament_categories,
    fetch_tournament_category,
    confirm_tournament_categories,
    insert_tournament_category,
    update_tournament_category,
    delete_tournament_category,
    migrate_tournament_categories_from_legacy,
    get_mixed_categories,
    get_planning_mixed_bands,
    set_mixed_categories,
)

from .teams import (
    TeamConflictError,
    TeamValidationError,
    fetch_tournament_teams,
    fetch_tournament_team,
    insert_tournament_team,
    delete_tournament_team,
)

from .court_streams import (
    StreamUrlError,
    fetch_watch_urls_for_date,
    get_tournament_court_streams,
    save_tournament_court_streams,
    today_by_tournament,
)

from .start_numbers import (
    assign_start_numbers,
    fetch_start_numbers,
)

from .knockout_formats import (
    confirm_all_knockout_formats,
    knockout_format_overview,
    save_knockout_format,
)

from .history import (
    stamp_finished_match,
)

from .court_history import fetch_court_history

from .unit_of_work import (
    add_row,
    commit_writes,
    delete_row,
    flush_writes,
    reload_row,
    rollback_writes,
)

from .e2e_artifacts import (
    court_names,
    delete_e2e_global_players,
    delete_e2e_history,
    delete_e2e_matches,
    e2e_history,
    e2e_matches,
    e2e_statistics,
    e2e_tournaments,
    matches_in_progress,
)

from .public_profiles import (
    counting_entries_named,
    counting_entries_of_global_player,
    counting_matches_of,
    counting_tournament_ids,
    entries_in_counting_tournaments,
    global_player_matching,
    phases_of_matches,
    website_stats_filter,
    website_tournament_filter,
)

from .global_player_rows import (
    entries_count_of_global_player,
    entries_named,
    entries_named_loosely,
    entries_of_global_player,
    entry_of_global_player_in_tournament,
    global_player_count,
    search_global_players,
)

from .orm_rows import (
    active_tournament_row,
    finished_pair_match,
    first_row_where,
    latest_match_on_court,
    latest_match_with_uuid,
    forget_all_rows,
    forget_row,
    get_row,
    rows_where,
    tournament_counts_for_players,
    tournament_players_by_name,
    tournament_players_grouped_by_name,
    write_session,
)
