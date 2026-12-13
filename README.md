# Blind Tennis Live

**Open source.** Blind Tennis Live is a tournament platform for blind and visually impaired tennis. It gives players, coaches, families, and fans across Europe a way to follow a match, a draw, a schedule, and a player without depending on a sighted person to read the screen for them.

A live event is more than a score. Someone on court needs the next match, the classification, the court, and whether the start has moved. Someone at home needs the same facts, in their language, in a form a screen reader or a spoken announcement can carry. This project is that layer: public pages for the crowd, a tournament office for the people running the day, and an umpire app that feeds both.

Production: [blindtennis.app](https://blindtennis.app) · [score.vestmedia.pl](https://score.vestmedia.pl)

## What it covers

The public site is built so a result can be read, heard, or shared as a link.

- **Live courts.** Scores update over server-sent events. Each court says who is playing, who is serving, the game and set score, and whether a tie-break or super tie-break is on. An empty court is announced as no match, not as two placeholder names.
- **Draws.** Group tables, the main draw, consolation, and matches for specific places. A pin follows one player through the draws so a screen reader and a sighted reader see the same path.
- **Schedules.** The order of play for the day, including a court forecast when a match is likely to start earlier or later than printed. The page and the push notification use the same forecast, so they do not disagree.
- **Results and match statistics.** Finished matches by day, with the score and, when the umpire recorded them, point statistics: aces, double faults, winners, forced and unforced errors, first- and second-serve percentages, and points won.
- **Players.** A directory and a profile: country, sight class used by the tournament, medals, head-to-head records, the path through a draw, and past classifications. A name can be played aloud when a recording exists. Anyone can report a mistake on a profile.
- **Tournaments and series.** A list of events, entry lists, and series that group several tournaments (a tour) under one organizer account.
- **Shareable views.** A match, a court, a player, or a category has its own address. Courts can also be embedded, and an OBS overlay can show the score and statistics on a stream.

## Accessibility

Blind tennis is played by people who cannot use a visual scoreboard as the only source of truth. The interface is written for that.

- **Screen readers.** Names, countries, classifications, medals, and results have spoken labels. Decorative graphics are hidden. The television-style scoreboard is hidden from assistive technology; the same facts are available as links and text.
- **Spoken scores.** A court lector builds a short announcement (court, names, serve, points, set) and plays it on the court. Polish uses recorded lines; English, German, Italian, Spanish, French, and Lithuanian are spoken from the same score.
- **How a name is pronounced.** A profile can offer a clip of the player’s name, so a lector and the player agree on what is said.
- **Languages.** The public interface is in Polish, English, German, Italian, Spanish, French, and Lithuanian.
- **Theme.** Light and dark themes. Colour is not the only carrier of meaning; status is also in the wording. Text colours are chosen against WCAG contrast for body text.
- **Match reminders.** A player can subscribe to a push notification before their match, and to a notice when the forecast start moves earlier or later.

## Running a tournament

The same system is used by the desk and by the chair umpire. Those tools are separate from the public pages and sit behind a password or a court PIN.

| Surface | URL | Who uses it |
|---------|-----|-------------|
| Public site | `/` | Players and fans. A private event can require an access key. |
| Tournament office | `/office` | Draws, groups, the order of play, results, doubles, and a notice for players. |
| Organizer | `/organizer` | A series or a single event: players, settings, results, final places. |
| Admin | `/admin` | Courts and PINs, tournaments, the global player list, accounts, and the stream overlay. |
| Umpire (web) | `/umpire` | A tablet on court. Installs as an app, scores offline, and syncs when the network returns. |
| Stream overlay | `/overlay/<id>` | OBS and similar. No login; the layout comes from Admin. |

The office walks a day in order: starting groups, the format of each category, the schedule (including automatic scheduling), the group stage, then the knockout. Doubles are first-class: pairs, a group mode, and a team result. A director at the desk can push a court, names, a score, or the rules onto an umpire tablet that already has a match open.

Live scoring also has a native Android umpire app in a separate repository. It talks to the same API as the web umpire.

## Guides

The button-by-button guides for the public site, the office, and admin are in Polish, in [docs/przewodniki/](docs/przewodniki/). Open that folder as an Obsidian vault.

- [docs/przewodniki/00 - Biuro i strona publiczna.md](docs/przewodniki/00%20-%20Biuro%20i%20strona%20publiczna.md)
- Application code: [wyniki-v2/](wyniki-v2/)
- HTTP API, generated from the routes: [wyniki-v2/API.md](wyniki-v2/API.md) (`python scripts/api_doc.py`)
- Umpire tablet install: [wyniki-v2/docs/UMPIRE_PWA.md](wyniki-v2/docs/UMPIRE_PWA.md)
- Cursor / machines: [CURSOR.md](CURSOR.md)

## Stack

- Backend: Flask, SQLAlchemy, SQLite, in `wyniki-v2/`
- Frontend: Vite, Alpine.js, Tailwind CSS
- Live updates: server-sent events (`/api/stream`)
- Spoken scores: generated audio (ElevenLabs) plus stored name clips
- Deploy: Docker

## Local development

```bash
cd wyniki-v2
pip install -r requirements.txt
# copy ../.env.example to .env and fill it in
python app.py
```

Frontend, in another terminal:

```bash
cd wyniki-v2/frontend
npm install
npm run dev
```

## Testing

```bash
cd wyniki-v2
pytest
```

## Layout

```
wyniki-live/
├── docs/przewodniki/   # UI guides (Obsidian)
├── wyniki-v2/          # Flask app, frontend, API.md
└── CURSOR.md
```

## Security

- Admin, office, and organizer sessions use a bearer token kept in `sessionStorage` after a password login.
- Each court has a PIN for the umpire app.
- Production is served over HTTPS.

Secrets, server notes, and deploy runbooks stay out of git. See `.gitignore`.

## License

[Apache License 2.0](LICENSE). Copyright 2025–2026 Vest Media — Dawid Suchodolski.

You can use, modify, and run this software, including for a tournament. Changes you distribute stay under the same license. The patent grant in Apache 2.0 applies to contributions. See `NOTICE`.
