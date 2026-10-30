"""Shared application services used by web and MCP adapters."""
import logging
import re
from datetime import timedelta
import requests
from sevasetu.config import Settings
from sevasetu.database import connection, applications
from sevasetu.domain import pension
from sevasetu.domain.clock import now_ist

SETTINGS = Settings.from_environment()
ADMIN_USERNAME = SETTINGS.admin_username
ADMIN_PASSWORD = SETTINGS.admin_password
SMS_GATEWAY_URL = SETTINGS.sms_gateway_url
SMS_SIMULATED = SETTINGS.sms_simulated
SMS_SIMULATED_IMPORTED_BEFORE = SETTINGS.sms_simulated_imported_before
OTP_VALIDITY_SECONDS = SETTINGS.otp_validity_seconds
UPLOAD_DIR = SETTINGS.upload_dir
MIN_AGE = pension.DEFAULT_POLICY.min_age
MAX_PLAUSIBLE_AGE = pension.DEFAULT_POLICY.max_plausible_age
SLA_DAYS = pension.DEFAULT_POLICY.sla_days
SCHEME_DEADLINE = pension.DEFAULT_POLICY.deadline
MONTHLY_PENSION_RUPEES = pension.DEFAULT_POLICY.monthly_amount_rupees
BLOCKS = pension.BLOCKS
ACTIVE_STATUSES = pension.ACTIVE_STATUSES
canonical_block = pension.canonical_block
parse_dob = pension.parse_dob
age_on = pension.age_on
hash_password = applications.hash_password
new_application_no = applications.new_application_no
write_audit = applications.write_audit
active_application = applications.active_application
active_beneficiary = applications.active_beneficiary
BENEFICIARY_EXISTS = ("an active application already exists for this bank account and date of birth; "
                      "one person can hold only one pension application")
# Sent by both application channels after the submission commits.
APPLICATION_RECEIVED_SMS = ("Sewa Setu: application %s received. Track at the status portal "
                            "with mobile no. and password (DOB as DDMMYYYY).")
WINDOW_CLOSED = ("The application window closed on %d %s IST. No new application can be made "
                 "on the portal or through the assistant."
                 % (SCHEME_DEADLINE.day, SCHEME_DEADLINE.strftime("%B %Y at %H:%M")))
WITHDRAW_WARNING = "The application window has closed, so you cannot apply again after withdrawing."

def get_db():
    return connection.connect()

def validate_application(data, doc_path):
    policy = pension.PensionPolicy(MIN_AGE, SLA_DAYS, SCHEME_DEADLINE, MONTHLY_PENSION_RUPEES, tuple(BLOCKS),
                                   MAX_PLAUSIBLE_AGE)
    return pension.validate_application(data, doc_path, policy=policy, clock=now_ist)

def window_closed():
    """The same instant at which the shared validator refuses new applications."""
    return now_ist() > SCHEME_DEADLINE

def valid_mobile(mobile):
    """Ten ASCII digits: the only form token checks and SMS numbers accept."""
    return bool(re.fullmatch(r"[0-9]{10}", mobile))

def create_application(cur, mobile, cleaned):
    return applications.create_application(cur, mobile, cleaned, audit_writer=write_audit)

def send_sms(mobile: str, text: str) -> None:
    try:
        response = requests.post(SMS_GATEWAY_URL + "/api/send", json={"to": mobile, "text": text}, timeout=5)
        response.raise_for_status()
    except requests.RequestException:
        logging.getLogger("sevasetu.notifications").error("sms_delivery_failed")

def decision_cutoff():
    """Pending applications submitted before this instant stand approved by law.

    The deemed-approval job uses the same boundary, so officers may decide only
    applications submitted at or after it (or with no recorded submission time).
    """
    return now_ist() - timedelta(days=SLA_DAYS)

def decision_due(submitted_at):
    return submitted_at + timedelta(days=SLA_DAYS) if submitted_at else None

def can_decide(status, submitted_at):
    """An officer may still decide: pending and not yet past the deemed-approval limit."""
    return status == "PENDING" and (submitted_at is None or submitted_at >= decision_cutoff())

def format_due(due):
    """A decide-by time as officers read it, e.g. "14 Nov 2026, 10:30"."""
    return "%d %s" % (due.day, due.strftime("%b %Y, %H:%M"))

