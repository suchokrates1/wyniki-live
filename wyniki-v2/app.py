"""
Wyniki Live v2 - Modern Tennis Scores Application
Refactored with Alpine.js, Tailwind CSS, and modular backend
"""
from __future__ import annotations

# Monkey-patch standard library for gevent compatibility
# Must be done before any other imports
from gevent import monkey
monkey.patch_all()

from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException
from sqlalchemy import event

from wyniki.config import logger, settings
from wyniki.database.connection import apply_sqlite_pragmas
from wyniki.database.errors import StorageError
from wyniki.db_models import db
from wyniki.api import courts, admin, health, push, stream, web, office, admin_accounts, admin_log
from wyniki.services import lector_loop, reminder_loop, subscription_notices
from wyniki.api.admin_tournaments import blueprint as tournaments_blueprint, players_public_bp, tournaments_public_bp
from wyniki.api.admin_global_players import blueprint as global_players_blueprint
from wyniki.api.admin_player_restrictions import blueprint as player_restrictions_blueprint
from wyniki.api.umpire_api import blueprint as umpire_api_blueprint
from wyniki.api.panic import admin_blueprint as panic_admin_blueprint, umpire_blueprint as panic_umpire_blueprint
from wyniki.api.devices import blueprint as devices_admin_blueprint
from wyniki.api.admin_ranking import blueprint as ranking_admin_blueprint
from wyniki.api.admin_series import blueprint as series_admin_blueprint
from wyniki.api.series_export import admin_blueprint as series_export_admin_blueprint
from wyniki.api.series_export import organizer_blueprint as series_export_organizer_blueprint
from wyniki.api.admin_tournament_logo import blueprint as tournament_logo_admin_blueprint
from wyniki.api import placings as placings_api
from wyniki.api.organizer import blueprint as organizer_blueprint
from wyniki.api.organizer_tournaments import blueprint as organizer_tournaments_blueprint
from wyniki.api.organizer_players import blueprint as organizer_players_blueprint
from wyniki.api.admin_player_reviews import blueprint as player_reviews_admin_blueprint
from wyniki.api.profile_reports import admin_blueprint as profile_reports_admin_blueprint, public_blueprint as profile_reports_public_blueprint
from wyniki.api.overlay_api import blueprint as overlay_api_blueprint
from wyniki.api.brackets import bracket_public_bp, bracket_admin_bp
from wyniki.api.lector import blueprint as lector_blueprint
from wyniki.api.ranking import blueprint as ranking_blueprint
from wyniki.services.api_auth import require_admin_access
from wyniki.init_state import initialize_state


def _apply_sqlite_pragmas(dbapi_connection, _connection_record) -> None:
    """SQLAlchemy connections get the same WAL / busy-timeout settings as raw sqlite3."""
    cursor = dbapi_connection.cursor()
    try:
        apply_sqlite_pragmas(cursor)
    finally:
        cursor.close()


# Values that ship in the repository. Anyone can read them, so anyone could sign an
# administrator token with them.
PLACEHOLDER_SECRET_KEYS = frozenset({
    "",
    "change-me",
    "dev-secret-key-change-in-production",
    "prod-secret-key-change-me",
})


def refuse_placeholder_secret_key() -> None:
    """Stop a production start that would sign sessions with a key from the repository."""
    if settings.flask_env != "production":
        return
    if settings.secret_key.strip() in PLACEHOLDER_SECRET_KEYS:
        raise RuntimeError(
            "SECRET_KEY is not set (or is the placeholder from the repository). "
            "Set SECRET_KEY in the host's .env to a long random value, e.g. "
            "`python -c \"import secrets; print(secrets.token_urlsafe(48))\"`. "
            "For local development set FLASK_ENV=development instead."
        )


