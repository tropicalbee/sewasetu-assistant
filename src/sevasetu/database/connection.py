"""Runtime database configuration and explicit transaction ownership."""

import os
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import psycopg2
from psycopg2.extensions import connection, cursor


def connect() -> connection:
    """Connect on demand using DATABASE_URL or standard PostgreSQL variables."""
    database_url = os.environ.get("DATABASE_URL")
    if database_url:
        return psycopg2.connect(database_url)
    options = {
        "host": os.environ.get("PGHOST") or "localhost",
        "port": os.environ.get("PGPORT") or "5432",
        "dbname": os.environ.get("PGDATABASE") or "sewasetu",
        "user": os.environ.get("PGUSER") or "sewasetu",
    }
    if os.environ.get("PGPASSWORD"):
        options["password"] = os.environ["PGPASSWORD"]
    return psycopg2.connect(**options)


@contextmanager
def transaction(
    connection_factory: Callable[[], connection] | None = None,
) -> Iterator[tuple[connection, cursor]]:
    """Commit together or roll back together, and always release resources."""
    conn = (connection_factory or connect)()
    cur = None
    try:
        cur = conn.cursor()
        yield conn, cur
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        try:
            if cur is not None:
                cur.close()
        finally:
            conn.close()
