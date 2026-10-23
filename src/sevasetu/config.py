"""Validated runtime configuration; pension policy is a separate scheme resource."""
import os
import secrets
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse


@dataclass(frozen=True)
class Settings:
    public_base_url: str
    secret_key: str = field(repr=False)
    admin_username: str = "admin"
    admin_password: str = field(default="", repr=False)
    sms_gateway_url: str = "http://localhost:8025"
    upload_dir: str = "local-data/uploads"
    otp_validity_seconds: int = 300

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
        return cls(public_base_url=base, secret_key=key or secrets.token_hex(32),
                   admin_username=admin_username,
                   admin_password=os.getenv("ADMIN_PASSWORD", ""),
                   sms_gateway_url=gateway,
                   upload_dir=str(Path(os.getenv("UPLOAD_DIR", "local-data/uploads")).resolve()))
