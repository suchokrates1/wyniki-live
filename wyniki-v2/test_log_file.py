"""The log also goes to a file on its own volume, so a deploy does not take it away."""
from __future__ import annotations

import logging

from wyniki.config import add_log_file


def test_the_log_is_written_to_the_folder_once(tmp_path):
    folder = tmp_path / "logs"
    first = add_log_file(str(folder))
    try:
        assert first is not None
        assert add_log_file(str(folder)) is first, "a second setup must not double every line"
        logging.getLogger("wyniki.test").warning("tournament_line")
        first.flush()
        assert "tournament_line" in (folder / "wyniki.log").read_text(encoding="utf-8")
    finally:
        logging.getLogger().removeHandler(first)
        first.close()


def test_a_folder_that_cannot_be_written_only_costs_the_copy(tmp_path):
    blocker = tmp_path / "not-a-folder"
    blocker.write_text("x", encoding="utf-8")
    assert add_log_file(str(blocker / "logs")) is None
