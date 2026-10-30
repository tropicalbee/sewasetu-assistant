"""Authoritative pension rules shared by browser and MCP application channels."""

import configparser
import re
import unicodedata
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
# Database column widths, so both channels refuse the same text instead of failing or cutting it.
TEXT_LIMITS = (("full name", "applicant_name", 100), ("village", "village", 100),
               ("husband's name", "husband_name", 100))


def _choice(value: str, choices: tuple[str, ...]) -> str:
    """Canonical spelling of a form choice, matched without regard to case."""
    return next((choice for choice in choices if choice.lower() == value.lower()), value)


def canonical_block(value: str) -> str:
    """The listed spelling of a block; an unknown block stays as given and is refused later."""
    return _choice(value, BLOCKS)


@dataclass(frozen=True)
class PensionPolicy:
    min_age: int
    sla_days: int
    deadline: datetime
    monthly_amount_rupees: int
    blocks: tuple[str, ...] = BLOCKS
    max_plausible_age: int = 120


def load_policy() -> PensionPolicy:
    """Read the supplied scheme rules; deployment settings cannot override policy."""
    config = configparser.ConfigParser()
    config.read_string(files(__package__).joinpath("policy.ini").read_text(encoding="utf-8"))
    return PensionPolicy(
        min_age=config.getint("pension", "min_age"),
        sla_days=config.getint("pension", "sla_days"),
        deadline=datetime.strptime(config.get("pension", "scheme_deadline"), "%Y-%m-%d %H:%M"),
        monthly_amount_rupees=config.getint("pension", "monthly_amount_rupees"),
        max_plausible_age=config.getint("pension", "max_plausible_age"),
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


def parse_dob(raw: str | None) -> date | None:
    raw = (raw or "").strip()
    if not raw.isascii():
        return None
    try:
        return datetime.strptime(raw, "%d/%m/%Y").date()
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
        "applicant_name": (data.get("applicant_name") or "").strip(),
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
    for label, key, limit in TEXT_LIMITS:
        if len(cleaned[key]) > limit:
            errors.append("%s must be at most %d characters" % (label, limit))
        # This text reaches officers' screens and assistants; it stays on one line.
        if any(unicodedata.category(character) == "Cc" for character in cleaned[key]):
            errors.append("%s must not contain line breaks or control characters" % label)
    if cleaned["applicant_name"] and not any(character.isalpha() for character in cleaned["applicant_name"]):
        errors.append("full name must contain letters")
    if cleaned["block"] and cleaned["block"] not in policy.blocks:
        errors.append("block must be one of: " + ", ".join(policy.blocks))
    if cleaned["gender"] and cleaned["gender"] not in GENDERS:
        errors.append("gender must be one of: " + ", ".join(GENDERS))
    if cleaned["marital_status"] and cleaned["marital_status"] not in MARITAL_STATUSES:
        errors.append("marital status must be one of: " + ", ".join(MARITAL_STATUSES))
    # ASCII only: the same account in another script would pass the one-person rule.
    if cleaned["bank_account"] and not re.fullmatch(r"[0-9]{9,18}", cleaned["bank_account"]):
        errors.append("bank account number must be 9 to 18 digits")
    elif cleaned["bank_account"] and not cleaned["bank_account"].strip("0"):
        errors.append("bank account number cannot be all zeros")
    if cleaned["ifsc"] and not re.fullmatch(r"[A-Z]{4}0[A-Z0-9]{6}", cleaned["ifsc"]):
        errors.append("IFSC must be 11 characters, e.g. SBIN0003077")
    current = clock()
    dob = parse_dob(data.get("dob"))
    if dob is None:
        errors.append("date of birth must be given as DD/MM/YYYY")
    else:
        cleaned["dob"] = dob
        age = age_on(dob, current.date())
        if age < policy.min_age:
            errors.append("applicant must be %d years of age or above" % policy.min_age)
        elif age > policy.max_plausible_age:
            errors.append("this date of birth is not possible; check the year")
    if not cleaned["doc_path"]:
        errors.append("age proof document is required")
    if current > policy.deadline:
        errors.append("the application window has closed")
    return errors, cleaned
