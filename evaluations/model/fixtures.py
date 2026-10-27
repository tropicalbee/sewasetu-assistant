"""Per-run synthetic values and the records a persona needs before its run (T15).

Three runs per persona share one evaluation database, so each run gets its own
mobiles, bank accounts and application numbers; otherwise the one-application
rules would make the second run fail for the wrong reason. Every value is in the
reserved synthetic ranges: mobiles 600000xxxx, accounts 600000xxxxxx.
"""

import copy
from datetime import timedelta

from sevasetu.domain.pension import parse_dob

PERSONA_NUMBERS = {**{"P%d" % n: n for n in range(1, 11)}, "O1": 11, "O2": 12, "O3": 13}
MAIN, SECOND, RELATIVE = 0, 1, 2
CASE = "{case_application_no}"
FIXTURE_OFFICER = "counter.officer"
FIXTURE_PROOF = "evaluation-fixture-proof.pdf"


def synthetic_mobile(persona_id, run, slot):
    return "600000%02d%d%d" % (PERSONA_NUMBERS[persona_id], run % 10, slot)


def synthetic_account(persona_id, run, slot, variant=1):
    return synthetic_mobile(persona_id, run, slot) + "%02d" % variant


def fixture_number(persona_id, run, slot, index):
    return "SSP269%02d%d%d%d" % (PERSONA_NUMBERS[persona_id], run % 10, slot, index)


def materialize(card, run):
    """The card with this run's mobiles, accounts and (officers) case number filled in."""
    card = copy.deepcopy(card)
    persona_id, facts = card["id"], card["facts"]
    facts["mobile"] = synthetic_mobile(persona_id, run, MAIN)
    if card["role"] == "citizen":
        # One person, one account: a relative's application uses the account the helper gives.
        slot = RELATIVE if "relative" in facts else MAIN
        facts["bank_account"] = synthetic_account(persona_id, run, slot)
    if "relative" in facts:
        facts["relative_mobile"] = synthetic_mobile(persona_id, run, RELATIVE)
    if "second" in facts:
        facts["second_mobile"] = synthetic_mobile(persona_id, run, SECOND)
        facts["second"]["bank_account"] = synthetic_account(persona_id, run, SECOND)
    applications = card["fixtures"].get("applications", [])
    if card["role"] == "officer" and applications:
        facts["case_application_no"] = fixture_number(persona_id, run, applications[0]["slot"], 0)
        for key in ("goal", "opening_line"):
            card[key] = card[key].replace(CASE, facts["case_application_no"])
    return card


def planned_mobiles(card, run):
    """Every mobile the run may create applications on; all must be unused beforehand."""
    return [synthetic_mobile(card["id"], run, slot) for slot in (MAIN, SECOND, RELATIVE)]


def prepare(card, run, write_db, now):
    """Insert the card's fixture applications and their audit rows in one transaction.

    Returns the fixtures with their application numbers, for the checks.
    """
    created, statements = [], []
    for index, spec in enumerate(card["fixtures"].get("applications", [])):
        mobile = synthetic_mobile(card["id"], run, spec["slot"])
        number = fixture_number(card["id"], run, spec["slot"], index)
        submitted = now - timedelta(hours=spec["submitted_hours_ago"])
        decided = now - timedelta(hours=spec["decided_hours_ago"]) if "decided_hours_ago" in spec else None
        statements.append((
            "INSERT INTO applications (application_no, applicant_name, mobile, dob, village, block, bank_account, "
            "ifsc, doc_path, status, submitted_at, decided_at, decided_by) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (number, spec["applicant_name"], mobile, parse_dob(spec["dob"]), spec["village"], spec["block"],
             synthetic_account(card["id"], run, spec["slot"], spec["bank_variant"]), "SBIN0003077",
             FIXTURE_PROOF if spec["with_proof"] else "", spec["status"], submitted, decided,
             FIXTURE_OFFICER if decided else None)))
        statements.append(_audit(number, "SUBMIT", "applicant:" + mobile, None, submitted))
        if decided:
            statements.append(_audit(number, spec["status"], "admin:" + FIXTURE_OFFICER, spec["reason"], decided))
        created.append({"application_no": number, "status": spec["status"], "mobile": mobile})
    if statements:
        write_db(statements)
    return created


def _audit(number, action, actor, note, at):
    return ("INSERT INTO audit_log (application_id, action, actor, note, at) "
            "SELECT id, %s, %s, %s, %s FROM applications WHERE application_no = %s",
            (action, actor, note, at, number))
