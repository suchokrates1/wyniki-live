"""Test runtime defaults that should not depend on calendar date or seeded prod data."""
import os
from datetime import datetime, UTC

import pytest


def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "tournament_clock: judge the result window on the frozen tournament clock",
    )

# The app refuses to start in production mode with the placeholder key from the
# repository. Tests get their own, set before anything imports the settings.
os.environ.setdefault("SECRET_KEY", "pytest-only-secret-key")


@pytest.fixture(autouse=True)
def _extend_court_auth_grace():
    from wyniki.config import settings

    settings.court_auth_grace_until = datetime(2099, 12, 31, tzinfo=UTC)
    yield


@pytest.fixture(autouse=True)
def _story_dates_leave_the_result_window_open(monkeypatch, request):
    """A test tournament is dated for its story, not against the day the suite runs.

    Automatic knockout generation closes a week after ``end_date``. Without this,
    a cup written as April 2026 would grow no draw when the suite runs in December.
    A test of that window is marked ``tournament_clock`` and freezes ``_now``.
    """
    if request.node.get_closest_marker("tournament_clock"):
        return
    monkeypatch.setattr(
        "wyniki.database.knockout_generate.tournament_result_window_closed",
        lambda tournament_id, now=None: False,
    )


@pytest.fixture(autouse=True)
def _fresh_schedule_forecast():
    """The forecast keeps a short cache and the shown/hidden state in memory; each
    test gets its own database, so neither may leak from one test into the next."""
    from wyniki.services import duration_model, schedule_forecast_views

    schedule_forecast_views.reset_display_state()
    duration_model.reset_cache()
    yield


@pytest.fixture()
def full_app_with_temp_db(tmp_path, monkeypatch):
    """The whole app against a throwaway database.

    Shared here rather than in one test module so integration tests that cross
    features - an office action that fires a notification, say - do not have to
    grow inside the module that happened to need it first.
    """
    db_path = tmp_path / "wyniki-full.sqlite3"
    monkeypatch.setenv("DATABASE_PATH", str(db_path))

    from wyniki.config import settings

    settings.database_path = str(db_path)

    from app import create_app

    app = create_app()
    app.config["TESTING"] = True
    return app
