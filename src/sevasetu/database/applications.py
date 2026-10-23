"""Application persistence. Callers own transactions and authorization."""
from sevasetu.domain.clock import now_ist
import hashlib
import random
from sevasetu.domain.pension import ACTIVE_STATUSES

def hash_password(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

def new_application_no(cur=None) -> str:
    """A fresh application number; with a cursor, one not already in use."""
    for _ in range(20):
        number = "SSP" + now_ist().strftime("%y") + str(random.randint(100000, 999999))
        if cur is None:
            return number
        # Serialize concurrent writers that drew the same number.
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", ("application_no:" + number,))
        cur.execute("SELECT 1 FROM applications WHERE application_no = %s", (number,))
        if not cur.fetchone():
            return number
    raise RuntimeError("Could not allocate an unused application number")

def write_audit(cur, app_id, action, actor, note=''):
    cur.execute('INSERT INTO audit_log (application_id, action, actor, note, at) VALUES (%s, %s, %s, %s, %s)', (app_id, action, actor, note, now_ist()))

def active_application(cur, mobile):
    """The applicant's current live application, if any."""
    cur.execute('SELECT id, application_no, status FROM applications WHERE mobile = %s AND status IN %s ORDER BY submitted_at DESC LIMIT 1', (mobile, ACTIVE_STATUSES))
    return cur.fetchone()

def active_beneficiary(cur, cleaned):
    """A live application paying the same person (bank account and date of birth),
    whichever mobile number submitted it. Takes a per-account transaction lock so
    two channels cannot both admit the same beneficiary."""
    cur.execute('SELECT pg_advisory_xact_lock(hashtext(%s))', ('beneficiary:' + cleaned['bank_account'],))
    cur.execute('SELECT id, application_no, status FROM applications WHERE bank_account = %s AND dob = %s AND status IN %s ORDER BY submitted_at DESC LIMIT 1', (cleaned['bank_account'], cleaned['dob'], ACTIVE_STATUSES))
    return cur.fetchone()

def create_application(cur, mobile, cleaned, *, audit_writer=write_audit):
    """Insert a validated application; ensure the status-portal account exists.

    The caller commits. Returns (id, application_no).
    """
    app_no = new_application_no(cur)
    cur.execute("INSERT INTO applications\n           (application_no, applicant_name, mobile, dob, gender, marital_status,\n            husband_name, husband_employer, village, block, bank_account, ifsc,\n            doc_path, status, submitted_at)\n           VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,'PENDING',%s)\n           RETURNING id", (app_no, cleaned['applicant_name'], mobile, cleaned['dob'], cleaned['gender'], cleaned['marital_status'], cleaned['husband_name'], cleaned['husband_employer'], cleaned['village'], cleaned['block'], cleaned['bank_account'], cleaned['ifsc'], cleaned['doc_path'], now_ist()))
    new_id = cur.fetchone()[0]
    portal_pass = cleaned['dob'].strftime('%d%m%Y')
    cur.execute('SELECT count(*) FROM portal_users WHERE mobile = %s', (mobile,))
    if cur.fetchone()[0] == 0:
        cur.execute('INSERT INTO portal_users (mobile, password_hash) VALUES (%s,%s)', (mobile, hash_password(portal_pass)))
    audit_writer(cur, new_id, 'SUBMIT', 'applicant:%s' % mobile)
    return (new_id, app_no)
