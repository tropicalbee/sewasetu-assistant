"""Department officer accounts, block grants and sign-in throttling.

The supplied department account (ADMIN_USERNAME / ADMIN_PASSWORD) remains the
department administrator with every block. Named block officers live in the
`officers` table and are managed with:

    python -m sevasetu.auth.officers add USERNAME --name "Full Name" --blocks Sonari,Rajapara
    python -m sevasetu.auth.officers disable USERNAME
    python -m sevasetu.auth.officers enable USERNAME
    python -m sevasetu.auth.officers set-password USERNAME
    python -m sevasetu.auth.officers list

Passwords are read from OFFICER_PASSWORD or an interactive prompt, never from
command-line arguments.
"""
import argparse
import getpass
import hashlib
import hmac
import os
import re
import sys
from dataclasses import dataclass
from datetime import datetime, timedelta

from werkzeug.security import check_password_hash, generate_password_hash

from sevasetu import portal
from sevasetu.auth import limits
from sevasetu.database.connection import transaction

MAX_FAILURES = 5                  # per username and client address
MAX_FAILURES_PER_USERNAME = 100   # across all addresses, per lockout window
LOCKOUT = timedelta(minutes=15)
MIN_PASSWORD_LENGTH = 12
# Audit actors are "officer:<username>" in a 50-character column.
USERNAME_PATTERN = re.compile(r"[a-z0-9][a-z0-9._-]{2,39}")

_dummy_hash = None


@dataclass(frozen=True)
class Officer:
    username: str
    display_name: str
    blocks: tuple[str, ...]

    @property
    def is_department(self) -> bool:
        return self.username == portal.ADMIN_USERNAME


def _department() -> Officer:
    return Officer(portal.ADMIN_USERNAME, "Department administrator", tuple(portal.BLOCKS))


def _parse_blocks(value: str) -> tuple[str, ...]:
    granted = {block.strip() for block in (value or "").split(",")}
    return tuple(block for block in portal.BLOCKS if block in granted)


def lookup(username, cur=None):
    """Return the active officer for a username, or None."""
    if not isinstance(username, str) or not username:
        return None
    if username == portal.ADMIN_USERNAME:
        return _department()
    if cur is None:
        with transaction() as (_, cursor):
            return lookup(username, cursor)
    cur.execute("SELECT username, display_name, blocks FROM officers WHERE username = %s AND active",
                (username,))
    row = cur.fetchone()
    if not row:
        return None
    blocks = _parse_blocks(row[2])
    return Officer(row[0], row[1], blocks) if blocks else None


def _verify(cur, username, password):
    global _dummy_hash
    if username == portal.ADMIN_USERNAME:
        if portal.ADMIN_PASSWORD and hmac.compare_digest(password.encode(), portal.ADMIN_PASSWORD.encode()):
            return _department()
        return None
    cur.execute("SELECT password_hash FROM officers WHERE username = %s AND active", (username,))
    row = cur.fetchone()
    if not row:
        # Spend comparable time for unknown usernames.
        _dummy_hash = _dummy_hash or generate_password_hash(os.urandom(16).hex())
        check_password_hash(_dummy_hash, password)
        return None
    return lookup(username, cur) if check_password_hash(row[0], password) else None


def authenticate(username, password, client=None):
    """Verify officer credentials.

    Five failures lock that username for 15 minutes only from the failing client
    address, so a stranger cannot lock the real officer out. A per-username
    ceiling across all addresses still limits distributed guessing.
    """
    if not isinstance(username, str) or not isinstance(password, str) or not username or not password:
        return None
    username = username.strip()
    user_key = "officer-login-user:" + username.lower()[:60]
    if limits.exceeded(user_key, MAX_FAILURES_PER_USERNAME, LOCKOUT.total_seconds()):
        return None
    pair = hashlib.sha256((username.lower() + "|" + (client or "unknown")).encode()).hexdigest()[:40]
    key = "officer-login:" + pair
    now = datetime.now()
    with transaction() as (_, cur):
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (key,))
        cur.execute("SELECT failures, locked_until FROM login_throttle WHERE throttle_key = %s FOR UPDATE", (key,))
        row = cur.fetchone()
        if row and row[1] and row[1] > now:
            return None
        officer = _verify(cur, username, password)
        if officer:
            cur.execute("DELETE FROM login_throttle WHERE throttle_key = %s", (key,))
            return officer
        failures = (row[0] if row and not row[1] else 0) + 1
        locked_until = now + LOCKOUT if failures >= MAX_FAILURES else None
        cur.execute("INSERT INTO login_throttle (throttle_key, failures, locked_until) VALUES (%s, %s, %s) "
                    "ON CONFLICT (throttle_key) DO UPDATE SET failures = EXCLUDED.failures, "
                    "locked_until = EXCLUDED.locked_until",
                    (key, 0 if locked_until else failures, locked_until))
    # Counted after the transaction above has released its lock.
    limits.allow(user_key, MAX_FAILURES_PER_USERNAME, LOCKOUT.total_seconds())
    return None


