"""Citizen MCP tools using the portal's rules and authenticated identity."""

import logging
import re
from typing import Any

from mcp.types import ToolAnnotations
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr

from sevasetu import portal
from sevasetu.auth import oauth
from sevasetu.domain.pension import GENDERS, MARITAL_STATUSES
from sevasetu.mcp.common import (
    ToolError,
    current_principal,
    enabled_blocks,
    safe_tool,
    sdk_tool,
    transaction,
)


INSTRUCTIONS = """\
You help an older citizen apply for the Old Age Pension on the Sewa Setu portal
and follow it up. The citizen may be helped by a family member or a CSC operator
on a shared phone or kiosk. Use short, plain sentences and confirm one detail at a time.

To apply:
1. citizen_scheme_info for the current rules, deadline and assistant blocks. If
   window_open is false, tell them applications have closed and do not collect
   details; status checks still work.
2. citizen_check_eligibility with date of birth (DD/MM/YYYY) and block.
3. citizen_prepare_document_upload, then ask the citizen to open the link and
   upload the age proof themselves. Never ask for the document, OTPs or passwords.
4. Collect name, village, bank account (and optional IFSC, gender, marital status).
5. citizen_preview_application; read every detail and the declaration back.
6. Only after the citizen clearly agrees to the declaration, call
   citizen_submit_application with declaration_confirmed=true.
7. Tell them the application number. Status: citizen_application_status.

Every result has "ok". If ok is false, explain error.message simply and do not
claim success. Do not guess rules; use the tools. On a shared device, remind
the citizen to sign out of the assistant when finished.
"""

DECLARATION = (
    "I hereby declare that the information furnished above is true to the best "
    "of my knowledge and belief. I understand that furnishing false information "
    "is punishable under applicable law and will result in cancellation of pension."
)

# Database widths, not additional pension eligibility conditions.
FIELD_LIMITS = {
    "applicant_name": 100,
    "dob": 10,
    "gender": 10,
    "marital_status": 20,
    "husband_name": 100,
    "village": 100,
    "block": 50,
    "bank_account": 30,
    "ifsc": 15,
}


class ApplicationData(BaseModel):
    """The applicant's form details. Identity and mobile come from sign-in, not here."""

    model_config = ConfigDict(extra="forbid")

    applicant_name: StrictStr | None = Field(None, description="Full name exactly as on the age-proof document. Required.")
    dob: StrictStr | None = Field(None, description="Date of birth as DD/MM/YYYY, e.g. 05/03/1956. Required.")
    gender: StrictStr | None = Field(None, description="Optional: " + ", ".join(GENDERS) + ".")
    marital_status: StrictStr | None = Field(None, description="Optional: " + ", ".join(MARITAL_STATUSES) + ".")
    husband_name: StrictStr | None = Field(None, description="Late husband's name, only if widowed. Optional.")
    village: StrictStr | None = Field(None, description="Village or town. Required.")
    block: StrictStr | None = Field(None, description="Block; must be an assistant pilot block (see citizen_scheme_info). Required.")
    bank_account: StrictStr | None = Field(None, description="Bank account number, 9 to 18 digits. Required.")
    ifsc: StrictStr | None = Field(None, description="Bank IFSC, 11 characters like SBIN0003077. Optional.")


def _application_data(data):
    if isinstance(data, ApplicationData):
        data = data.model_dump()
    if not isinstance(data, dict):
        raise ToolError("invalid_input", "Application data must be an object.")
    if set(data) - FIELD_LIMITS.keys():
        raise ToolError(
            "invalid_input",
            "Use only applicant_name, dob, gender, marital_status, husband_name, "
            "village, block, bank_account and ifsc. Identity comes from sign-in.",
        )
    normalized = {}
    for field, limit in FIELD_LIMITS.items():
        value = data.get(field)
        if value is None:
            value = ""
        if not isinstance(value, str) or len(value) > 4096 or "\x00" in value:
            raise ToolError("invalid_input", "%s must be plain text." % field)
        value = value.strip()
        if field in ("bank_account", "ifsc"):
            value = re.sub(r"[\s-]", "", value)
        if field == "block":
            value = portal.canonical_block(value)
        if len(value) > limit:
            raise ToolError(
                "invalid_input", "%s must be at most %d characters." % (field, limit)
            )
        normalized[field] = value
    return normalized


def _refuse_when_closed():
    """Name the closure first; a document error would send the citizen back to upload."""
    if portal.window_closed():
        raise ToolError("window_closed", portal.WINDOW_CLOSED)


