"""Validated runtime configuration; pension policy is a separate scheme resource."""
import os
import secrets
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

SIMULATOR_HOSTS = ("smsgw", "localhost", "127.0.0.1", "::1")

@dataclass(frozen=True)
class Settings:
    public_base_url: str
    secret_key: str = field(repr=False)
    admin_username: str = "admin"
    admin_password: str = field(default="", repr=False)
    sms_gateway_url: str = "http://localhost:8025"
    upload_dir: str = "local-data/uploads"
    otp_validity_seconds: int = 300
    # Test deployments only: show testers their own OTP messages (decision D1).
    sms_simulated: bool = False
    sms_simulated_imported_before: datetime | None = None

    @property
    def secure_cookie(self) -> bool:
        return urlparse(self.public_base_url).scheme == "https"

    @classmethod
    def from_environment(cls) -> "Settings":
        base = os.getenv("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/")
        gateway = os.getenv("SMS_GATEWAY_URL", "http://localhost:8025").rstrip("/")
        for label, value in (("PUBLIC_BASE_URL", base), ("SMS_GATEWAY_URL", gateway)):
            parsed = urlparse(value)
            if (parsed.scheme not in ("http", "https") or not parsed.hostname
                    or parsed.username or parsed.password or parsed.query or parsed.fragment):
                raise ValueError(f"{label} must be an HTTP(S) URL without credentials, query or fragment")
            try:
                _ = parsed.port
            except ValueError:
                raise ValueError(f"{label} has an invalid port") from None
        base = urlparse(base).geturl()
        gateway = urlparse(gateway).geturl()
        admin_username = os.getenv("ADMIN_USERNAME", "admin")
        # Recorded as decided_by and "officer:<name>" in 50-character columns.
        if not admin_username or len(admin_username) > 40:
            raise ValueError("ADMIN_USERNAME must be 1 to 40 characters")
        key = os.getenv("SECRET_KEY", "")
        if urlparse(base).scheme == "https" and len(key) < 32:
            raise ValueError("Set SECRET_KEY to a private value of at least 32 characters for HTTPS")
        admin_password = os.getenv("ADMIN_PASSWORD", "")
        # Empty disables the login. This one account can read every OTP in the simulated gateway.
        if urlparse(base).scheme == "https" and 0 < len(admin_password) < 16:
            raise ValueError("Set ADMIN_PASSWORD to at least 16 characters for HTTPS")
        simulated, imported_before = _simulated_sms_settings()
        if simulated and urlparse(gateway).hostname not in SIMULATOR_HOSTS:
            # The panel shows the gateway's inbox; never a real provider's.
            raise ValueError("SMS_SIMULATED=true requires SMS_GATEWAY_URL to be the internal simulator (smsgw or localhost)")
        return cls(public_base_url=base, secret_key=key or secrets.token_hex(32),
                   admin_username=admin_username,
                   admin_password=admin_password,
                   sms_gateway_url=gateway,
                   upload_dir=str(Path(os.getenv("UPLOAD_DIR", "local-data/uploads")).resolve()),
                   sms_simulated=simulated, sms_simulated_imported_before=imported_before)


def _simulated_sms_settings() -> tuple[bool, datetime | None]:
    flag = os.getenv("SMS_SIMULATED", "false").strip().lower()
    if flag not in ("true", "false", ""):
        raise ValueError("SMS_SIMULATED must be true or false")
    raw = os.getenv("SMS_SIMULATED_IMPORTED_BEFORE", "").strip()
    imported_before = None
    if raw:
        try:
            imported_before = datetime.fromisoformat(raw)
        except ValueError:
            imported_before = None
        if imported_before is None or imported_before.tzinfo is not None:
            raise ValueError("SMS_SIMULATED_IMPORTED_BEFORE must be an IST date and time such as 2026-10-01 00:00")
    if flag == "true" and imported_before is None:
        # Without the cutoff, imported citizens' numbers could be signed in through the panel.
        raise ValueError("SMS_SIMULATED=true requires SMS_SIMULATED_IMPORTED_BEFORE")
    return flag == "true", imported_before
