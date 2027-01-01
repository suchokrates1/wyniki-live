"""Compute a series ranking from its results and a rules file. Writes a file, never the database.

    python scripts/compute_ranking.py SERIES_ID rules.json --as-of 2026-12-31 --out ranking.json
    python scripts/publish_ranking.py SERIES_ID ranking.json

The rules file holds a tour's own points, so keep it out of the repository.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compute a series ranking into a JSON file.")
    parser.add_argument("series_id", type=int)
    parser.add_argument("rules_file", type=Path)
    parser.add_argument("--as-of", type=date.fromisoformat, required=True, help="the day of the ranking, YYYY-MM-DD")
    parser.add_argument("--out", type=Path, required=True, help="where to write the ranking file")
    parser.add_argument("--sample", action="store_true", help="mark it as sample data on the page")
    args = parser.parse_args(argv)

    sys.path.insert(0, str(ROOT))
    from wyniki.services.ranking_draft import draft_ranking
    from wyniki.services.ranking_engine import RulesError, parse_rules

    try:
        rules = parse_rules(json.loads(args.rules_file.read_text(encoding="utf-8")))
    except (OSError, json.JSONDecodeError) as exc:
        print(f"cannot read {args.rules_file}: {exc}")
        return 1
    except RulesError as exc:
        print("the rules cannot be used:")
        for item in exc.problems:
            print(f"- {item}")
        return 1
    draft = draft_ranking(args.series_id, rules, args.as_of, is_sample=args.sample)
    if draft is None:
        print(f"series {args.series_id} does not exist")
        return 1

    for item in draft.problems:
        print(f"- {item}")
    args.out.write_text(json.dumps(draft.document, ensure_ascii=False, indent=1), encoding="utf-8")
    rows = sum(len(category["rows"]) for category in draft.document["categories"])
    print(f"series {args.series_id}: {draft.result_count} results, {rows} ranked rows, written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
