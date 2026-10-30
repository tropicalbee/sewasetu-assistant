"""Fixed-window request counters shared by every process through the database.

Limits are per requesting client address. A CSC kiosk legitimately serves many
citizens from one address, so the OTP limit is sized for a busy counter while
still stopping one client from sending SMS to arbitrary numbers at volume.
Behind a reverse proxy, run Uvicorn with --proxy-headers so the address is the
citizen's, not the proxy's.
"""
import hashlib
from datetime import datetime

from sevasetu.database.connection import transaction

HOUR = 3600
OTP_SENDS_PER_CLIENT_HOUR = 60
# Hosted assistants register from their provider's shared addresses, so this
# only bounds abuse; it must not block a platform's legitimate users.
REGISTRATIONS_PER_CLIENT_HOUR = 300
AUTHORIZE_PER_CLIENT_HOUR = 600
# The status password is a date of birth: few guesses separate a wrong one from a right one.
STATUS_FAILURES = 5                  # per mobile and client address
STATUS_FAILURES_PER_MOBILE = 100     # across all addresses
STATUS_WINDOW = 15 * 60
RESETS_PER_MOBILE_HOUR = 3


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


def exceeded(key, limit, window_seconds):
    """Whether key has already reached limit in its current window (does not count)."""
    with transaction() as (_, cur):
        cur.execute("SELECT window_start, hits FROM request_counters WHERE counter_key = %s", (key[:80],))
        row = cur.fetchone()
    return bool(row and (datetime.now() - row[0]).total_seconds() < window_seconds and row[1] >= limit)


def issue_limited_otp(mobile, client):
    """Issue an OTP challenge unless this client has used its hourly allowance.

    Returns (code, challenge_id), or None when the per-mobile cooldown or the
    per-client limit refuses. Only an OTP actually issued counts, so repeated
    presses refused by the cooldown do not use up a busy kiosk's allowance.
    """
    from sevasetu.auth.otp import issue_otp
    key = "otp-client:%s" % (client or "unknown")
    if exceeded(key, OTP_SENDS_PER_CLIENT_HOUR, HOUR):
        return None
    challenge = issue_otp(mobile, with_id=True)
    if challenge is not None:
        allow(key, OTP_SENDS_PER_CLIENT_HOUR, HOUR)
    return challenge


def registration_allowed(client):
    return allow("register-client:%s" % (client or "unknown"), REGISTRATIONS_PER_CLIENT_HOUR, HOUR)


def authorize_allowed(client):
    return allow("authorize-client:%s" % (client or "unknown"), AUTHORIZE_PER_CLIENT_HOUR, HOUR)


def reset_allowed(mobile, client):
    """Each reset sends an SMS, so it shares the OTP allowance's per-client size."""
    return (allow("status-reset-client:%s" % (client or "unknown"), OTP_SENDS_PER_CLIENT_HOUR, HOUR)
            and allow("status-reset:%s" % mobile, RESETS_PER_MOBILE_HOUR, HOUR))


def _status_keys(mobile, client):
    pair = hashlib.sha256((mobile + "|" + (client or "unknown")).encode()).hexdigest()[:40]
    return "status-login:" + pair, "status-login-mobile:" + hashlib.sha256(mobile.encode()).hexdigest()[:40]


def status_login_blocked(mobile, client):
    pair, overall = _status_keys(mobile, client)
    return (exceeded(pair, STATUS_FAILURES, STATUS_WINDOW)
            or exceeded(overall, STATUS_FAILURES_PER_MOBILE, STATUS_WINDOW))


def record_status_failure(mobile, client):
    pair, overall = _status_keys(mobile, client)
    allow(pair, STATUS_FAILURES, STATUS_WINDOW)
    allow(overall, STATUS_FAILURES_PER_MOBILE, STATUS_WINDOW)