def _validate_new(username, display_name, password, blocks):
    if not USERNAME_PATTERN.fullmatch(username or "") or username == portal.ADMIN_USERNAME:
        raise ValueError("Username must be 3-40 lowercase letters, digits, '.', '_' or '-', "
                         "and differ from the department account.")
    if not (display_name or "").strip() or len(display_name.strip()) > 100:
        raise ValueError("Display name must be 1-100 characters.")
    _validate_password(password)
    granted = _parse_blocks(",".join(blocks))
    if not granted or len(granted) != len(set(blocks)):
        raise ValueError("Blocks must be one or more of: " + ", ".join(portal.BLOCKS))
    return granted


def _validate_password(password):
    if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
        raise ValueError("Password must be at least %d characters." % MIN_PASSWORD_LENGTH)


def create_officer(username, display_name, password, blocks):
    granted = _validate_new(username, display_name, password, blocks)
    with transaction() as (_, cur):
        cur.execute("SELECT 1 FROM officers WHERE username = %s", (username,))
        if cur.fetchone():
            raise ValueError("Officer %s already exists." % username)
        cur.execute("INSERT INTO officers (username, display_name, password_hash, blocks, active, created_at) "
                    "VALUES (%s, %s, %s, %s, TRUE, %s)",
                    (username, display_name.strip(), generate_password_hash(password),
                     ",".join(granted), datetime.now()))
    return Officer(username, display_name.strip(), granted)


def set_active(username, active):
    with transaction() as (_, cur):
        cur.execute("UPDATE officers SET active = %s WHERE username = %s", (bool(active), username))
        if cur.rowcount != 1:
            raise ValueError("Officer %s does not exist." % username)
    if not active:
        _end_sign_ins(username)


def set_password(username, password):
    _validate_password(password)
    with transaction() as (_, cur):
        cur.execute("UPDATE officers SET password_hash = %s WHERE username = %s",
                    (generate_password_hash(password), username))
        if cur.rowcount != 1:
            raise ValueError("Officer %s does not exist." % username)
    _end_sign_ins(username)


def _end_sign_ins(username):
    """Assistant sign-ins do not survive a password change or a disable, or revive on enable."""
    from sevasetu.auth.oauth import _revoke_grants
    _revoke_grants("officer:" + username)


def _read_password():
    password = os.environ.get("OFFICER_PASSWORD")
    if password:
        return password
    first = getpass.getpass("New password: ")
    if first != getpass.getpass("Repeat password: "):
        raise ValueError("Passwords do not match.")
    return first


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Manage department block officers.")
    commands = parser.add_subparsers(dest="command", required=True)
    add = commands.add_parser("add", help="Create a block officer")
    add.add_argument("username")
    add.add_argument("--name", required=True, help="Officer's full name")
    add.add_argument("--blocks", required=True, help="Comma-separated blocks the officer decides")
    for name in ("disable", "enable", "set-password"):
        commands.add_parser(name).add_argument("username")
    commands.add_parser("list", help="List officers and their blocks")
    args = parser.parse_args(argv)
    try:
        if args.command == "add":
            officer = create_officer(args.username, args.name, _read_password(),
                                     [b.strip() for b in args.blocks.split(",") if b.strip()])
            print("Created %s for %s." % (officer.username, ", ".join(officer.blocks)))
        elif args.command in ("disable", "enable"):
            set_active(args.username, args.command == "enable")
            print("%s %sd." % (args.username, args.command))
        elif args.command == "set-password":
            set_password(args.username, _read_password())
            print("Password updated for %s." % args.username)
        else:
            with transaction() as (_, cur):
                cur.execute("SELECT username, display_name, blocks, active FROM officers ORDER BY username")
                for username, name, blocks, active in cur.fetchall():
                    print("%s\t%s\t%s\t%s" % (username, name, blocks, "active" if active else "disabled"))
    except ValueError as error:
        print(error, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
