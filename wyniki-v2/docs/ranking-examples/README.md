# Rules of known tennis rankings

Singles rules of three public rankings, written as rules documents for the ranking engine. They
test that one engine can hold different systems, and they can be loaded in the admin panel
(Turnieje → Ranking → Wczytaj z pliku). None of them is the whole official system.

| File | Source |
|---|---|
| `wta-singles-2025.json` | WTA Rulebook 2025, section VIII; the 2026 page of the WTA shows the same points |
| `lta-open-singles.json` | LTA rankings pages and the Open individual points table (April 2020, still the linked one) |
| `pzt-singles-2026.json` | Regulamin Turniejowy PZT 2026, chapter VI, adults, knockout table |

## What a file cannot say yet

| Missing | WTA | LTA | PZT |
|---|---|---|---|
| A tier's surplus results may still count in a shared pool ("best 6 of these, then best 7 of the rest") | yes | | |
| A result that must count even when it is poor or zero | yes | | |
| Points for each match won, which the bonus tournaments use | Finals | | team championships |
| Points for qualifying or a consolation draw added to the main draw | qualifying | one of them | both |
| Other points when the event is a round robin of the same tier | | | yes |
| Doubles as part of the sum | | 25% | juniors 50% |
| Deductions, and points brought from another ranking | | juniors | yes |
| Fewest results or points to be listed | 3 or 10 points | | |
| Equal points decided by results in the higher tiers | yes | | yes |
| Round of 128 | yes | | |

Until then `wta-singles-2025.json` counts the best 18 of all results, the closest the engine can get.

## What was simplified

- PZT gives 1 point for a first match won by walkover in ranks 5 to 7 and treats the next ones as
  wins; here none of them is a win. A smallest field of 8 is written for ranks 2 and 3, of 4 for 4 and 5.
- The WTA pays first-round points for a first match lost after a bye: `no_win` says it.
