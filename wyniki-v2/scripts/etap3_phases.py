"""Stage 3.0 report helpers. Phase parsing lives in wyniki.services.phase_codes."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from wyniki.services.phase_codes import category_signature, fold, parse_phase  # noqa: E402,F401
