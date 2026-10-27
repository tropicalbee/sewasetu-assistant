"""Apply statutory deemed approval, then daily housekeeping, once or daily at 02:00 Indian Standard Time."""
import argparse
import logging
import signal
from datetime import datetime, timedelta
from threading import Event

import requests

from sevasetu.config import Settings
from sevasetu.database.connection import transaction
from sevasetu.database.applications import write_audit
from sevasetu.domain.clock import now_ist
from sevasetu.domain.pension import DEFAULT_POLICY

logger = logging.getLogger(__name__)


def next_run(current: datetime) -> datetime:
    candidate = current.replace(hour=2, minute=0, second=0, microsecond=0)
    return candidate if candidate > current else candidate + timedelta(days=1)


def run_once(*, clock=now_ist, connection_factory=None, notify=None) -> int:
    settings = Settings.from_environment()
    current = clock()
    with transaction(connection_factory) as (_, cursor):
        cursor.execute("UPDATE applications SET status = 'DEEMED_APPROVED', decided_at = %s, "
                       "decided_by = 'RTPS-AUTO' WHERE status = 'PENDING' AND submitted_at < %s "
                       "RETURNING id, application_no, mobile",
                       (current, current - timedelta(days=DEFAULT_POLICY.sla_days)))
        changed = cursor.fetchall()
        for application_id, _, _ in changed:
            write_audit(cursor, application_id, "DEEMED_APPROVED", "system:rtps-cron", "not processed within SLA")
    for _, number, mobile in changed:
        text = f"Sewa Setu: your pension application {number} stands approved under the RTPS Act."
        try:
            if notify is not None:
                notify(mobile, text)
            else:
                response = requests.post(settings.sms_gateway_url + "/api/send",
                                         json={"to": mobile, "text": text}, timeout=5)
                response.raise_for_status()
        except requests.RequestException:
            logger.error("deemed_approval_notification_failed")
    logger.info("deemed_approval_completed count=%d", len(changed))
    return len(changed)


def housekeep() -> bool:
    """Daily retention (D11) after deemed approval; a failure waits for the next daily run."""
    from sevasetu.jobs import housekeeping
    try:
        housekeeping.run_once()
        return True
    except Exception:
        logger.error("housekeeping_failed")
        return False


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schedule", action="store_true", help="Run now, then at 02:00 IST daily")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    if not args.schedule:
        try:
            run_once()
        except Exception:
            logger.error("deemed_approval_failed")
            return 1
        return 0 if housekeep() else 1
    stop = Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: stop.set())
    while not stop.is_set():
        try:
            run_once()
        except Exception:
            logger.error("deemed_approval_failed_retrying")
            stop.wait(5)
            continue
        housekeep()
        stop.wait(max(0, (next_run(now_ist()) - now_ist()).total_seconds()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
