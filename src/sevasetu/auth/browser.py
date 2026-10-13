"""Browser session authority is independent of business and persistence services."""
from flask import session


def citizen_session_verified() -> bool:
    return bool(session.get("logged_in") and session.get("portal_mobile")
                and session.get("mobile_verified") == session.get("portal_mobile"))
