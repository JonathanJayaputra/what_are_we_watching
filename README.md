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

## Tests (venv)

```sh
py -3.12 -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt
.venv/Scripts/python -m pytest
```

Tests use SQLite and the in-memory channel layer (`config/settings_test.py`), so they don't need Docker.

## Notes

- Buttons use EB Garamond as a stand-in for Adobe Arabic. Swap it by pointing `--font-button` in `static/src/input.css` at the Adobe Fonts family.
- htmx, Alpine and SortableJS are vendored in `static/vendor`.
