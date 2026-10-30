"""Shared, database-serialized single-use OTP challenges for both channels."""
import secrets
from datetime import datetime

from sevasetu import portal


def issue_otp(mobile, with_id=False):
    from sevasetu.database.connection import transaction
    with transaction() as (_, cur):
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("otp:" + mobile,))
        cur.execute("SELECT created_at FROM otps WHERE mobile = %s ORDER BY id DESC LIMIT 1", (mobile,))
        row = cur.fetchone()
        if row and (datetime.now() - row[0]).total_seconds() < 60:
            return None
        code = "%06d" % secrets.randbelow(1000000)
        cur.execute("INSERT INTO otps (mobile, code, created_at) VALUES (%s,%s,%s) RETURNING id", (mobile, code, datetime.now()))
        challenge_id = cur.fetchone()[0]
        return (code, challenge_id) if with_id else code


def consume_otp(mobile, code, challenge_id=None):
    from sevasetu.database.connection import transaction
    with transaction() as (_, cur):
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("otp:" + mobile,))
        cur.execute("SELECT id, code, created_at, attempts, consumed_at FROM otps "
                    "WHERE mobile = %s ORDER BY id DESC LIMIT 1 FOR UPDATE", (mobile,))
        row = cur.fetchone()
        if not row or row[4] is not None or row[3] >= 5 or (challenge_id is not None and row[0] != challenge_id):
            return False
        age = (datetime.now() - row[2]).total_seconds()
        valid = (0 <= age <= portal.OTP_VALIDITY_SECONDS and
                 secrets.compare_digest(row[1].encode(), code.encode()))
        cur.execute("UPDATE otps SET attempts = attempts + 1, consumed_at = %s WHERE id = %s",
                    (datetime.now() if valid else None, row[0]))
        return valid
