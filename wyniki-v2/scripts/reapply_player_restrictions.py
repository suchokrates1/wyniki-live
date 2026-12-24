"""Re-apply every stored player restriction. Idempotent. Prints counts and ids only.

    python scripts/reapply_player_restrictions.py
    python scripts/reapply_player_restrictions.py --dry-run
"""
from __future__ import annotations

import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


def main() -> int:
    parser = argparse.ArgumentParser(description="Re-apply stored player data restrictions.")
    parser.add_argument("--dry-run", action="store_true", help="Print ids and counts; change nothing.")
    args = parser.parse_args()

    from wyniki.database.connection import init_db
    from wyniki.services.player_restrictions import reapply_all

    init_db()
    result = reapply_all(dry_run=args.dry_run)
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
