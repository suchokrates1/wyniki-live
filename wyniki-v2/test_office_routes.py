"""The office route table and the session guard, pinned before the handlers move.

A lost `before_request` or a renamed endpoint would open a write to anyone:
`_OPEN_ENDPOINTS` and `_NON_MUTATING_ENDPOINTS` name those endpoints, so the
list of (rule, methods, endpoint) has to stay exactly this.
"""
from __future__ import annotations

import re

# Registration order on origin/main. HEAD and OPTIONS are Flask's, not the office's.
OFFICE_RULES = [
    ("/api/office/tournaments", ("GET",), "office.office_tournament_list"),
    ("/api/office/<int:slot>/session", ("POST",), "office.office_session_cookie"),
    ("/api/office/<int:slot>/meta", ("GET",), "office.office_slot_meta"),
    ("/api/office/<int:slot>/auth", ("POST",), "office.office_auth"),
    ("/api/office/<int:slot>/stream", ("GET",), "office.office_stream"),
    ("/api/office/<int:slot>/dashboard", ("GET",), "office.office_dashboard"),
    ("/api/office/<int:slot>/planning", ("GET",), "office.office_planning"),
    ("/api/office/<int:slot>/planning/start-numbers", ("POST",), "office.office_planning_start_numbers"),
    ("/api/office/<int:slot>/categories", ("GET",), "office.office_categories_list"),
    ("/api/office/<int:slot>/categories/confirm", ("POST",), "office.office_categories_confirm"),
    ("/api/office/<int:slot>/categories", ("POST",), "office.office_categories_create"),
    ("/api/office/<int:slot>/categories/<int:category_id>", ("PATCH", "PUT"), "office.office_categories_update"),
    ("/api/office/<int:slot>/categories/<int:category_id>", ("DELETE",), "office.office_categories_delete"),
    ("/api/office/<int:slot>/teams", ("GET",), "office.office_teams_list"),
    ("/api/office/<int:slot>/teams", ("POST",), "office.office_teams_create"),
    ("/api/office/<int:slot>/teams/<int:team_id>", ("DELETE",), "office.office_teams_delete"),
    ("/api/office/<int:slot>/planning/groups", ("PUT",), "office.office_planning_groups"),
    ("/api/office/<int:slot>/planning/groups/replace-schedule", ("POST",), "office.office_planning_groups_replace_schedule"),
    ("/api/office/<int:slot>/schedule", ("GET",), "office.office_schedule"),
    ("/api/office/<int:slot>/schedule", ("POST", "PUT"), "office.office_schedule_save"),
    ("/api/office/<int:slot>/schedule/generate", ("POST",), "office.office_schedule_generate"),
    ("/api/office/<int:slot>/schedule/generate-rematch", ("POST",), "office.office_schedule_generate_rematch"),
    ("/api/office/<int:slot>/players", ("POST",), "office.office_create_player"),
    ("/api/office/<int:slot>/schedule/notes/preview", ("POST",), "office.office_schedule_notes_preview"),
    ("/api/office/<int:slot>/schedule/notes", ("POST",), "office.office_schedule_notes_apply"),
    ("/api/office/<int:slot>/schedule/<int:schedule_id>", ("PATCH", "PUT"), "office.office_schedule_update"),
    ("/api/office/<int:slot>/schedule/<int:schedule_id>", ("DELETE",), "office.office_schedule_delete"),
    ("/api/office/<int:slot>/schedule/publish", ("POST",), "office.office_schedule_publish"),
    ("/api/office/<int:slot>/quick-info", ("GET",), "office.office_quick_info_get"),
    ("/api/office/<int:slot>/quick-info", ("PUT",), "office.office_quick_info_save"),
    ("/api/office/<int:slot>/court-streams", ("GET",), "office.office_court_streams_get"),
    ("/api/office/<int:slot>/court-streams", ("PUT",), "office.office_court_streams_save"),
    ("/api/office/<int:slot>/autoschedule/config", ("GET",), "office.office_autoschedule_config"),
    ("/api/office/<int:slot>/autoschedule/config", ("PUT",), "office.office_autoschedule_config_save"),
    ("/api/office/<int:slot>/autoschedule/generate", ("POST",), "office.office_autoschedule_generate"),
    ("/api/office/<int:slot>/autoschedule/apply", ("POST",), "office.office_autoschedule_apply"),
    ("/api/office/<int:slot>/autoschedule/move", ("POST",), "office.office_autoschedule_move"),
    ("/api/office/<int:slot>/autoschedule/unassign", ("POST",), "office.office_autoschedule_unassign"),
    ("/api/office/<int:slot>/schedule/unassigned", ("DELETE",), "office.office_schedule_delete_unassigned"),
    ("/api/office/<int:slot>/schedule/clear-day", ("POST",), "office.office_schedule_clear_day"),
    ("/api/office/<int:slot>/group-matches", ("POST",), "office.office_group_match"),
    ("/api/office/<int:slot>/knockout-formats", ("GET",), "office.office_knockout_formats"),
    ("/api/office/<int:slot>/knockout-formats/preview", ("POST",), "office.office_knockout_format_preview"),
    ("/api/office/<int:slot>/knockout-formats/<int:category_id>", ("PUT",), "office.office_save_knockout_format"),
    ("/api/office/<int:slot>/knockout-formats/confirm-all", ("POST",), "office.office_confirm_all_knockout_formats"),
    ("/api/office/<int:slot>/knockout/swap", ("POST",), "office.office_knockout_swap"),
    ("/api/office/<int:slot>/knockout-matches", ("POST",), "office.office_knockout_match"),
    ("/api/office/<int:slot>/matches/<int:match_id>", ("PUT",), "office.office_update_match"),
]

