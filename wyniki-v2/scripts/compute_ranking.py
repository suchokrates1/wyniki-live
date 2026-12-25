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
    from wyniki.database.published_rankings import newest_published_ranking
    from wyniki.database.ranking_inputs import counting_tournament_ids, provisional_player_ids
    from wyniki.database.series_export import load_series_export
    from wyniki.services.ranking_engine import RulesError, compute_ranking, parse_rules
    from wyniki.services.ranking_results import results_of_series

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
    loaded = load_series_export(args.series_id)
    if loaded is None:
        print(f"series {args.series_id} does not exist")
        return 1

    results, problems = results_of_series(loaded, counting_tournament_ids(args.series_id), provisional_player_ids())
    newest = newest_published_ranking(args.series_id)
    # movement is measured against a real ranking, or sample against nothing
    previous = newest["payload"] if newest and not newest["is_sample"] and not args.sample else None
    outcome = compute_ranking(results, rules, args.as_of, previous)
    for item in [*problems, *outcome.problems]:
        print(f"- {item}")
    document = {"as_of": args.as_of.isoformat(), "is_sample": args.sample, **outcome.payload}
    args.out.write_text(json.dumps(document, ensure_ascii=False, indent=1), encoding="utf-8")
    rows = sum(len(category["rows"]) for category in outcome.payload["categories"])
    print(f"series {args.series_id}: {len(results)} results, {rows} ranked rows, written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
