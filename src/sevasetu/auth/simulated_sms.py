"""Simulated SMS panel for test deployments (decision D1).

Shows a browser only the messages sent to the mobile number that this browser's
session requested an OTP for. Never shown for imported (pre-pilot) citizens, so
their accounts cannot be entered through it, and absent with a real SMS provider.
"""
import logging
import re
import time
from dataclasses import dataclass
from datetime import datetime

import requests

from sevasetu import portal

WINDOW_SECONDS = 600
_log = logging.getLogger("sevasetu.notifications")


@dataclass(frozen=True)
class Message:
    time: str
    text: str


@dataclass(frozen=True)
class Panel:
    masked_mobile: str
    imported: bool = False
    available: bool = True
    messages: tuple[Message, ...] = ()
    in_transit: bool = False


def panel_for(mobile):
    """The panel for this session's pending mobile, or None when it must not exist."""
    # An empty number would make the gateway return every inbox.
    if not portal.SMS_SIMULATED or not isinstance(mobile, str) or not re.fullmatch(r"[0-9]{10}", mobile):
        return None
    masked = "******" + mobile[-4:]
    if is_imported(mobile):
        return Panel(masked_mobile=masked, imported=True)
    try:
        response = requests.get(portal.SMS_GATEWAY_URL + "/api/messages", params={"to": mobile}, timeout=3)
        response.raise_for_status()
        rows = response.json()["messages"]
        cutoff = time.time() - WINDOW_SECONDS
        recent = sorted((m for m in rows if m.get("to") == mobile and float(m["sent_at"]) >= cutoff),
                        key=lambda m: float(m["sent_at"]), reverse=True)
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
        _log.warning("simulated_sms_unavailable")
        return Panel(masked_mobile=masked, available=False)
    messages = tuple(Message(datetime.fromtimestamp(float(m["sent_at"])).strftime("%H:%M:%S"), m["text"])
                     for m in recent if m.get("delivered") and m.get("text"))
    return Panel(masked_mobile=masked, messages=messages,
                 in_transit=any(not m.get("delivered") for m in recent))


def is_imported(mobile):
    """True when the mobile holds an application from before the pilot, of unknown date,
    or without age proof. Both channels require proof, so a record without one was
    imported; this holds even if the configured cutoff is set too early."""
    from sevasetu.database.connection import transaction
    with transaction() as (_, cur):
        cur.execute("SELECT 1 FROM applications WHERE mobile = %s AND (submitted_at IS NULL OR submitted_at < %s "
                    "OR doc_path IS NULL OR doc_path = '') LIMIT 1", (mobile, portal.SMS_SIMULATED_IMPORTED_BEFORE))
        return cur.fetchone() is not None


def template_context():
    return {"sms_simulated": portal.SMS_SIMULATED}
