"""Guard package boundaries and resources used by the installed application."""
import ast
from pathlib import Path
import tomllib

from sevasetu import portal
from sevasetu.config import Settings
from sevasetu.domain.pension import DEFAULT_POLICY
from sevasetu.web.application import create_app
import pytest


ROOT = Path(__file__).resolve().parents[1]


def test_business_and_database_modules_do_not_import_http_or_mcp():
    files = [ROOT / "src/sevasetu/portal.py"]
    for directory in ("domain", "database"):
        files.extend((ROOT / "src/sevasetu" / directory).glob("*.py"))
    forbidden = {"flask", "starlette", "mcp", "sevasetu.web", "sevasetu.mcp"}
    for file in files:
        tree = ast.parse(file.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            modules = ([node.module or ""] if isinstance(node, ast.ImportFrom) else
                       [alias.name for alias in node.names] if isinstance(node, ast.Import) else [])
            assert not any(module == prefix or module.startswith(prefix + ".")
                           for module in modules for prefix in forbidden), file


def test_http_and_auth_modules_do_not_depend_on_mcp_sdk():
    for directory in ("web", "auth"):
        for file in (ROOT / "src/sevasetu" / directory).glob("*.py"):
            tree = ast.parse(file.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                modules = ([node.module or ""] if isinstance(node, ast.ImportFrom) else
                           [alias.name for alias in node.names] if isinstance(node, ast.Import) else [])
                assert not any(module == "mcp" or module.startswith(("mcp.", "sevasetu.mcp"))
                               for module in modules), file


def test_factory_preserves_public_routes_and_frontend_resources():
    app = create_app()
    urls = {rule.rule for rule in app.url_map.iter_rules()}
    assert {"/", "/apply", "/status", "/admin", "/oauth/authorize", "/oauth/token",
            "/eval-dashboard", "/agent-upload/<ticket>"} <= urls
    with app.test_client() as client:
        assert client.get("/").status_code == 200
        css = client.get("/static/css/portal.css")
        assert css.status_code == 200 and b".header" in css.data


def test_packaging_declares_runtime_resources_and_excludes_dev_clients():
    metadata = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert metadata["tool"]["setuptools"]["packages"]["find"]["where"] == ["src"]
    resources = metadata["tool"]["setuptools"]["package-data"]
    assert "policy.ini" in resources["sevasetu.domain"]
    assert "personas.json" in resources["sevasetu.evaluation"]
    assert "templates/*.html" in resources["sevasetu.web"]
    assert not (ROOT / "src/evaluations").exists()
    assert DEFAULT_POLICY.min_age == 60 and DEFAULT_POLICY.sla_days == 15


def test_configuration_has_no_embedded_database_password(monkeypatch):
    from sevasetu.database import connection
    captured = {}
    def record(*args, **kwargs):
        captured.update(kwargs)
        return object()
    for name in ("DATABASE_URL", "PGPASSWORD"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(connection.psycopg2, "connect", record)
    connection.connect()
    assert "password" not in captured


@pytest.mark.parametrize("url", ["ftp://host", "https://user:secret@host", "https://host/?token=x"])
def test_configuration_rejects_unsafe_public_urls(monkeypatch, url):
    monkeypatch.setenv("PUBLIC_BASE_URL", url)
    with pytest.raises(ValueError):
        Settings.from_environment()


@pytest.mark.parametrize("scheme", ["https", "HTTPS", "Https"])
def test_https_requires_private_session_key_and_redacts_secrets(monkeypatch, scheme):
    monkeypatch.setenv("PUBLIC_BASE_URL", scheme + "://portal.example")
    monkeypatch.setenv("SECRET_KEY", "short")
    with pytest.raises(ValueError):
        Settings.from_environment()
    monkeypatch.setenv("SECRET_KEY", "s" * 32)
    monkeypatch.setenv("ADMIN_PASSWORD", "private-password")
    settings = Settings.from_environment()
    assert settings.secure_cookie
    assert settings.public_base_url == "https://portal.example"
    assert "private-password" not in repr(settings) and "s" * 32 not in repr(settings)
