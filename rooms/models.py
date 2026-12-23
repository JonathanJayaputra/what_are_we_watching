import re
import secrets
import string
import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Lower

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
    LOBBY, DRAWING, DONE = "lobby", "drawing", "done"
    phase = models.CharField(
        max_length=10, default=LOBBY,
        choices=[(LOBBY, "Before the draw"), (DRAWING, "Drawing"), (DONE, "Lineup final")],
    )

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


class ListedMovies(models.Manager):
    """Movies on the list: the host may have taken some off (kept, with their ratings, so they
    can be put back from quick add)."""

    def get_queryset(self):
        return super().get_queryset().filter(removed=False)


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
    removed = models.BooleanField(default=False)  # taken off the list by the host

    objects = ListedMovies()  # the default, so room.movies is the list as it stands
    all_objects = models.Manager()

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
    from_room = models.BooleanField(default=False)  # given on a phone ("ask the room"), not in the sheet

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["movie", "rater"], name="unique_rating"),
            models.CheckConstraint(
                condition=Q(value__gte=1) & Q(value__lte=10), name="rating_in_range"
            ),
        ]


# New every time the server starts. Sockets don't survive a restart (or a dev autoreload),
# so a connection count saved under an older boot id is stale and means "not connected".
# Assumes one server process, which is how this app runs.
SERVER_BOOT = uuid.uuid4().hex


class MemberQuerySet(models.QuerySet):
    def online(self):
        return self.filter(server_boot=SERVER_BOOT, connections__gt=0)


class Member(models.Model):
    """Someone who joined the room from their phone. Remembered by their browser session."""

    NAME_MAX = 30
    objects = MemberQuerySet.as_manager()

    room = models.ForeignKey(Room, on_delete=models.CASCADE, related_name="members")
    name = models.CharField(max_length=NAME_MAX)
    # The ratings column they claimed from the sheet, if any.
    rater = models.ForeignKey(Rater, null=True, blank=True, on_delete=models.SET_NULL, related_name="claims")
    joined_at = models.DateTimeField(auto_now_add=True)
    connections = models.PositiveIntegerField(default=0)  # open websockets (phone + any other tab)
    server_boot = models.CharField(max_length=32, blank=True)  # SERVER_BOOT when connections was counted
    skipped = models.JSONField(default=list, blank=True)  # movie ids they haven't seen ("ask the room")

    class Meta:
        ordering = ["joined_at"]
        constraints = [
            models.UniqueConstraint(Lower("name"), "room", name="unique_member_name_per_room"),
            models.UniqueConstraint(
                fields=["room", "rater"], condition=Q(rater__isnull=False), name="one_claim_per_rater"
            ),
        ]

    def __str__(self):
        return self.name

    @property
    def online(self):
        return self.server_boot == SERVER_BOOT and self.connections > 0


class Pick(models.Model):
    """One drawn movie and what the room decided about it."""

    VOTING, PASSED, REJECTED, SKIPPED = "voting", "passed", "rejected", "skipped"
    STATUSES = [(VOTING, "Voting"), (PASSED, "In the lineup"), (REJECTED, "Rejected"), (SKIPPED, "Skipped")]

    room = models.ForeignKey(Room, on_delete=models.CASCADE, related_name="picks")
    movie = models.ForeignKey(Movie, on_delete=models.CASCADE, related_name="picks")
    number = models.PositiveIntegerField()  # 1, 2, 3... in draw order
    status = models.CharField(max_length=10, choices=STATUSES, default=VOTING)
    voters = models.JSONField(default=list)  # member ids connected at the reveal
    host_votes = models.BooleanField(default=False)  # individual mode: the host screen votes too
    created_at = models.DateTimeField(auto_now_add=True)
    reveal_at = models.DateTimeField()  # after the cycle animation; voting opens
    vote_ends_at = models.DateTimeField()
    lockin_ends_at = models.DateTimeField(null=True, blank=True)  # set when everyone has voted
    paused_at = models.DateTimeField(null=True, blank=True)  # host paused the timer, or a pitch; deadlines wait
    # Someone is pitching the movie: the clock is stopped (paused_at) until pitch_ends_at.
    pitch_ends_at = models.DateTimeField(null=True, blank=True)
    pitch_member = models.ForeignKey("Member", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    pitchers = models.JSONField(default=list, blank=True)  # member ids who've pitched this movie (once each)
    decided_at = models.DateTimeField(null=True, blank=True)
    decided_by_host = models.BooleanField(default=False)
    returned = models.BooleanField(default=False)  # rejected, but back in the pool
    added = models.BooleanField(default=False)  # put in the lineup by the host, not drawn
    reel = models.JSONField(default=list, blank=True)  # [{title, image}] the cycle animation cuts through

    class Meta:
        ordering = ["number"]
        constraints = [models.UniqueConstraint(fields=["room", "number"], name="unique_pick_number")]

    def __str__(self):
        return f"#{self.number} {self.movie}"


class Vote(models.Model):
    """A Yes/No on a pick. member is None for the host screen's vote."""

    pick = models.ForeignKey(Pick, on_delete=models.CASCADE, related_name="votes")
    member = models.ForeignKey(Member, null=True, blank=True, on_delete=models.CASCADE, related_name="votes")
    yes = models.BooleanField()
    at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["pick", "member"], name="one_vote_per_member"),
            models.UniqueConstraint(fields=["pick"], condition=Q(member__isnull=True), name="one_host_vote"),
        ]
