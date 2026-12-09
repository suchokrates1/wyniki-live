"""Make a copy of the production database safe to run the app on: nothing in it can reach people.

    python scripts/prodcopy_disarm.py COPY.sqlite3

It clears the SMTP settings and the report addresses (mail), removes browser push subscriptions
(push), and switches off the WhatsApp panic recipients. Push and WhatsApp also need empty
VAPID_* and WAHA_* settings in the environment of the app that opens the copy. The script prints
what it changed, and refuses a file named like the live database (wyniki.sqlite3).
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from pathlib import Path

LIVE_NAMES = {"wyniki.sqlite3", "wyniki.db"}
STEPS = (
    ("SMTP settings", "DELETE FROM app_settings WHERE key LIKE 'smtp\\_%' ESCAPE '\\'"),
    ("report addresses", "UPDATE tournaments SET report_email = NULL WHERE report_email IS NOT NULL AND report_email != ''"),
    ("push subscriptions (players)", "DELETE FROM push_subscription_players"),
    ("push subscriptions", "DELETE FROM push_subscriptions"),
    ("WhatsApp panic recipients", "UPDATE panic_recipients SET enabled = 0 WHERE enabled != 0"),
)


def disarm(path: Path) -> list[tuple[str, int]]:
    if path.name in LIVE_NAMES:
        raise SystemExit(f"{path} looks like the live database; copy it first")
    done = []
    with sqlite3.connect(path) as db:
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        for label, sql in STEPS:
            table = sql.split("FROM ")[-1].split()[0] if "FROM" in sql else sql.split()[1]
            if table in tables:
                done.append((label, db.execute(sql).rowcount))
    return done


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("database", type=Path)
    args = parser.parse_args(argv)
    for label, count in disarm(args.database):
        sys.stdout.write(f"{label}: {count}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
