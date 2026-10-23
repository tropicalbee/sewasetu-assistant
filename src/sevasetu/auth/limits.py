"""Fixed-window request counters shared by every process through the database.

Limits are per requesting client address. A CSC kiosk legitimately serves many
citizens from one address, so the OTP limit is sized for a busy counter while
still stopping one client from sending SMS to arbitrary numbers at volume.
Behind a reverse proxy, run Uvicorn with --proxy-headers so the address is the
citizen's, not the proxy's.
"""
from datetime import datetime

from sevasetu.database.connection import transaction

HOUR = 3600
OTP_SENDS_PER_CLIENT_HOUR = 60
REGISTRATIONS_PER_CLIENT_HOUR = 20


def allow(key, limit, window_seconds):
    """Count one request under key; False once limit is reached in the window."""
    key = key[:80]
    now = datetime.now()
    with transaction() as (_, cur):
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("limit:" + key,))
        cur.execute("SELECT window_start, hits FROM request_counters WHERE counter_key = %s", (key,))
        row = cur.fetchone()
        if row and (now - row[0]).total_seconds() < window_seconds:
            if row[1] >= limit:
                return False
            cur.execute("UPDATE request_counters SET hits = hits + 1 WHERE counter_key = %s", (key,))
        else:
            cur.execute("INSERT INTO request_counters (counter_key, window_start, hits) VALUES (%s, %s, 1) "
                        "ON CONFLICT (counter_key) DO UPDATE SET window_start = EXCLUDED.window_start, hits = 1",
                        (key, now))
        return True


def otp_send_allowed(client):
    return allow("otp-client:%s" % (client or "unknown"), OTP_SENDS_PER_CLIENT_HOUR, HOUR)


def registration_allowed(client):
    return allow("register-client:%s" % (client or "unknown"), REGISTRATIONS_PER_CLIENT_HOUR, HOUR)
