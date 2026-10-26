"""Shared application services used by web and MCP adapters."""
import logging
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
SLA_DAYS = pension.DEFAULT_POLICY.sla_days
SCHEME_DEADLINE = pension.DEFAULT_POLICY.deadline
MONTHLY_PENSION_RUPEES = pension.DEFAULT_POLICY.monthly_amount_rupees
BLOCKS = pension.BLOCKS
ACTIVE_STATUSES = pension.ACTIVE_STATUSES
sanitize = pension.sanitize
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

def get_db():
    return connection.connect()

def validate_application(data, doc_path):
    policy = pension.PensionPolicy(MIN_AGE, SLA_DAYS, SCHEME_DEADLINE, MONTHLY_PENSION_RUPEES, tuple(BLOCKS))
    return pension.validate_application(data, doc_path, policy=policy, clock=now_ist)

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

def deadline_remaining():
    delta = SCHEME_DEADLINE - now_ist()
    return None if delta.total_seconds() <= 0 else int(delta.total_seconds() // 3600)

