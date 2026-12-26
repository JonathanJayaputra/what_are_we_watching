# What are we watching? — spec

A webapp that helps a group pick movies for a long movie night or marathon. The host loads a ranked list, the room votes on drawn movies one at a time, and the night ends with a final lineup.

## Stack

Python 3.12 + Django 6.1.2, Channels 4.3 + Daphne 4.2, channels-redis, psycopg 3, PostgreSQL 17, Redis 7, htmx 2.0.4, Alpine 3.14.8, SortableJS 1.15.6, Tailwind 3.4.17, pytest-django. graphify is a dev tool for the code graph, not an app dependency.

- Python work happens in `.venv`.
- Runs in Docker (docker compose: web, postgres, redis) on the host machine, exposed through a Cloudflare tunnel. Develop and test locally first.

## Look

- Landing page follows `whatarewewatching.png`: dark brown background, logo (`wawwlogo.png`, white on transparent), two buttons.
- Page transitions: creating a room, entering one from the room list, and joining one (the landing page's buttons, the code and name forms) use the screen wash: the left bar's dark colour sweeps in from the left, the next page loads under it, and it pulls back to the right. Back in the lobby after the night (reset room), the page's contents (the movie list and start button, and the settings) rise from the bottom like "Now showing", while the bars and the wash stay put. On the main screen the lobby is swapped into the same page (no page load, so no blank frame or stutter); phones reload into it with the same rise.
- Background tabs: the night runs on time when its tab isn't showing (another tab selected, the window minimised). Timers move to a worker's clock, which browsers don't slow down, so the cycle, the vote clock, the verdict and their sounds carry on; when the tab shows again, its animations are moved on to where they would be. A phone that's locked or has the browser in the background is paused by the phone itself, and catches up when it comes back.
- Scrolling: pages stay one screen tall with their headings and buttons locked in place; only lists scroll, and no scroll bar is ever shown (the movie lists, the end screen, the settings bar, quick add, the people popup, "about the movie").
- Look: from the waww1/waww2 mockups. A wash from tan through mauve to near black behind every page, dark plum panels, straw and off-white type, mauve for quiet details. DM Mono (spaced out) for the interface, Instrument Serif for movie titles, Crimson Pro for blurbs (all free, self-hosted). Primary buttons are straw with dark text; yes and no are faded green and faded red.
- Frame: on a computer every page has a 4:3 middle (all the information) between two bars, plum on the left and dark on the right. Host screens fill the bars (back arrow or lineup on the left; room code and who's in the room on the right); a phone's pages opened on a computer put leave and the lineup on the left, the room code and your name on the right. On phones the bars go away, and nothing sits in a panel: everything is on the wash. The phone's draw page is exactly one screen tall, so it doesn't scroll (pull-to-refresh still works). Its title is always exactly two lines tall, so cut titles never move the clock and buttons.
- The main screen's middle scales as one 4:3 picture: on a window too narrow for a full-height 4:3 it shrinks and sits centered top to bottom, instead of squeezing.
- Main screen during the draw: the lineup down the left bar, a big poster, then the title. The title sits a little above the middle while the movies cycle, slides to the top when the pick lands to uncover the runtime and blurb, and slides back down over them once the vote is decided. Then "Has been voted" types out slowly, a beat, and IN or OUT lands with a small thud, with the number of yes votes under it. The runtime line is just the minutes.
- Voting: the vote page keeps its own centered layout (title, clock and count, yes/no, "stop the clock"); on a computer it sits in the 4:3 middle with the lineup in the left bar and the code and your name in the right bar, like the main screen. No number/runtime/series line under the title. The title stays hidden until the main screen's cycle has played (even if the page refetches mid-cycle). Once the vote is over, "thank you for voting" types out under the title (if you voted); the vote page never says IN or OUT, that's the main screen's moment. A movie that passed joins the lineup lists (main screen and vote page) only once IN has landed on the main screen, and types in there; the lists are right-aligned, so it grows leftwards from the right end. A list long enough to scroll scrolls to it as it types in; otherwise the lists keep their place when the page redraws (they open at the newest). The vote page's lineup total reads "2 movies · 3h 15m" (count and running time), and like the main screen's "time left" it changes when the movie joins, not before. During the cycle each cut title takes the real title's place and sizes it; a cut without a poster shows an empty frame.
- Sound (main screen only; phones stay quiet): a wheel's peg click on every cut of the cycle animation, fading as the cuts slow, an angelic "aah" (a shimmering choir-like chord) when it lands on the pick, a soft, muffled typewriter key for each second the vote clock counts down (not before voting opens, nor while paused; switched off for now), a typewriter key for each letter as "Has been voted" types out (a much softer, muffled one for a movie typing into the lineup is there but switched off for now), a military ta-da fanfare when IN lands and one taiko drum hit for OUT. The "aah" is made in the browser (Web Audio); the rest are recordings, credited in the README. Everything is kept gentle: a bit quiet, with the harsh top end rolled off. A speaker button in the bottom-right corner of the main screen, to the left of the people list and level with its last line (so it stays at the foot of the screen however many join), mutes it, remembered on that computer. Hovering it (or focusing it) opens a volume slider going up from it: a thin line with an empty circle on it, dragged or clicked (arrow keys work too), and a tick plays at the new level when you let go. Halfway, the default, is the level the sounds were tuned at; the top is four times as loud (gain follows the square of the slider; the cycle ticks and the "aah" follow the same curve up to halfway (a quarter as loud at 25%), then rise in a straight line to three times as loud at the top instead of four; and a soft clipper rounds off peaks over 0.9 so the loudest end doesn't distort harshly; nothing at the default level is changed). The slider's hit area is wider and taller than the drawn line. Also remembered on that computer. Browsers only allow sound once the page has been clicked; until then the speaker is dimmed. "Start the show" doesn't load a new page: the lobby already has the sound files, and the draw screen is swapped into the same page, so the click that started the show also lets the first draw's ticks and "aah" play. On screen, the left bar's dark colour comes in from the left over the movie list and settings (the room code, the people and the speaker stay on top) and exits to the right as the first cycle starts, while the time left, + quick add and end the night slide up from the bottom of the lineup bar. The first draw then keeps cycling, at a steady pace, until the host presses space (or clicks "space to stop" under the title); it slows down and lands 3.5 s later, and the vote runs from there. Meanwhile nothing opens or closes, and phones cycle too. Later draws cycle and land by themselves. (Only with the cycle animation on.)
- **Space bar (main screen):** does what comes next: lands the first draw's cycle, pauses or resumes the vote clock (during a pitch, the pitch's own timer), and after the verdict draws the next movie. While a cycle is landing it does nothing (the clock can't be paused before the vote opens). It does nothing while typing in a box or with quick add open.
- **Score on the main screen:** once a pick lands, its score from the ratings (as in the movie list) shows as five stars at the right of the runtime line: the score out of ten, filled to the fraction (8.5 lights four and a quarter stars). The speaker (and its volume slider) shows in the lobby too.
- Joiners will mostly be on phones: mobile-first layouts for everything a joiner sees.

## Landing

Two buttons: **Create room** (replaces "log in" in the mockup) and **Join room**.

## Accounts

- Create room requires logging in. Only the owner has an account: no sign-up page; the account is made once with `manage.py createsuperuser`.
- Before exposing it through the tunnel: HTTPS (the tunnel provides it), rate-limited login, `ALLOWED_HOSTS` / `CSRF_TRUSTED_ORIGINS` set for the tunnel domain.

## Rooms

- Creating a room gives it a 4-letter join code: letters only, no offensive words, unique among open rooms, expires when the room closes.
- Join room asks for the code, then a display name (1–30 characters, unique in the room ignoring case). The host page shows a direct join link (`/join/ABCD/`) that skips the code step.
- A joiner reconnects automatically from the same browser (session cookie) if their phone sleeps or drops. A "Reconnecting…" bar shows while the connection is down.
- A joiner can leave (frees their name and column); the host can remove anyone.
- **In the room** means at least one page of theirs is connected right now. The host sees everyone who joined, with a dot for here/away.

## Movie list upload

The host uploads a CSV, TSV, .xlsx, or rows pasted straight from a spreadsheet.

| Column | Required | Notes |
|---|---|---|
| movie | yes | title |
| runtime | yes | `2h 15m`, `2:15`, `135`, `135 min`, `2.25` (same parser as the notebook) |
| franchise | no | series name; blank = standalone |
| franchise_order | no | position within the series (1, 2, 3…) |
| franchise_limit | no | most films to draw from that franchise; put it on any of its rows (the smallest wins); blank = no limit |
| image | no | image URL |
| blurb | no | short description |
| selected | no | `yes` (or y, 1, x, ✓) selects the movie: it's in from the start, in sheet order, while it fits in the time; the ones that don't fit are named in the upload report. The list export writes this column. |
| *anything else* | no | a person's ratings, one column per person |

Ratings are 1–10 inclusive. Never error on a bad value:
- out of range is clamped (0 → 1, 11 → 10)
- decimals are allowed
- non-numbers (`idk`, `-`) become blank

Rows without a title or a readable runtime are skipped and listed back to the host.

### Formatter

A standalone script converts the current sheet (`ranks.csv` layout: Movie, Runtime, Column 1, person columns, Name, Column 2, Total, Rank, ID) to the layout above:
- drops the bookkeeping columns
- guesses franchise and franchise_order from titles (Shrek, Shrek 2, Shrek the Third…) for the host to check
- leaves image and blurb blank
- reports rows missing a runtime or ratings
- when rebuilding into an existing file, keeps that file's franchise, franchise_order and franchise_limit for titles it already has (hand fixes survive); `--fresh` guesses again

## Host view (before the draw)

Scrollable movie list with each movie's current rank, centered in the 4:3 middle, with "Start the show" centered under it, always on screen. The settings sit in the right bar between the room code and "in room", scrolling on their own. Rankings update live as settings change.

- **Take off the list:** the × on a movie row, after a confirmation. The movie keeps its ratings and can be put back from quick add.
- **Quick add:** a searchable grid of posters. It holds movies taken off this list, movies from the host's other lists (copied with their franchise), and, for searches of 3+ letters, films on Wikipedia with poster, blurb, and runtime from Wikidata. When Wikidata has no runtime the host types one in. Searches are cached for a day; if Wikipedia is busy or down the grid says so and the rest still works.
- **Select:** the + next to a movie row's × selects it: it's in from the start (no draw, no vote), if it fits in the time available. It then shows a gold ✓, and clicking that unselects it. The list's heading adds "2 selected (3h 15m)"; joiners' lists mark those movies "selected". Selected movies count against the time like any other and are never drawn. Taking a movie off the list unselects it too.
- **File row:** browse and the picked file's name on the left; the list loaded now (its file name) right-justified at the end of that row.
- **Export:** next to "+ quick add", downloads the list as a sheet (movie, runtime, franchise, order, limit, image, blurb, each person's ratings, and a "selected" column). Browsing it back in restores the list and its selection.
- **Deselect all:** after "N selected" in the heading, after a confirmation.
- **Sort:** at the right end of the heading, a button that cycles rank (#), title (AZ), sheet order (a little spreadsheet icon) and runtime (a clock), and next to it three bars (short to long, or long to short) that flip it ascending or descending. Titles sort with numbers in order ("2" before "10"). Ties keep sheet order; unrated movies stay last. Remembered on that device and kept when the list redraws. Rank and score show in every order. Runtime (a little clock icon) sorts shortest first. Joiners get the same buttons without rank (sheet order, AZ and runtime), since they don't see ranks.
- **Greyed movies:** titles that can't be drawn, given what's selected and the rules (too long for the time left, or their franchise limit is reached), are greyed on the host's and joiners' lists, and the heading reads "12 movies available (from 20)" instead of "20 movies". Series order ("from #1") only decides which film comes first, so it greys nothing. A greyed movie can still be selected by hand if it fits.
- All three are lobby-only: the list is locked once the draw starts.

### Settings

**Ratings**
- **Missing ratings:** Ask the room to rate / Predict from people with similar taste (cosine similarity) / Predict, with a bit of randomness / Ignore (average whoever rated it)
- **Whose ratings count:** Everyone in the file / Only people in the room
- **Min. ratings to be ranked:** default 0. A movie with fewer real ratings than this isn't ranked: it goes to the bottom with no rank, its score shown dimmed, and it's drawn as if unrated.
- **Rating columns:** one checkbox per ratings column in the sheet; an unticked column is left out of the rankings and of predictions. A new upload ticks them all again.

**Lineup**
- **Time available:** hours and minutes
- **How movies are drawn:** Best first / Weighted by rating, with a "surprise me" slider (temperature) / Weighted by rank / Pure random
- **Watch picked films in series order:** films picked from one series are watched in series order in the final lineup.
- **Per franchise** (collapsible "franchises" section), reset to the sheet by a new upload:
  - **From #1:** only offer the next unpicked film of the series, starting at the first. Off (the default): any of its films can come up.
  - **Max:** the most films to draw from it. Starts from the sheet's franchise_limit; the host can change or clear it.

**Voting**
- **Votes needed to pass:** %
- **Time to vote:** seconds
- **Lock-in countdown:** seconds, default 5
- **Secret ballot:** hide who voted what
- **Rejected movies:** Discard (default) / Return to the pool
- **Any No vetoes:** optional, for small groups

**Display**
- **Show picks on:** The host screen only (stream mode, the default) / Everyone's phone (individual mode). In stream mode phones show just the title, runtime, clock and vote buttons, centered.
- **Cycle animation before reveal:** rapid hard cuts (smash cuts) between remaining movies that slow down and land on the pick, including the first pick

**Start the show** is the main button, not a setting. Once the draw starts, the movie list and settings are locked.

### Claiming names

When joining, "Are you in the ratings sheet?" lists the unclaimed CSV ratings columns. Each column can be claimed once; leaving the name blank uses the column's name. "Only people in the room" counts the columns claimed by people connected now (everyone, until someone is). With "Ask the room to rate", each person who claimed a column gets a "rate what you haven't" list on their phone: the movies their column has no sheet rating for, each with 1–10 buttons and "haven't seen it". Answers save instantly, can be changed, and never overwrite the sheet. The host sees progress ("4/12") next to each name and the ranking updates live. Gaps nobody has answered are ignored. Unclaimed columns keep their ratings or get predicted. Open question: can someone with no column add one?

## Joiner view (before the draw)

Mobile-first, and like the main screen before the show (everything on the wash, no panels): exactly one screen tall, with the header and "waiting for the host to start the show" locked at the top and a scrollable list of all loaded movies in sheet order (their name is in the right bar on a computer), without ranks or scores (tap a movie for its blurb). The list refreshes when the host uploads a new one.

## The draw

1. The host starts a draw. One movie is drawn from the movies still available, by the chosen method. Only movies that fit in the remaining time are eligible, so the lineup never runs over.
2. The pick's main panel shows poster, title, runtime, the clock and the vote count, and never scrolls: the poster shrinks to make room. The blurb is in its own "about the movie" section, collapsed for each new pick and on screen through the cycle animation (it can be opened once the pick is revealed), so the poster keeps its size from the cycle to the reveal: on every phone (individual mode) or on the host screen only (stream mode). Browsers only allow muted autoplay.
3. Whatever is expanded (that panel, movie rows, the phone lineup) stays expanded when the page refreshes itself or a button is pressed.

## Voting

- **Who votes:** everyone connected when the movie is revealed. Late joiners wait for the next movie. A dropped connection counts as abstaining.
- **The host:** votes from their own screen in individual mode. In stream mode the host screen is the TV, and the host joins on a phone like everyone else.
- **Pass rule:** Yes ÷ (Yes + No) ≥ threshold. Abstentions don't count; exactly on the threshold passes; no votes at all fails.
- **Timing:** voting ends when the timer runs out or everyone has voted, whichever comes first.
  - Everyone voted: the lock-in countdown runs (shown on the stream). Votes can change during it, but changes don't restart it.
  - Timer ran out: non-voters abstain, voting closes immediately, no lock-in.
- **During the vote:** the tally is hidden; everyone sees progress ("4 of 7 voted").
- **Result:** a passed movie joins the lineup. The stream shows the split: counts only with a secret ballot, names under Yes and No otherwise. A rejected movie is discarded or returned to the pool, per settings.
- **Host overrides:** none: the room decides. The host can still edit the lineup by hand (below).
- The host starts the next draw manually, and can end the night at any point; a movie still being voted on is set aside. On the main screen the end happens in place (no page load): the controls under the lineup (time left, + quick add, end the night) fold away while the end screen rises in.
- **Pitch:** anyone voting on the movie can tap "stop the clock 30s" once per movie (the pitching banner then takes that button's place) to stop the clock for the pitch length (setting, default 30 s; 0 turns pitches off). The main screen shows a white popup with only "Sam is pitching", the countdown and a "pause timer" button under it (the only thing in the popup that takes clicks): it stops the pitch's countdown until "resume timer", and the pitch then gets the time it had left; phones show "paused" meanwhile; others' phones show an outlined banner with the countdown; the person pitching gets a "That's all 0:21" button (with the pitch's countdown; same size and place as "stop the clock") to finish early. The vote timer stays visible, shown as paused. One pitch at a time, not while the host has paused. Voting stays open during a pitch. When it ends the clock restarts by itself, later by the pitch length; if everyone had already voted, the lock-in starts over in full so people can change their minds after hearing it. The host can end a pitch early.
- **Pause:** the host can pause the vote timer. Votes still count but nothing closes, including the lock-in; on resume every deadline moves later by the time spent paused. Phones show "paused" with the clock stopped.
- The host's controls (pause, draw next, end the night) sit in a bar under the stage, always on screen.
- **Editing the lineup by hand** (during the draw and after the night ends): "+ quick add" opens quick add in lineup mode. It lists the pool first (with time left; too-long movies are marked), then movies taken off the list, other lists and Wikipedia. Adding puts the movie straight into the lineup with no draw or vote, if it fits. It never interrupts a vote in progress. The × to the right of a lineup movie on the main screen (after a confirmation) takes it out: a drawn movie is set aside for the night, a hand-added one is simply removed. The six-dot grip to the left of each movie on the main screen drags it to a new place (a focused grip also moves with the arrow keys). Once the host has reordered, that order is the watch order (series order no longer applies) and movies that join later go to the end. The history marks hand-added movies "added by the host".
- **Drawing methods** follow the notebook: z-scored ratings divided by the "surprise me" temperature plus Gumbel noise (weighted by rating), the same on rank (weighted by rank), the best score (best first), or uniform (pure random). Unrated movies count as average.
- Deadlines are resolved lazily: the first vote or page refresh after a timer or lock-in runs out decides the movie. Each page refreshes itself when its countdown ends.

## End of the night

When no eligible movies remain (none left, all skipped or set aside, none that fit in the remaining time, or the rest ruled out by franchise limits), the night ends by itself, even if time is left: on the main screen, once the last verdict has landed and the movie has joined the lineup, the next arrow (hidden then: there's nothing to draw) presses itself a few seconds later and the end screen comes up. (If selected movies leave nothing drawable, "start the show" goes straight there.) The final lineup (headed "Now showing") rises from the bottom of the screen (once per night on each device; after that it just appears) and is shown to the stream and every joiner as a scrollable list, with the heading and totals locked at the top and the host's buttons (download selected, download history, reset room, reset, import, close room) at the foot. Watch order is pick order (or the host's, if they dragged the lineup), except that with "watch picked films in series order" each series' films are put in order within the slots they hold. The host can download two CSV files as a memento: the lineup (position, movie, runtime, when it starts counting from the start of the marathon, franchise) and the session history (every draw, its result, whether the host decided it, yes/no counts, and who voted what unless it was a secret ballot).

Afterwards the host can **reset the room** (tonight's draws are cleared; people and ratings stay), **reset, import** (the same, but tonight's lineup comes back selected in the lobby, in its watch order, ready for another show) or **close room** (everyone is sent out and the code can be reused). Open rooms can also be closed from the room list.

## Still open

- Claiming names: confirm the assumption above.
- Named Cloudflare tunnel (stable URL, needs a domain on Cloudflare) vs quick tunnel (random URL).
