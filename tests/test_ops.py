"""Operational readiness that can be checked without starting containers."""
import re
from pathlib import Path

from sevasetu.database import connection
from sevasetu.web.application import app as web_app

ROOT = Path(__file__).resolve().parents[1]


def test_healthz_reports_database_ready(portal_db):
    response = web_app.test_client().get("/healthz")
    assert response.status_code == 200 and response.json == {"status": "ok"}
    assert response.headers["Cache-Control"] == "no-store"


def test_healthz_reports_unavailable_without_details(portal_db, monkeypatch):
    def broken():
        raise RuntimeError("host=db password=secret")
    monkeypatch.setattr(connection, "connect", broken)
    response = web_app.test_client().get("/healthz")
    assert response.status_code == 503 and response.json == {"status": "unavailable"}
    assert b"secret" not in response.data


def test_pages_are_phone_friendly(portal_db):
    page = web_app.test_client().get("/").data.decode()
    assert '<meta name="viewport" content="width=device-width, initial-scale=1">' in page


def test_containers_run_unprivileged_with_health_and_proxy_headers():
    portal = (ROOT / "infrastructure/docker/portal.Dockerfile").read_text(encoding="utf-8")
    assert "USER sevasetu" in portal and "HEALTHCHECK" in portal and "/healthz" in portal
    assert '"--proxy-headers"' in portal and "FORWARDED_ALLOW_IPS" in portal
    sms = (ROOT / "infrastructure/docker/sms_gateway.Dockerfile").read_text(encoding="utf-8")
    assert "USER smsgw" in sms


def test_compose_restarts_services_and_waits_for_healthy_database():
    compose = (ROOT / "infrastructure/compose.yaml").read_text(encoding="utf-8")
    assert compose.count("restart: unless-stopped") == 4
    assert "pg_isready" in compose
    assert compose.count("condition: service_healthy") == 2
    assert "down -v" not in compose


def test_database_is_healthy_only_after_first_start_initialisation():
    # The image loads schema and seed on a temporary server that listens only on
    # the Unix socket; a socket probe would report healthy during the seed load.
    compose = (ROOT / "infrastructure/compose.yaml").read_text(encoding="utf-8")
    probe = next(line for line in compose.splitlines() if "pg_isready" in line)
    assert "-h 127.0.0.1" in probe
    # The 100,000-row seed must load before the probe's failures start to count.
    assert re.search(r"start_period: (\d+)s", compose) and int(re.search(r"start_period: (\d+)s", compose).group(1)) >= 300
