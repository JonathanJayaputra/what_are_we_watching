"""The host's settings panel: defaults, choices and cleaning of submitted values.

Settings live in Room.settings (JSON). clean() never raises: anything missing or out of
range falls back to the default or is clamped, like ratings in the importer.
"""

CHOICES = {
    "missing": [
        ("ignore", "Ignore (average whoever rated it)"),
        ("predict", "Predict from people with similar taste"),
        ("predict_noisy", "Predict, with a bit of randomness"),
        ("ask", "Ask the room to rate"),
    ],
    "count_whom": [
        ("all", "Everyone in the file"),
        ("present", "Only people in the room"),
    ],
    "draw_method": [
        ("weighted", "Weighted by rating"),
        ("best", "Best first"),
        ("rank", "Weighted by rank"),
        ("random", "Pure random"),
    ],
    "rejected": [
        ("discard", "Discard"),
        ("return", "Return to the pool"),
    ],
    "show_on": [  # the first choice is the default
        ("host", "The host screen only (TV mode)"),
        ("everyone", "Everyone's phone"),
    ],
}

# name: (default, min, max) for numbers; default only for the rest
NUMBERS = {
    "time_hours": (12.0, 0.5, 168.0),
    "surprise": (1.5, 0.1, 5.0),  # temperature for weighted draws
    "pass_percent": (50, 1, 100),
    "vote_seconds": (30, 5, 600),
    "lockin_seconds": (5, 0, 60),
    "pitch_seconds": (30, 0, 120),  # a pitch stops the clock this long; 0 turns pitches off
    "min_votes": (0, 0, 99),  # fewer real ratings than this: the movie isn't ranked (drawn as if unrated)
}
BOOLEANS = {
    "series_in_order": True,
    "secret_ballot": False,
    "veto": False,
    "cycle_animation": True,
}

# Per franchise, the form posts "limit::<name>" (blank = no limit) and, when ticked,
# "start::<name>" (draw from the first film, in order). Every franchise posts its limit box,
# so a missing start box means unticked.
# The ratings columns section posts every column id as "rater_ids" and the ticked ones as
# "count_rater"; unticked columns are left out of the rankings.
LIMIT_PREFIX = "limit::"
START_PREFIX = "start::"
LIMIT_MAX = 99

DEFAULTS = {
    **{name: options[0][0] for name, options in CHOICES.items()},
    **{name: spec[0] for name, spec in NUMBERS.items()},
    **BOOLEANS,
}


def clean(data, current=None, checkboxes_present=True):
    """Merge submitted values over current settings (or defaults) and return a clean dict.

    data: a dict or QueryDict. Checkboxes that aren't ticked aren't submitted, so when
    checkboxes_present is True a missing boolean means False.
    """
    out = {**DEFAULTS, **(current or {})}
    for name, options in CHOICES.items():
        value = data.get(name)
        if value in {key for key, _ in options}:
            out[name] = value
    for name, (default, low, high) in NUMBERS.items():
        raw = data.get(name)
        if raw in (None, ""):
            continue
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        if value != value:  # NaN
            continue
        value = min(max(value, low), high)
        out[name] = int(round(value)) if isinstance(default, int) else round(value, 2)
    for name in BOOLEANS:
        if name in data:
            out[name] = str(data.get(name)).lower() in ("1", "true", "on", "yes")
        elif checkboxes_present:
            out[name] = False
    limits = dict((current or {}).get("franchise_limits") or {})
    starts = dict((current or {}).get("franchise_starts") or {})
    for key in data:
        if not key.startswith(LIMIT_PREFIX) or not key[len(LIMIT_PREFIX):]:
            continue
        name = key[len(LIMIT_PREFIX):][:255]
        starts[name] = START_PREFIX + name in data
        raw = str(data.get(key) or "").strip()
        try:
            value = float(raw) if raw else None
        except ValueError:
            continue
        if value is not None and value != value:  # NaN
            continue
        limits[name] = None if value is None else int(min(max(round(value), 1), LIMIT_MAX))
    excluded = list((current or {}).get("excluded_raters") or [])
    if "rater_ids" in data:
        listed = _ids(data, "rater_ids")
        counted = set(_ids(data, "count_rater"))
        excluded = sorted(set(excluded) - set(listed) | {i for i in listed if i not in counted})
    cleaned = {k: out[k] for k in DEFAULTS}  # drop unknown keys
    if limits:
        cleaned["franchise_limits"] = limits
    if starts:
        cleaned["franchise_starts"] = starts
    if excluded:
        cleaned["excluded_raters"] = excluded
    return cleaned


def _ids(data, key):
    values = data.getlist(key) if hasattr(data, "getlist") else data.get(key, [])
    if isinstance(values, (str, int)):
        values = [values]
    return [int(v) for v in values if str(v).isdigit()]