def create_app() -> Flask:
    """Create and configure the Flask application."""
    refuse_placeholder_secret_key()
    app = Flask(
        __name__,
        static_folder=str(settings.static_dir),
        static_url_path='/static'
    )
    
    # Configure Flask
    app.config['SECRET_KEY'] = settings.secret_key
    app.config['DEBUG'] = settings.debug
    app.config['SQLALCHEMY_DATABASE_URI'] = f'sqlite:///{settings.database_path}'
    app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
    
    # Initialize SQLAlchemy
    db.init_app(app)
    
    # The numbered migrations build the schema. create_all() describes the same
    # tables; running it first would make CREATE TABLE IF NOT EXISTS a no-op.
    with app.app_context():
        event.listen(db.engine, "connect", _apply_sqlite_pragmas)
        initialize_state()

    # Match reminders need something to watch the clock; the loop declines to
    # start unless Web Push is configured, and never starts under pytest.
    with app.app_context():
        reminder_loop.start()
        lector_loop.start()
    # Series subscriptions: a mail before the end date and after it, checked hourly.
    if not app.config.get("TESTING"):
        subscription_notices.start()

    @app.before_request
    def protect_administrator_mutations():
        """Protect administrator APIs and overlay writes without affecting public reads."""
        if app.config.get("TESTING"):
            return None
        if request.path in admin_accounts.OPEN_PATHS or request.path.startswith(admin_accounts.OPEN_PREFIX):
            return None
        if request.path.startswith("/admin/api/"):
            return require_admin_access()
        if request.path.startswith("/api/overlay/") and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            return require_admin_access()
        return None

    @app.errorhandler(StorageError)
    def storage_error_as_json(exc):
        """A database failure is a server error, not an empty result."""
        logger.error("storage_error", path=request.path, error=str(exc), exc_info=True)
        if not request.path.startswith(("/api/", "/admin/api/")):
            raise exc
        return jsonify({"error": "Save failed"}), 500

    @app.errorhandler(Exception)
    def api_error_as_json(exc):
        """API callers get a JSON error body instead of Flask's HTML 500 page."""
        if isinstance(exc, HTTPException):
            return exc
        if not request.path.startswith(("/api/", "/admin/api/")):
            raise exc
        logger.error("unhandled_api_error", path=request.path, error=str(exc), exc_info=True)
        return jsonify({"error": "Internal error"}), 500

    # Register blueprints
    app.register_blueprint(web.blueprint)
    app.register_blueprint(courts.blueprint)
    app.register_blueprint(admin.blueprint)
    app.register_blueprint(admin_accounts.blueprint)
    app.register_blueprint(admin_log.blueprint)
    admin_log.install(app)
    app.register_blueprint(tournaments_blueprint)
    app.register_blueprint(players_public_bp)
    app.register_blueprint(tournaments_public_bp)
    app.register_blueprint(global_players_blueprint)
    app.register_blueprint(player_restrictions_blueprint)
    app.register_blueprint(health.blueprint)
    app.register_blueprint(stream.blueprint)
    app.register_blueprint(push.blueprint)
    app.register_blueprint(office.blueprint)
    app.register_blueprint(umpire_api_blueprint)
    app.register_blueprint(panic_umpire_blueprint)
    app.register_blueprint(panic_admin_blueprint)
    app.register_blueprint(devices_admin_blueprint)
    app.register_blueprint(series_admin_blueprint)
    app.register_blueprint(ranking_admin_blueprint)
    app.register_blueprint(series_export_admin_blueprint)
    app.register_blueprint(series_export_organizer_blueprint)
    app.register_blueprint(tournament_logo_admin_blueprint)
    for placings_blueprint in (placings_api.organizer_blueprint, placings_api.admin_blueprint, placings_api.public_blueprint):
        app.register_blueprint(placings_blueprint)
    app.register_blueprint(organizer_blueprint)
    app.register_blueprint(organizer_tournaments_blueprint)
    app.register_blueprint(organizer_players_blueprint)
    app.register_blueprint(player_reviews_admin_blueprint)
    app.register_blueprint(profile_reports_public_blueprint)
    app.register_blueprint(profile_reports_admin_blueprint)
    app.register_blueprint(overlay_api_blueprint)
    app.register_blueprint(lector_blueprint)
    app.register_blueprint(ranking_blueprint)
    app.register_blueprint(bracket_public_bp)
    app.register_blueprint(bracket_admin_bp)
    
    from flask import send_from_directory
    import os

    # Serve player photos from persistent data volume
    @app.route('/data/photos/<path:filename>')
    def serve_photos(filename):
        data_dir = os.path.dirname(settings.database_path)
        photos_path = os.path.join(data_dir, 'photos')
        from wyniki.services.player_restrictions import photo_is_restricted_file
        if photo_is_restricted_file(filename):
            return jsonify({'error': 'Not found'}), 404
        return send_from_directory(photos_path, filename)

    @app.route('/data/tournament-logos/<path:filename>')
    def serve_tournament_logos(filename):
        data_dir = os.path.dirname(settings.database_path)
        logos_path = os.path.join(data_dir, 'tournament-logos')
        return send_from_directory(logos_path, filename)
    
    logger.info(
        "application_started",
        version="2.0.0",
        port=settings.port,
        environment=settings.flask_env
    )
    
    return app


app = create_app()


if __name__ == '__main__':
    app.run(
        host=settings.host,
        port=settings.port,
        debug=settings.debug
    )
