# Ranking engine

`wyniki.services.ranking_engine` turns one list of finishes and one rules document into the
ranking payload that `ranking_validate.py` already accepts. The code knows no series: every
choice lives in the rules. A missing choice is refused. `as_of` is an argument. The same
input in any order gives the same payload.

This package does not read the database, store rules, or publish a ranking.

## From results to a ranking file

`services/ranking_results.py` turns a series' singles results into the engine's input, and
`scripts/compute_ranking.py` runs the whole path into a file for `scripts/publish_ranking.py`:

    python scripts/compute_ranking.py SERIES_ID rules.json --as-of 2026-12-31 --out ranking.json

Only tournaments that count for the series are read, never a simulation. A place is passed on
only when matches decided it (`placement_draws.py`): semifinal losers without a match for third
have a round and no place. Whoever advanced stood ahead in the group of whoever did not. A
consolation draw gives no place.

## In the admin panel

Turnieje → Ranking does the same without a file. The rules of a series are rows of
`ranking_rules`: every save adds one and the newest is in force. A preview stores nothing.
Publishing works the ranking out again and is refused when it differs from the preview
(`fingerprint`). Movement is measured against the last real publication for an earlier day.

## Rules document

`parse_rules(data)` returns a frozen object or raises `RulesError`. `RulesError.problems`
lists every fault, each with its path (`tiers.BIG.points.place[3]`). Unknown keys are faults.
Booleans are not numbers. NaN and infinity are refused.

| Key | Meaning |
|---|---|
| `format_version` | Must be `1`. |
| `window` | `{"type":"rolling","weeks":N}` or `{"type":"seasons","count":N}`. Rolling: `as_of - N*7 days < date <= as_of`, `N` at most 156. Seasons: calendar years `as_of.year-N+1` .. `as_of.year`, `N` at most 4, and `date <= as_of`. |
| `tiers` | Invented codes such as `BIG` and `SMALL`. Each has `label`, `points` (`round` and/or `place`), `best` (`N` or `null`), and optionally its own `sources` and the yearly limits below. |
| `sources` | Ordered list from `place`, `round`, `place_as_round`, `group_place`. The first source that gives a value decides. A place past the end of the place table gives `0`. |
| `group_places` | Required exactly when `group_place` is used. Example: `{"3": 12, "4": 16}`. |
| `best_total` | How many results may count after each tier's `best`. `null` for no limit. |
| `require_confirmed_class` | When true, an unconfirmed class gives no points. |
| `outside_class` | `none` or `own_category` for a draw that is not open to the player's class. |
| `unscored_finishers` | `keep_places` or `close_up`. Close-up changes only the place points are read from. |
| `class_change` | `separate` keeps points in the class that earned them. `carry` puts them in the newest class up to `as_of`. |
| `tie_break` | Ordered list from `best_result`, `more_tournaments`, `fewer_tournaments`, `latest_result`. May be empty. Remaining ties share a place. |

Three optional limits of a tier work on calendar years, each a whole number of at least 1:

- `best_per_year`: how many results of one year count.
- `home_best_per_year`: the same, only for tournaments in the player's own country. Results
  abroad are outside this limit. An unknown country counts as home, and is a problem only when
  that takes a result away.
- `events_per_country_year`: how many tournaments one country may have in a year. More is a
  problem to settle by hand; the points stay, because the engine cannot know which one counts.

They apply first, then `best`, then `best_total`.

Three more, also optional and per tier:

- `min_entries`: a draw with fewer players gives nobody points.
- `no_win`: `{"points": 1, "without_play": 0, "walkover_wins": true}`, fixed points for a player
  who won no match, in place of the round or place. `without_play` is for a player whose only
  matches were walkovers. Groups, the main draw and placement matches count, a consolation draw
  does not. A tournament without matches keeps the usual points and is named as a problem.
- `beyond_total`: when true, results of the tier count on top of `best_total`.

Points are numbers of at least 0 with at most two decimals, and they must not rise from a
better finish to a worse one. `place[0]` is first place. Rounds are `W`, `F`, `SF`, `QF`,
`R16`, `R32`, `R64`, `Q`.

## Invented example

```json
{
  "format_version": 1,
  "window": {"type": "rolling", "weeks": 52},
  "tiers": {
    "BIG": {
      "label": "Big events",
      "points": {"round": {"W": 90, "F": 70, "SF": 40, "QF": 20}, "place": [90, 70, 40, 20]},
      "best": 2
    },
    "SMALL": {
      "label": "Small events",
      "points": {"round": {"W": 40, "F": 20, "SF": 10}},
      "best": null
    }
  },
  "sources": ["place", "round"],
  "best_total": 4,
  "require_confirmed_class": true,
  "outside_class": "own_category",
  "unscored_finishers": "keep_places",
  "class_change": "separate",
  "tie_break": ["best_result", "latest_result"]
}
```

## Compute

`compute_ranking(results, rules, as_of, previous=None)` returns `RankingOutcome(payload, problems)`.
Each input row is a `PlayerResult` with a `Finish`. The payload always has the eight categories
`B1K` … `B4M`. A player with total 0 is left out. `problems` are sentences for finishes that
could not be scored; the rest of the ranking is still built.
