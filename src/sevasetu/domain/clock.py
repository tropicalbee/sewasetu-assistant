"""The scheme uses Indian Standard Time, independent of server timezone."""

from datetime import datetime
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")


def now_ist() -> datetime:
    """Return local scheme time; database timestamps retain their existing format."""
    return datetime.now(IST).replace(tzinfo=None)
