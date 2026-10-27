"""Daily removal of expired secrets, counters and unsubmitted proof files (D11).

Retention follows trd.md section 5. Applications, the audit log, signing keys,
clients, program tokens and login throttles are never touched. These tables
are written with the process clock (IST in the containers), so it is used here.
"""
import logging
import os
import re
from datetime import datetime, timedelta

from sevasetu import portal
from sevasetu.database.connection import transaction

logger = logging.getLogger(__name__)

SECRET_RETENTION = timedelta(hours=24)  # OTPs, OAuth requests and codes, after creation
REFRESH_RETENTION = timedelta(days=30)  # after the session ended or was revoked
COUNTER_RETENTION = timedelta(days=7)  # after the counter's window started
DOCUMENT_RETENTION = timedelta(hours=24)  # after the document ID expired
# The opaque names save_proof gives stored proofs; nothing else is ever removed.
PROOF_NAME = re.compile(r"[0-9a-f]{32}\.(?:pdf|png|jpg|jpeg)")


def run_once(*, clock=datetime.now, connection_factory=None, upload_dir=None) -> dict:
    """Apply every retention rule once; return the number of rows and files removed."""
    now = clock()
    root = upload_dir or portal.UPLOAD_DIR
    counts = {}
    removable = []
    with transaction(connection_factory) as (_, cur):
        for name, sql, cutoff in (
                ("otps", "DELETE FROM otps WHERE created_at < %s", now - SECRET_RETENTION),
                ("oauth_requests", "DELETE FROM oauth_requests WHERE created_at < %s", now - SECRET_RETENTION),
                ("oauth_codes", "DELETE FROM oauth_codes WHERE created_at < %s", now - SECRET_RETENTION),
                ("refresh_tokens", "DELETE FROM oauth_refresh_tokens WHERE expires_at < %s OR revoked_at < %s",
                 now - REFRESH_RETENTION),
                ("request_counters", "DELETE FROM request_counters WHERE window_start < %s",
                 now - COUNTER_RETENTION)):
            cur.execute(sql, (cutoff,) * sql.count("%s"))
            counts[name] = cur.rowcount
        if os.path.isdir(root):
            counts["documents"] = _expire_documents(cur, now - DOCUMENT_RETENTION, removable)
        else:
            # Without the upload volume the files cannot be reached; keep the rows
            # so a correctly mounted run can still remove them.
            logger.warning("housekeeping_upload_dir_missing")
            counts["documents"] = 0
    # Files go only after the rows are gone, and only through the guards.
    counts["proof_files"] = sum(_remove_proof(path, root) for path in removable)
    logger.info("housekeeping_completed " + " ".join("%s=%d" % item for item in counts.items()))
    return counts


def _expire_documents(cur, cutoff, removable):
    cur.execute("SELECT document_id, doc_path FROM mcp_documents WHERE expires_at < %s FOR UPDATE", (cutoff,))
    rows = cur.fetchall()
    if not rows:
        return 0
    cur.execute("DELETE FROM mcp_documents WHERE document_id IN %s", (tuple(row[0] for row in rows),))
    for _, path in rows:
        if path and not _still_referenced(cur, path):
            removable.append(path)
    return len(rows)


def _still_referenced(cur, path):
    """An application or a remaining document names this file, by path or file name."""
    # A wildcard in an unexpected name only over-matches, which keeps the file.
    pattern = "%" + os.path.basename(path)
    for table in ("applications", "mcp_documents"):
        cur.execute("SELECT 1 FROM " + table + " WHERE doc_path = %s OR doc_path LIKE %s LIMIT 1", (path, pattern))
        if cur.fetchone():
            return True
    return False


def _remove_proof(path, root):
    """Remove one stored proof only if it is an opaque proof file directly inside the upload directory."""
    if not PROOF_NAME.fullmatch(os.path.basename(path)) or os.path.islink(path) or not os.path.isfile(path):
        logger.warning("housekeeping_proof_skipped")
        return 0
    real = os.path.normcase(os.path.realpath(path))
    if os.path.dirname(real) != os.path.normcase(os.path.realpath(root)):
        logger.warning("housekeeping_proof_outside_upload_dir")
        return 0
    try:
        os.remove(real)
    except OSError:
        logger.error("housekeeping_proof_not_removed")
        return 0
    return 1
