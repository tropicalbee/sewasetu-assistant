"""Authoritative pension rules shared by browser and MCP application channels."""

import configparser
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from importlib.resources import files
from typing import TypedDict

from .clock import now_ist

BLOCKS = ("Sonari", "Rajapara", "Dhemaji Pathar", "Borgaon", "Namti", "Khelua")
ACTIVE_STATUSES = ("PENDING", "APPROVED", "DEEMED_APPROVED")
# The portal form's own choices; both are optional.
GENDERS = ("Male", "Female", "Other")
MARITAL_STATUSES = ("Married", "Unmarried", "Widowed")


def _choice(value: str, choices: tuple[str, ...]) -> str:
    """Canonical spelling of a form choice, matched without regard to case."""
    return next((choice for choice in choices if choice.lower() == value.lower()), value)


@dataclass(frozen=True)
class PensionPolicy:
    min_age: int
    sla_days: int
    deadline: datetime
    monthly_amount_rupees: int
    blocks: tuple[str, ...] = BLOCKS


def load_policy() -> PensionPolicy:
    """Read the supplied scheme rules; deployment settings cannot override policy."""
    config = configparser.ConfigParser()
    config.read_string(files(__package__).joinpath("policy.ini").read_text(encoding="utf-8"))
    return PensionPolicy(
        min_age=config.getint("pension", "min_age"),
        sla_days=config.getint("pension", "sla_days"),
        deadline=datetime.strptime(config.get("pension", "scheme_deadline"), "%Y-%m-%d %H:%M"),
        monthly_amount_rupees=config.getint("pension", "monthly_amount_rupees"),
    )


DEFAULT_POLICY = load_policy()


class CleanedApplication(TypedDict):
    applicant_name: str
    village: str
    block: str
    gender: str
    marital_status: str
    husband_name: str
    husband_employer: str
    bank_account: str
    ifsc: str
    doc_path: str
    dob: date | None


def sanitize(value: str | None, maxlen: int = 100) -> str:
    """Trim and cap Unicode characters to the storage column width."""
    return "" if value is None else value.strip()[:maxlen]


def parse_dob(raw: str | None) -> date | None:
    try:
        return datetime.strptime((raw or "").strip(), "%d/%m/%Y").date()
    except ValueError:
        return None


def age_on(dob: date, on: date) -> int:
    return on.year - dob.year - ((on.month, on.day) < (dob.month, dob.day))


def validate_application(
    data: Mapping[str, str | None],
    doc_path: str | None,
    *,
    policy: PensionPolicy = DEFAULT_POLICY,
    clock: Callable[[], datetime] = now_ist,
) -> tuple[list[str], CleanedApplication]:
    """Return human-readable errors and normalized values without I/O."""
    errors: list[str] = []
    cleaned: CleanedApplication = {
        "applicant_name": sanitize(data.get("applicant_name")),
        "village": (data.get("village") or "").strip(),
        "block": (data.get("block") or "").strip(),
        "gender": _choice((data.get("gender") or "").strip(), GENDERS),
        "marital_status": _choice((data.get("marital_status") or "").strip(), MARITAL_STATUSES),
        "husband_name": (data.get("husband_name") or "").strip(),
        "husband_employer": "",
        "bank_account": re.sub(r"[\s-]", "", data.get("bank_account") or ""),
        "ifsc": re.sub(r"[\s-]", "", data.get("ifsc") or "").upper(),
        "doc_path": doc_path or "",
        "dob": None,
    }
    for label, key in (("full name", "applicant_name"), ("village", "village"),
                       ("block", "block"), ("bank account", "bank_account")):
        if not cleaned[key]:
            errors.append("%s is required" % label)
    if cleaned["block"] and cleaned["block"] not in policy.blocks:
        errors.append("block must be one of: " + ", ".join(policy.blocks))
    if cleaned["gender"] and cleaned["gender"] not in GENDERS:
        errors.append("gender must be one of: " + ", ".join(GENDERS))
    if cleaned["marital_status"] and cleaned["marital_status"] not in MARITAL_STATUSES:
        errors.append("marital status must be one of: " + ", ".join(MARITAL_STATUSES))
    if cleaned["bank_account"] and not re.fullmatch(r"\d{9,18}", cleaned["bank_account"]):
        errors.append("bank account number must be 9 to 18 digits")
    if cleaned["ifsc"] and not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", cleaned["ifsc"]):
        errors.append("IFSC must be 11 characters, e.g. SBIN0003077")
    current = clock()
    dob = parse_dob(data.get("dob"))
    if dob is None:
        errors.append("date of birth must be given as DD/MM/YYYY")
    else:
        cleaned["dob"] = dob
        if age_on(dob, current.date()) < policy.min_age:
            errors.append("applicant must be %d years of age or above" % policy.min_age)
    if not cleaned["doc_path"]:
        errors.append("age proof document is required")
    if current > policy.deadline:
        errors.append("the application window has closed")
    return errors, cleaned
