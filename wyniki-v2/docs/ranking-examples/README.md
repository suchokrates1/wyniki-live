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
| A bonus tournament on top of the limit | Finals | | team championships |
| Fixed points for losing the first match | byes | | 1 point |
| Smallest field that counts | | 5 | 8 or 4 |
| Points for qualifying or a consolation draw added to the main draw | qualifying | one of them | both |
| Other points when the event is a round robin of the same tier | | | yes |
| Doubles as part of the sum | | 25% | juniors 50% |
| Deductions, and points brought from another ranking | | juniors | yes |
| Fewest results or points to be listed | 3 or 10 points | | |
| Equal points decided by results in the higher tiers | yes | | yes |
| Round of 128 | yes | | |

Until then `wta-singles-2025.json` counts the best 18 of all results, the closest the engine can get.
