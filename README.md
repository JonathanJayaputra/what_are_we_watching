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

Optional: copy `.env.example` to `.env` to change the dev passwords or add hosts.

To try joining from a phone on the same Wi-Fi before the tunnel exists, add this PC's LAN address
(e.g. `192.168.1.20`) to `DJANGO_ALLOWED_HOSTS` in `.env`, restart `web`, and open
`http://192.168.1.20:8000/join/` on the phone. The host page shows the join link for the room.

To fill in posters and blurbs from Wikipedia (only blank cells are filled):

```sh
.venv/Scripts/python tools/enrich_sheet.py ranks.csv
```

## Put it online (Cloudflare tunnel)

`docker-compose.tunnel.yml` runs the site for real: debug off, Daphne, its own Postgres and Redis,
and `cloudflared`, which connects out to Cloudflare. No port is opened on this PC or the router; the
tunnel is the only way in. It's a separate stack from the dev one (its own containers and
database), so both can run at once.

You need a Cloudflare account and a domain whose DNS is on Cloudflare.

1. **Make the tunnel.** Cloudflare dashboard → Zero Trust → Networks → Tunnels → Create a tunnel →
   Cloudflared. Name it, pick Docker as the environment, and copy the token from the install
   command it shows (the long string after `--token`). Don't run that command; the compose file
   runs cloudflared for you.
2. **Give it a hostname.** In the tunnel's Public Hostname step, pick a subdomain and your domain
   (e.g. `waww.example.com`). Service type **HTTP**, URL **`web:8000`**.
3. **Fill in the settings.** Copy `.env.tunnel.example` to `.env.tunnel` (gitignored) and fill in
   the secret key, a database password, the hostname from step 2 and the token. Keep these out of
   `.env`: the dev stack reads that one.
4. **Start it.**

   ```sh
   docker compose -f docker-compose.tunnel.yml --env-file .env.tunnel up -d --build
   ```

5. **Make your host account.** This is a fresh database, so the dev account isn't in it:

   ```sh
   docker compose -f docker-compose.tunnel.yml --env-file .env.tunnel exec web python manage.py createsuperuser
   ```

Open `https://waww.example.com`, log in, create a room and upload the movie list as usual.

To update after pulling new code, run the `up -d --build` command again. Logs:
`docker compose -f docker-compose.tunnel.yml logs -f web`. To stop it: the same file with `down`
(the database is kept in a volume, so it survives).

Worth turning on in Cloudflare:

- **SSL/TLS → Edge Certificates → Always Use HTTPS**, so nobody ends up on plain http.
- **Zero Trust → Access**: an application covering `waww.example.com/accounts` and
  `waww.example.com/admin` that only lets your email in. Only you ever log in; guests join rooms
  without an account, so this hides the login page from everyone else without getting in their way.

## Convert the old sheet

```sh
.venv/Scripts/python tools/format_sheet.py ranks.csv movies.csv
```

Drops the bookkeeping columns (Column 1/2, Name, Total, Rank, ID), guesses franchise and franchise order from titles, and leaves image and blurb blank for you to fill in (`enrich_sheet.py` does it from Wikipedia). An old trailer column is dropped. Check the guessed franchises before uploading.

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
- Sounds (`static/js/sound.js`, files in `static/sounds/`): the "aah" is generated in the browser; the rest are recordings from Freesound and Pixabay.
  - `tick.mp3` (the cycle's ticks): one click from "[Wheel Spin Click Slow Down.wav](https://freesound.org/people/pooky1/sounds/398235/)" by pooky1, CC0.
  - `type.mp3` (each letter typed on the main screen, and, muffled, each second of the vote clock): the strike of "[Typewriter - single key - type 1.wav](https://freesound.org/people/yottasounds/sounds/380138/)" by yottasounds, CC0.
  - `in-tada.mp3` (IN): "[Tada military 3](https://pixabay.com/sound-effects/film-special-effects-tada-military-3-183975/)" by floraphonic, under the Pixabay Content License (free to use, no credit required).
  - `out-taiko.mp3` (OUT): adapted from "[TAIKO DRUM 001.wav](https://freesound.org/people/sandyrb/sounds/82712/)" by sandyrb, licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/): the sub-bass is trimmed, the drum's body lifted and the peak limited so it plays loud on small speakers.