def _pilot_block(block):
    if block and block not in enabled_blocks():
        raise ToolError(
            "unsupported_block",
            "Assistant applications are currently available only in: "
            + ", ".join(enabled_blocks())
            + ". Use the portal for other supported blocks.",
        )


def _document_id(value):
    if not isinstance(value, str) or not value or len(value) > 128:
        raise ToolError("invalid_input", "Provide the document ID from the portal upload.")
    return value


def _application_id(value):
    if type(value) is not int or value < 1 or value > 2147483647:
        raise ToolError("invalid_input", "Application ID must be a positive integer.")


def _application_no(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9]{1,20}", value.strip()):
        raise ToolError("invalid_input", "Application number looks like SSP26123456.")
    return value.strip().upper()


def _lookup(application_id, application_no):
    """Exactly one of the numeric ID or the application number printed on the SMS."""
    if (application_id is None) == (not application_no):
        raise ToolError("invalid_input", "Give either application_id or application_no.")
    if application_id is not None:
        _application_id(application_id)
        return "id = %s", application_id
    return "application_no = %s", _application_no(application_no)


def _page(limit, offset):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ToolError("invalid_input", "Limit must be between 1 and 100.")
    if type(offset) is not int or not 0 <= offset <= 1000000:
        raise ToolError("invalid_input", "Offset must be between 0 and 1000000.")


def _iso(value):
    return value.isoformat() if hasattr(value, "isoformat") else value


def _summary(row):
    return {
        "application_id": row[0],
        "application_no": row[1],
        "applicant_name": row[2],
        "block": row[3],
        "status": row[4],
        "submitted_at": _iso(row[5]),
        "decided_at": _iso(row[6]),
    }


@safe_tool
def citizen_scheme_info() -> dict[str, Any]:
    """Explain the pension rules, pilot blocks, deadline and portal upload steps."""
    current_principal("citizen")
    return {
        "ok": True,
        "scheme": "Sewa Setu Old Age Pension",
        "minimum_age": portal.MIN_AGE,
        "monthly_pension_rupees": portal.MONTHLY_PENSION_RUPEES,
        "decision_sla_days": portal.SLA_DAYS,
        "deemed_approval": "Pending applications stand approved after the statutory SLA.",
        "application_deadline": portal.SCHEME_DEADLINE.isoformat() + "+05:30",
        "window_open": not portal.window_closed(),
        "enabled_blocks": list(enabled_blocks()),
        "required_fields": ["applicant_name", "dob", "village", "block", "bank_account"],
        "dob_format": "DD/MM/YYYY",
        "field_choices": {"gender": list(GENDERS), "marital_status": list(MARITAL_STATUSES)},
        "one_person_policy": "One live application per person (same bank account and date of birth), whichever mobile applies.",
        "age_proof": {
            "examples": ["birth certificate", "school leaving certificate", "Voter ID"],
            "formats": ["JPG", "PNG", "PDF"],
            "maximum_bytes": 5 * 1024 * 1024,
            "handoff": "Upload on the portal using citizen_prepare_document_upload; use its document ID.",
        },
        "active_application_policy": "One pending, approved or deemed-approved application per verified mobile number. A shared family number cannot hold multiple active applications.",
        "withdrawal_policy": "Only a pending application can be withdrawn, after explicit confirmation."
                             + (" " + portal.WITHDRAW_WARNING if portal.window_closed() else ""),
        "submission_policy": "Preview the details and obtain the citizen's agreement to the declaration.",
    }


@safe_tool
def citizen_check_eligibility(dob: str, block: str) -> dict[str, Any]:
    """Check age, block, deadline and existing application; DOB format is DD/MM/YYYY.

    This is an initial check. Submission still requires full details, a portal
    age-proof upload and the citizen's explicit declaration. Sign-in supplies identity.
    """
    principal = current_principal("citizen")
    data = _application_data({"dob": dob, "block": block})
    _pilot_block(data["block"])
    # Feed placeholders for unrelated mandatory fields to the authoritative rules.
    data.update(applicant_name="Eligibility check", village="Eligibility check", bank_account="123456789")
    errors, cleaned = portal.validate_application(data, "eligibility-check-only")
    with transaction() as (_, cur):
        existing = portal.active_application(cur, principal.identity)
    if existing:
        errors.append("an active application already exists")
    age = portal.age_on(cleaned["dob"], portal.now_ist().date()) if cleaned["dob"] else None
    return {
        "ok": True,
        "eligible": not errors,
        "errors": errors,
        "age": age,
        "assessment_date": portal.now_ist().date().isoformat(),
        "requires_complete_application": True,
    }


