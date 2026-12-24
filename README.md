# What are we watching?

A webapp that helps a group pick movies for a long movie night. See [SPEC.md](SPEC.md).

## Run locally (Docker)

```sh
docker compose up --build      # web, Postgres 17, Redis 7, Tailwind watcher
```

Open http://localhost:8000. Code is mounted into the container: Django reloads and Tailwind rebuilds on save.

Create the one host account (there is no sign-up page):

```sh
docker compose exec web python manage.py createsuperuser
```

Optional: copy `.env.example` to `.env` to change passwords or add the tunnel hostname.

To try joining from a phone on the same Wi-Fi before the tunnel exists, add this PC's LAN address
(e.g. `192.168.1.20`) to `DJANGO_ALLOWED_HOSTS` in `.env`, restart `web`, and open
`http://192.168.1.20:8000/join/` on the phone. The host page shows the join link for the room.

To refill trailers that stopped playing (deleted, private, embedding off):

```sh
.venv/Scripts/python tools/enrich_sheet.py ranks.csv --recheck-trailers
```

## Convert the old sheet

```sh
.venv/Scripts/python tools/format_sheet.py ranks.csv movies.csv
```

Drops the bookkeeping columns (Column 1/2, Name, Total, Rank, ID), guesses franchise and franchise order from titles, and leaves image, blurb and trailer blank for you to fill in. Check the guessed franchises before uploading.

## Tests (venv)

```sh
py -3.12 -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt
.venv/Scripts/python -m pytest
```

Tests use SQLite and the in-memory channel layer (`config/settings_test.py`), so they don't need Docker.

## Notes

- Fonts: DM Mono (interface), Instrument Serif (movie titles) and Crimson Pro (blurbs), self-hosted in `static/fonts`. They're the `ui`, `title` and `serif` families in `tailwind.config.js`.
- htmx, Alpine and SortableJS are vendored in `static/vendor`.
