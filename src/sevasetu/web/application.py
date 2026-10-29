"""Flask composition root; route modules have no application creation side effects."""
import re
from pathlib import Path

from flask import Flask, request

from sevasetu import portal

# Upload links carry their single-use ticket in the path (D4).
UPLOAD_TICKET = re.compile(r"^/agent-upload/[^/]+")


class Portal(Flask):
    def log_exception(self, exc_info):
        """Flask's unhandled-error log line, with any upload ticket replaced."""
        path = UPLOAD_TICKET.sub("/agent-upload/REDACTED", request.path)
        self.logger.error("Exception on %s [%s]", path, request.method, exc_info=exc_info)


def create_app() -> Flask:
    settings = portal.SETTINGS
    resources = Path(__file__).parent
    app = Portal("sevasetu", template_folder=str(resources / "templates"),
                static_folder=str(resources / "static"), static_url_path="/static")
    app.secret_key = settings.secret_key
    app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax",
                      SESSION_COOKIE_SECURE=settings.secure_cookie,
                      PERMANENT_SESSION_LIFETIME=7200, MAX_CONTENT_LENGTH=6 * 1024 * 1024)
    from . import public, citizen, admin, documents, security
    for module in (public, citizen, admin, documents, security):
        module.register_routes(app)
    from sevasetu.auth import simulated_sms
    # The test-deployment banner appears on every page in simulated mode.
    app.context_processor(simulated_sms.template_context)
    from sevasetu.auth.oauth import oauth
    from .evaluations import eval_dashboard
    app.register_blueprint(oauth)
    app.register_blueprint(eval_dashboard)
    return app


app = create_app()