@safe_tool
def citizen_prepare_document_upload() -> dict[str, Any]:
    """Get a short-lived portal link for the citizen to upload age proof themselves.

    Never ask for document bytes, OTPs or passwords in conversation. After the
    portal confirms upload, pass its document_id to preview and submission.
    """
    principal = current_principal("citizen")
    _refuse_when_closed()
    return {"ok": True, **issue_document_ticket(principal.identity)}


@safe_tool
def citizen_preview_application(data: ApplicationData, document_id: str) -> dict[str, Any]:
    """Validate and show application details and declaration without submitting.

    data fields: applicant_name, dob (DD/MM/YYYY), gender, marital_status,
    husband_name (optional), village, block, bank_account, ifsc (optional).
    Identity is the signed-in citizen. document_id must be their completed portal upload.
    """
    principal = current_principal("citizen")
    _refuse_when_closed()
    normalized = _application_data(data)
    _pilot_block(normalized["block"])
    with transaction() as (_, cur):
        path = document_path(cur, principal.identity, _document_id(document_id))
        errors, cleaned = portal.validate_application(normalized, path)
        if portal.active_application(cur, principal.identity):
            errors.append("an active application already exists")
        elif cleaned["dob"] and cleaned["bank_account"] and portal.active_beneficiary(cur, cleaned):
            errors.append(portal.BENEFICIARY_EXISTS)
    preview ={key: cleaned.get(key) for key in FIELD_LIMITS}
    preview["dob"] = cleaned["dob"].strftime("%d/%m/%Y") if cleaned["dob"] else normalized["dob"]
    return {
        "ok": True,
        "can_submit": not errors,
        "errors": errors,
        "application": preview,
        "document_id": document_id,
        "declaration": DECLARATION,
    }


@safe_tool
def citizen_submit_application(data: ApplicationData, document_id: str, declaration_confirmed: StrictBool = False) -> dict[str, Any]:
    """Submit after showing the preview and the citizen explicitly agrees to its declaration.

    Never infer declaration_confirmed from a request to apply. Use only the
    citizen's portal-uploaded document ID. An existing active application prevents submission.
    """
    principal = current_principal("citizen")
    _refuse_when_closed()
    if declaration_confirmed is not True:
        raise ToolError("confirmation_required", "The citizen must explicitly agree to the declaration before submission.")
    normalized = _application_data(data)
    _pilot_block(normalized["block"])
    with transaction() as (_, cur):
        path = document_path(cur, principal.identity, _document_id(document_id))
        errors, cleaned = portal.validate_application(normalized, path)
        if errors:
            raise ToolError("validation_failed", "; ".join(errors))
        # The portal's web submission uses this same per-mobile transaction lock.
        cur.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (principal.identity,))
        if portal.active_application(cur, principal.identity):
            raise ToolError("active_application_exists", "An active application already exists. Check its status before applying again.")
        if portal.active_beneficiary(cur, cleaned):
            raise ToolError("duplicate_beneficiary", portal.BENEFICIARY_EXISTS[0].upper() + portal.BENEFICIARY_EXISTS[1:] + ".")
        application_id, application_no = portal.create_application(cur, principal.identity, cleaned)
    # After commit, as on the web form. The application exists now, so a
    # notification fault is logged and never reported as a failed submission.
    try:
        portal.send_sms(principal.identity, portal.APPLICATION_RECEIVED_SMS % application_no)
    except Exception:
        logging.getLogger("sevasetu.notifications").error("sms_delivery_failed")
    return {
        "ok": True,
        "application_id": application_id,
        "application_no": application_no,
        "status": "PENDING",
        "status_path": "/application/%d" % application_id,
        "acknowledgement_path": "/ack/%d.pdf" % application_id,
        "status_url": oauth.ISSUER + "/application/%d" % application_id,
        "acknowledgement_url": oauth.ISSUER + "/ack/%d.pdf" % application_id,
        "next_steps": "Tell the citizen the application number. An SMS confirms it. "
                      "A decision is due within %d days; otherwise it stands approved by law." % portal.SLA_DAYS,
    }


