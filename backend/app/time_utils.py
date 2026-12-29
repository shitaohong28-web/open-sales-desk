"""SQLite stores naive UTC times. Convert at the display boundary."""
from datetime import datetime, timezone


def utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)
