"""Browser session authority is independent of business and persistence services."""
from flask import session


def citizen_session_verified() -> bool:
    return bool(session.get("logged_in") and session.get("portal_mobile")
                and session.get("mobile_verified") == session.get("portal_mobile"))


def current_officer():
    """The signed-in, still-active officer, or None. Grants are re-read per request."""
    if not session.get("admin"):
        return None
    from sevasetu import portal
    from sevasetu.auth import officers
    return officers.lookup(session.get("admin_user", portal.ADMIN_USERNAME))
