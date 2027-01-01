"""Publish a ranking file for one series. Dry run unless --apply is given.

    python scripts/publish_ranking.py SERIES_ID ranking.json
    python scripts/publish_ranking.py SERIES_ID ranking.json --apply
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Publish a series ranking from a JSON file.")
    parser.add_argument("series_id", type=int)
    parser.add_argument("ranking_file", type=Path)
    parser.add_argument("--apply", action="store_true", help="write the ranking; without this flag nothing is stored")
    args = parser.parse_args(argv)

    sys.path.insert(0, str(ROOT))
    from wyniki.database.published_rankings import insert_published_ranking
    from wyniki.services.ranking_validate import validate_ranking_file

    try:
        data = _load(args.ranking_file)
    except (OSError, json.JSONDecodeError) as exc:
        print(f"cannot read {args.ranking_file}: {exc}")
        return 1

    meta, errors = validate_ranking_file(args.series_id, data)
    if errors:
        print("the ranking file cannot be published:")
        for item in errors:
            print(f"- {item}")
        return 1

    payload = meta["payload"]
    categories = payload["categories"]
    rows = sum(len(item.get("rows") or []) for item in categories)
    print(
        f"series {args.series_id}: as of {meta['as_of']}, "
        f"{len(categories)} categories, {rows} rows, sample={meta['is_sample']}"
    )
    if not args.apply:
        print("dry run: nothing written. Pass --apply to store this ranking.")
        return 0

    ranking_id = insert_published_ranking(
        args.series_id, meta["as_of"], payload, is_sample=meta["is_sample"]
    )
    print(f"stored ranking {ranking_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