OPEN_ENDPOINTS = frozenset({
    "office.office_tournament_list",
    "office.office_slot_meta",
    "office.office_auth",
})

NON_MUTATING_ENDPOINTS = {
    "office_auth",
    "office_knockout_format_preview",
    "office_planning_start_numbers",
    "office_schedule_notes_preview",
    "office_session_cookie",
    "office_autoschedule_generate",
}


def _office_rules(app):
    rules = []
    for rule in app.url_map.iter_rules():
        if not rule.endpoint.startswith("office."):
            continue
        methods = tuple(sorted(rule.methods - {"HEAD", "OPTIONS"}))
        rules.append((rule.rule, methods, rule.endpoint))
    return rules


def test_the_office_blueprint_keeps_its_name_hooks_and_route_table(full_app_with_temp_db):
    from wyniki.api import office

    app = full_app_with_temp_db
    assert office.blueprint.name == "office"
    assert [hook.__name__ for hook in app.before_request_funcs.get("office", [])] == ["_guard_office_slot"]
    assert [hook.__name__ for hook in app.after_request_funcs.get("office", [])] == [
        "_name_office_refusal",
        "_emit_office_mutation_invalidation",
    ]
    assert office._OPEN_ENDPOINTS == OPEN_ENDPOINTS
    assert office._NON_MUTATING_ENDPOINTS == NON_MUTATING_ENDPOINTS
    assert _office_rules(app) == OFFICE_RULES


def test_every_office_route_outside_the_open_list_refuses_a_request_without_a_session(full_app_with_temp_db):
    from wyniki import database
    from wyniki.api import office

    app = full_app_with_temp_db
    with app.app_context():
        database.insert_tournament("Office Guard Pin", "2026-11-11", "2099-12-31", active=True)
    client = app.test_client()
    checked = 0
    for rule, methods, endpoint in OFFICE_RULES:
        if endpoint in office._OPEN_ENDPOINTS:
            continue
        path = rule
        for name in re.findall(r"<(?:[^:<>]+:)?([^>]+)>", rule):
            path = re.sub(rf"<(?:[^:<>]+:)?{name}>", "1", path)
        for method in methods:
            response = client.open(path, method=method, json={})
            assert response.status_code == 401, f"{method} {rule}: {response.status_code}"
            checked += 1
    assert checked > 30
