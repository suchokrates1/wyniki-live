"""Heartbeat and director-command delivery for the umpire tablet."""
from flask import jsonify, request
from werkzeug.exceptions import BadRequest

from ..config import logger
from ..db_models import utc_now_iso
from ..services.api_auth import court_id_from_bearer, require_court_access
from ..services.court_manager import STATE_LOCK, ensure_court_state, normalize_kort_id
from ..database.umpire_devices import remember_umpire_device
from ..services.device_alerts import battery_percent, charging_flag, consider_low_battery, notify_low_battery
from ..services.director_commands import director_command_broker, tablet_presence


def register(blueprint) -> None:
    from .umpire_api import _clean_client_text, _clean_int, _request_client_meta

    @blueprint.route('/umpire-heartbeat', methods=['POST'])
    def umpire_heartbeat():
        """Receive periodic heartbeat from umpire tablet (battery, online status).
    
        Sent every ~2 min regardless of match state, so we always know
        tablet battery level even during breaks between matches.
        """
        try:
            data = request.get_json() or {}
        except BadRequest:
            return jsonify({"error": "Invalid payload"}), 400
        if not isinstance(data, dict):
            return jsonify({"error": "Invalid payload"}), 400
        kort_id = normalize_kort_id(data.get('court_id', ''))
        battery_level = data.get('battery_level')
        is_charging = data.get('is_charging')
        screen = data.get('screen', '')
        app_version = data.get('app_version', '')
        match_id = _clean_int(data.get('match_id'))
        client_match_uuid = _clean_client_text(data.get('client_match_uuid'), 80)
        heartbeat_meta = _request_client_meta(data)
        android_id = heartbeat_meta.get("android_id") or ""
        access_error = require_court_access(kort_id) if kort_id else None

        logger.info(
            f"Heartbeat: court={kort_id} battery={battery_level}% "
            f"charging={is_charging} screen={screen} ver={app_version}"
        )

        # The tablet is listed as soon as the app sends its id, even before a court PIN.
        if android_id:
            remember_umpire_device(
                android_id=android_id,
                manufacturer=heartbeat_meta.get("device_manufacturer") or "",
                model=heartbeat_meta.get("device_model") or "",
                device=heartbeat_meta.get("device") or "",
                platform=heartbeat_meta.get("platform") or "",
                court_id=kort_id if kort_id and access_error is None else "",
                battery_level=battery_percent(battery_level),
                is_charging=charging_flag(is_charging),
                app_version=heartbeat_meta.get("app_version") or app_version or "",
            )
            # The list above is open on purpose; a WhatsApp alert is not. Only a tablet
            # holding a signed court session may raise one, or anyone could invent a
            # device with 3% battery and message the recipients.
            if court_id_from_bearer():
                warning = consider_low_battery(android_id)
                if warning:
                    notify_low_battery(warning)

        if access_error:
            return access_error

        # Update court state with battery info if court is assigned
        if kort_id:
            court_state = ensure_court_state(kort_id)
            with STATE_LOCK:
                level = battery_percent(battery_level)
                if level is not None:
                    court_state["battery_level"] = level
                if is_charging is not None:
                    court_state["is_charging"] = is_charging in (True, "true", "True")
                court_state["last_heartbeat"] = utc_now_iso()
                court_state["app_version"] = app_version
                court_state["umpire_screen"] = screen

            snapshot = data.get("snapshot")
            tablet_presence.record(
                session_court_id=kort_id,
                match_id=match_id,
                client_match_uuid=client_match_uuid,
                screen=screen,
                battery_level=battery_level,
                app_version=heartbeat_meta.get("app_version") or app_version,
                platform=heartbeat_meta.get("platform"),
                device=heartbeat_meta.get("device"),
                device_model=heartbeat_meta.get("device_model"),
                device_manufacturer=heartbeat_meta.get("device_manufacturer"),
                is_charging=is_charging,
                snapshot=snapshot,
            )

        # Director commands are delivered only by GET /api/umpire/commands.
        return jsonify({"status": "ok"}), 200



    @blueprint.route('/umpire/commands', methods=['GET'])
    def poll_director_commands():
        """Long-poll pending director commands for the authorized tablet session."""
        session_court_id = court_id_from_bearer() or normalize_kort_id(request.args.get("court_id"))
        access_error = require_court_access(session_court_id)
        if access_error:
            return access_error
        if not session_court_id:
            return jsonify({"error": "court_id required"}), 400

        match_id = _clean_int(request.args.get("match_id"))
        client_match_uuid = _clean_client_text(request.args.get("client_match_uuid"), 80)
        wait_ms = request.args.get("wait_ms", type=int) or 0
        wait_s = max(0.0, min(float(wait_ms) / 1000.0, 25.0))
        commands = director_command_broker.wait_for(
            session_court_id,
            match_id,
            client_match_uuid,
            wait_s,
        )
        return jsonify({"commands": commands}), 200


    @blueprint.route('/umpire/commands/<command_id>/ack', methods=['POST'])
    def ack_director_command(command_id: str):
        """Drop a director command after the tablet applied it."""
        # A bearer that already names the court never reads the body, matching
        # ``court_id_from_bearer() or …get("court_id")`` on the previous handler.
        session_court_id = court_id_from_bearer()
        if not session_court_id:
            raw = request.get_json(silent=True) or {}
            if not isinstance(raw, dict):
                session_court_id = normalize_kort_id(request.args.get("court_id"))
                access_error = require_court_access(session_court_id)
                if access_error:
                    return access_error
                return jsonify({"error": "Invalid payload"}), 400
            session_court_id = normalize_kort_id(
                raw.get("court_id") or request.args.get("court_id")
            )
        access_error = require_court_access(session_court_id)
        if access_error:
            return access_error
        acked = director_command_broker.ack(command_id, court_id=session_court_id or None)
        return jsonify({"ok": True, "acked": acked}), 200
