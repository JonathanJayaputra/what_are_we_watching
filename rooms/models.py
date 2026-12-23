import re
import secrets
import string

from django.conf import settings
from django.db import models
from django.db.models import Q

CODE_LETTERS = string.ascii_uppercase
# Codes never handed out. Not exhaustive; just the obvious ones.
BLOCKED_CODES = {
    "ANAL", "ANUS", "ARSE", "BOOB", "BUTT", "CLIT", "COCK", "COON", "CRAP", "CUMS", "CUNT",
    "DAMN", "DICK", "DIKE", "DYKE", "FAGS", "FUCK", "GOOK", "HELL", "HOMO", "JISM", "JIZZ",
    "KIKE", "KILL", "NAZI", "PISS", "POOP", "PORN", "PUBE", "RAPE", "SEXY", "SHAT", "SHIT",
    "SLUT", "SPIC", "TITS", "TURD", "TWAT", "WANK", "WHOR",
}


def new_code():
    """A random 4-letter code not used by any open room."""
    while True:
        code = "".join(secrets.choice(CODE_LETTERS) for _ in range(4))
        if code not in BLOCKED_CODES and not Room.objects.filter(code=code, closed_at__isnull=True).exists():
            return code


_YOUTUBE_ID = re.compile(
    r"(?:youtube(?:-nocookie)?\.com/(?:watch\?(?:.*&)?v=|embed/|shorts/|live/)|youtu\.be/)([\w-]{11})")
_YOUTUBE_LIST = re.compile(r"youtube\.com/(?:playlist|watch)\?(?:.*&)?list=([\w-]+)")


def youtube_embed(url):
    """YouTube watch/short/playlist link -> embed URL; anything else -> ''."""
    url = url or ""
    if m := _YOUTUBE_ID.search(url):
        return f"https://www.youtube-nocookie.com/embed/{m[1]}"
    if m := _YOUTUBE_LIST.search(url):
        return f"https://www.youtube-nocookie.com/embed/videoseries?list={m[1]}"
    return ""


class Room(models.Model):
    code = models.CharField(max_length=4, db_index=True)
    host = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="rooms")
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    source_name = models.CharField(max_length=255, blank=True)  # uploaded file name, for the host
    settings = models.JSONField(default=dict, blank=True)  # see room_settings.py

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=["code"], condition=Q(closed_at__isnull=True), name="unique_open_room_code"
            )
        ]

    def __str__(self):
        return self.code

    @property
    def options(self):
        """Settings with defaults filled in."""
        from .room_settings import clean

        return clean({}, self.settings, checkboxes_present=False)


class Rater(models.Model):
    """A ratings column from the uploaded sheet."""

    room = models.ForeignKey(Room, on_delete=models.CASCADE, related_name="raters")
    name = models.CharField(max_length=100)
    position = models.PositiveIntegerField()

    class Meta:
        ordering = ["position"]
        constraints = [models.UniqueConstraint(fields=["room", "name"], name="unique_rater_per_room")]

    def __str__(self):
        return self.name


class Movie(models.Model):
    room = models.ForeignKey(Room, on_delete=models.CASCADE, related_name="movies")
    position = models.PositiveIntegerField()  # row order in the sheet
    title = models.CharField(max_length=255)
    runtime_minutes = models.PositiveIntegerField()
    franchise = models.CharField(max_length=255, blank=True)
    franchise_order = models.PositiveIntegerField(null=True, blank=True)
    # Most films to draw from this franchise, from the sheet; the host can override it.
    franchise_limit = models.PositiveIntegerField(null=True, blank=True)
    image = models.URLField(max_length=1000, blank=True)
    blurb = models.TextField(blank=True)
    trailer = models.URLField(max_length=1000, blank=True)

    class Meta:
        ordering = ["position"]

    def __str__(self):
        return self.title

    @property
    def trailer_embed(self):
        """A youtube-nocookie embed URL for a YouTube trailer link, else ''."""
        return youtube_embed(self.trailer)

    @property
    def runtime_display(self):
        h, m = divmod(self.runtime_minutes, 60)
        return f"{h}h {m:02d}m" if h else f"{m}m"


class Rating(models.Model):
    movie = models.ForeignKey(Movie, on_delete=models.CASCADE, related_name="ratings")
    rater = models.ForeignKey(Rater, on_delete=models.CASCADE, related_name="ratings")
    value = models.FloatField()  # 1..10

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["movie", "rater"], name="unique_rating"),
            models.CheckConstraint(
                condition=Q(value__gte=1) & Q(value__lte=10), name="rating_in_range"
            ),
        ]
