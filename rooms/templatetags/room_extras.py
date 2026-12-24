import json

from django import template

register = template.Library()


@register.filter
def runtime(minutes):
    """135 -> "2h 15m"; 45 -> "45m"."""
    h, m = divmod(int(minutes or 0), 60)
    return f"{h}h {m:02d}m" if h else f"{m}m"


@register.filter
def json_attr(value):
    """JSON for an Alpine x-data attribute. Not marked safe: autoescaping turns quotes into
    entities, which the browser turns back into quotes when it reads the attribute."""
    return json.dumps(value)


@register.simple_tag
def asset(path):
    """A static URL with the file's modification time on it, so browsers fetch the new copy
    after it changes instead of reusing a cached one."""
    import os

    from django.contrib.staticfiles import finders
    from django.templatetags.static import static

    found = finders.find(path)
    return f"{static(path)}?v={int(os.path.getmtime(found))}" if found else static(path)


# The main screen's title size by length (see .tv-title-* in input.css and titleSize in stage.js),
# so long titles fit the title column instead of running out of it.
@register.filter
def title_size(title):
    n = len(title or "")
    return "tv-title-1" if n <= 24 else "tv-title-2" if n <= 40 else "tv-title-3"


@register.filter
def short(name):
    """A name cut to its first four letters, for the main screen ("Jonathan" -> "Jona")."""
    return (name or "").strip()[:4]


@register.simple_tag
def verdict(pick):
    """The main screen's verdict in three parts, so the word can land on its own after the lead
    types out: {"lead": "Has been voted ", "word": "IN", "tail": ", back in the pool"}."""
    if pick.status == "skipped":
        return {"lead": "Was ", "word": "skipped", "tail": ""}
    word = "IN" if pick.status == "passed" else "OUT"
    lead = "Was put " if pick.decided_by_host else "Has been voted "
    tail = " by the host" if pick.decided_by_host else ""
    if pick.status == "rejected" and pick.returned:
        tail += ", back in the pool"
    return {"lead": lead, "word": word, "tail": tail}


@register.simple_tag
def preselected(room):
    """The lineup as it stands before the show (movies the host preselected in the lobby):
    {"ids": set of movie ids, "count": n, "minutes": total}. Used by the lobby's movie list."""
    from rooms.models import Pick
    picks = Pick.objects.filter(room=room, status=Pick.PASSED).select_related("movie")
    movies = [p.movie for p in picks]
    return {"ids": {m.pk for m in movies}, "count": len(movies), "minutes": sum(m.runtime_minutes or 0 for m in movies)}
