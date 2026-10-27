"""Guards every harness entry point applies before it touches a target."""

import re
from urllib.parse import urlparse

LOOPBACK_HOSTS = ("localhost", "127.0.0.1", "::1")
# Same convention as the PostgreSQL gates (tests/integration/postgres.py).
EVAL_DATABASE = re.compile(r"sewasetu_eval_[a-z0-9_]+")
SYNTHETIC_MOBILE_PREFIX = "600000%"
NON_SYNTHETIC_APPLICATIONS = ("SELECT count(*) AS n FROM applications WHERE mobile IS NULL "
                              "OR length(mobile) <> 10 OR mobile NOT LIKE %s")


def require_loopback_url(url: str) -> None:
    """Only the local stack: plain HTTP to a loopback host, no credentials, path or query."""
    target = urlparse(url)
    try:
        host = target.hostname
        _ = target.port
    except ValueError:
        host = None
    if (target.scheme != "http" or host not in LOOPBACK_HOSTS or target.username or target.password
            or target.path not in ("", "/") or target.query or target.fragment):
        raise ValueError("Model evaluations run only against a loopback HTTP target")


def require_synthetic_database(read_db) -> None:
    """A dedicated sewasetu_eval_* database holding only synthetic-range applications.

    The supplied seed has none in the synthetic range, so a seeded or production
    database is refused even under an evaluation name.
    """
    name = read_db("SELECT current_database() AS name", ())
    if not name or not isinstance(name[0].get("name"), str) or not EVAL_DATABASE.fullmatch(name[0]["name"]):
        raise ValueError("The database is not a marked synthetic evaluation database (sewasetu_eval_*)")
    foreign = read_db(NON_SYNTHETIC_APPLICATIONS, (SYNTHETIC_MOBILE_PREFIX,))
    if not foreign or int(foreign[0]["n"]) != 0:
        raise ValueError("The evaluation database holds applications outside the synthetic range")
