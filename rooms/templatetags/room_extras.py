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