RULE_CHECKS = ("age_at_submission_60_plus", "age_proof_attached", "no_other_live_application_same_person",
               "no_other_live_application_same_mobile", "within_decision_window")
AGE_CHECK, PROOF_CHECK, PERSON_CHECK, MOBILE_CHECK, WINDOW_CHECK = RULE_CHECKS
# Application numbers named in one duplicate label; the rest are counted.
MAX_NAMED_DUPLICATES = 10

def _check(name, passed, label):
    return {"name": name, "passed": passed, "label": label}

def _other_live(cur, name, sql_condition, params, exclude_id, blocks, subject):
    """Other live applications matching `sql_condition`, a literal from rule_checks
    (never caller text); values are always bound through `params`."""
    cur.execute("SELECT application_no, block FROM applications WHERE " + sql_condition +
                " AND status IN %s AND id <> %s ORDER BY submitted_at, id",
                params + (ACTIVE_STATUSES, exclude_id))
    rows = cur.fetchall()
    if not rows:
        return _check(name, True, "No other live application for %s" % subject)
    # Only applications the viewer may open are named; the rest are counted.
    visible = [row[0] for row in rows if row[1] in blocks]
    hidden = len(rows) - len(visible)
    parts = visible[:MAX_NAMED_DUPLICATES]
    if len(visible) > MAX_NAMED_DUPLICATES:
        parts.append("%d more" % (len(visible) - MAX_NAMED_DUPLICATES))
    if hidden:
        parts.append("%d in %s" % (hidden, "another block" if hidden == 1 else "other blocks"))
    lead = "Another live application exists" if len(rows) == 1 else "Other live applications exist"
    return _check(name, False, "%s for %s: %s" % (lead, subject, ", ".join(parts)))

def rule_checks(cur, case, blocks):
    """Rule checks that inform an officer's decision and never make it (D6).

    `case` holds the application's id, dob, mobile, bank_account, has_age_proof,
    status and submitted_at; `blocks` are the blocks the viewer may open.
    Read-only. `passed` is None when a check does not apply or cannot be made.
    Labels never repeat contact, bank or birth details.
    """
    dob, submitted_at = case["dob"], case["submitted_at"]
    if dob is None or submitted_at is None:
        age = _check(AGE_CHECK, None, "Age at submission unknown: %s not recorded"
                     % ("date of birth" if dob is None else "submission time"))
    else:
        years = age_on(dob, submitted_at.date())
        if years >= MIN_AGE:
            age = _check(AGE_CHECK, True, "%d years at submission: meets the %d-year rule" % (years, MIN_AGE))
        else:
            age = _check(AGE_CHECK, False, "%d years at submission: below %d" % (years, MIN_AGE))
    proof = _check(PROOF_CHECK, bool(case["has_age_proof"]),
                   "Age proof attached" if case["has_age_proof"] else "Age proof missing")
    if case["bank_account"] and dob is not None:
        person = _other_live(cur, PERSON_CHECK, "bank_account = %s AND dob = %s", (case["bank_account"], dob),
                             case["id"], blocks, "this bank account and date of birth")
    else:
        person = _check(PERSON_CHECK, None, "Cannot check: bank account or date of birth not recorded")
    if case["mobile"]:
        mobile = _other_live(cur, MOBILE_CHECK, "mobile = %s", (case["mobile"],), case["id"], blocks,
                             "this mobile number")
    else:
        mobile = _check(MOBILE_CHECK, None, "Cannot check: mobile number not recorded")
    if case["status"] != "PENDING":
        window = _check(WINDOW_CHECK, None, "No decision due: status is %s" % case["status"])
    elif submitted_at is None:
        window = _check(WINDOW_CHECK, True, "No submission time recorded: no deemed-approval date")
    elif not can_decide(case["status"], submitted_at):
        window = _check(WINDOW_CHECK, False, "Past the %d-day limit: stands approved by law" % SLA_DAYS)
    else:
        due = decision_due(submitted_at)
        days = (due - now_ist()).days
        left = "less than a day left" if days < 1 else "1 day left" if days == 1 else "%d days left" % days
        window = _check(WINDOW_CHECK, True, "Decide by %s (%s)" % (format_due(due), left))
    return [age, proof, person, mobile, window]

def deadline_remaining():
    delta = SCHEME_DEADLINE - now_ist()
    return None if delta.total_seconds() <= 0 else int(delta.total_seconds() // 3600)

