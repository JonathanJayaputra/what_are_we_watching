"""Settings for pytest: debug key, SQLite and in-memory channels, whatever the shell has set."""
import os

os.environ["DJANGO_DEBUG"] = "1"
os.environ.pop("POSTGRES_HOST", None)
os.environ.pop("REDIS_URL", None)

from .settings import *  # noqa: E402,F401,F403

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # fast tests