@safe_tool
def citizen_list_applications(limit: StrictInt = 20, offset: StrictInt = 0) -> dict[str, Any]:
    """List the signed-in citizen's own applications, newest first, in any block.

    Reading status works everywhere; applying and withdrawing through the
    assistant are limited to the pilot blocks.
    """
    principal = current_principal("citizen")
    _page(limit, offset)
    with transaction() as (_, cur):
        cur.execute(
            "SELECT id, application_no, applicant_name, block, status, submitted_at, decided_at "
            "FROM applications WHERE mobile = %s "
            "ORDER BY submitted_at DESC, id DESC LIMIT %s OFFSET %s",
            (principal.identity, limit + 1, offset),
        )
        rows = cur.fetchall()
    has_more = len(rows) > limit
    return {
        "ok": True,
        "applications": [_summary(row) for row in rows[:limit]],
        "has_more": has_more,
        "next_offset": offset + limit if has_more else None,
    }


@safe_tool
def citizen_application_status(application_id: StrictInt | None = None, application_no: str | None = None) -> dict[str, Any]:
    """Read the signed-in citizen's own application and its decision history.

    Give either application_id or application_no (the SSP number from the SMS).
    Works for the citizen's applications in any block; decision reasons are included.
    """
    principal = current_principal("citizen")
    condition, value = _lookup(application_id, application_no)
    with transaction() as (_, cur):
        cur.execute(
            "SELECT id, application_no, applicant_name, block, status, submitted_at, decided_at "
            "FROM applications WHERE " + condition + " AND mobile = %s "
            "ORDER BY submitted_at DESC, id DESC",
            (value, principal.identity),
        )
        row = cur.fetchone()
        if not row:
            raise ToolError("not_found", "No application with that number belongs to your sign-in.")
        cur.execute(
            "SELECT action, note, at FROM audit_log WHERE application_id = %s ORDER BY at ASC, id ASC",
            (row[0],),
        )
        audit = cur.fetchall()
    result = {
        "ok": True,
        "application": _summary(row),
        "assistant_can_withdraw": row[4] == "PENDING" and row[3] in enabled_blocks(),
        "can_reapply": row[4] in ("WITHDRAWN", "REJECTED") and not portal.window_closed(),
        "history": [{"action": entry[0], "note": entry[1], "at": _iso(entry[2])} for entry in audit],
    }
    if portal.window_closed() and row[4] == "PENDING":
        result["withdraw_warning"] = portal.WITHDRAW_WARNING
    return result


@safe_tool
def citizen_withdraw_application(application_id: StrictInt, confirmed: StrictBool = False) -> dict[str, Any]:
    """Withdraw the citizen's own PENDING application only after explicit confirmation.

    Approved, deemed-approved, rejected and already withdrawn applications cannot be withdrawn.
    """
    principal = current_principal("citizen")
    _application_id(application_id)
    if confirmed is not True:
        warning = " " + portal.WITHDRAW_WARNING if portal.window_closed() else ""
        raise ToolError("confirmation_required", "Ask the citizen to explicitly confirm withdrawal of this application." + warning)
    with transaction() as (_, cur):
        cur.execute(
            "UPDATE applications SET status = 'WITHDRAWN', decided_at = %s, decided_by = 'APPLICANT' "
            "WHERE id = %s AND mobile = %s AND block IN %s AND status = 'PENDING' RETURNING application_no",
            (portal.now_ist(), application_id, principal.identity, enabled_blocks()),
        )
        row = cur.fetchone()
        if not row:
            raise ToolError("not_withdrawable", "Only your own pending application in a pilot block can be withdrawn.")
        portal.write_audit(cur, application_id, "WITHDRAW", "applicant:%s" % principal.identity)
    return {"ok": True, "application_id": application_id, "application_no": row[0], "status": "WITHDRAWN",
            "can_reapply": not portal.window_closed()}


def register_tools(server):
    """Register only the citizen surface on its independent MCP server."""
    read = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
    for tool, title, annotations in (
        (citizen_scheme_info, "Pension scheme rules", read),
        (citizen_check_eligibility, "Check eligibility", read),
        (citizen_prepare_document_upload, "Get age-proof upload link",
         ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False)),
        (citizen_preview_application, "Preview application", read),
        (citizen_submit_application, "Submit application",
         ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False)),
        (citizen_list_applications, "List my applications", read),
        (citizen_application_status, "Application status", read),
        (citizen_withdraw_application, "Withdraw application",
         ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=True, openWorldHint=False)),
    ):
        server.tool(title=title, annotations=annotations)(sdk_tool(tool))


from sevasetu.documents import document_path, issue_document_ticket
