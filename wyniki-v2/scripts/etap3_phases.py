"""Moved to wyniki/database/phase_labels.py; kept so the stage 3.0 report still runs."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from wyniki.database.phase_labels import (  # noqa: E402,F401
    GENDER, GENERIC, KEYS, SEPARATOR, SIMPLE_ROUNDS, category_signature, fold, parse_round, split_phase,
)
