"""Deployment files read as text (D8, NFR-1, NFR-4); no containers are started."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INFRA = ROOT / "infrastructure"
COMPOSE_FILES = "-f infrastructure/compose.yaml -f infrastructure/compose.https.yaml"


def read(path):
    return path.read_text(encoding="utf-8")


def services(text):
    """Top-level service blocks of a Compose file, by name."""
    body = text.split("\nservices:\n", 1)[1]
    body = re.split(r"\n(?=\S)", body, maxsplit=1)[0]
    parts = re.split(r"\n  (?=[a-z][a-z0-9_-]*:\n)", "\n" + body)
    return {part.split(":", 1)[0].strip(): part for part in parts if part.strip()}


def published_ports(block):
    match = re.search(r"\n    ports:(.*?)(?=\n    \S|\Z)", block, flags=re.S)
    return re.findall(r'-\s*"([^"]+)"', match.group(1)) if match else []


def test_only_caddy_publishes_ports_and_only_80_and_443():
    base, https = services(read(INFRA / "compose.yaml")), services(read(INFRA / "compose.https.yaml"))
    assert published_ports(https["caddy"]) == ["80:80", "443:443"]
    # The base file publishes the app for local use; the override must reset it.
    assert re.search(r"\n    ports: !reset \[\]", https["app"])
    for name in ("db", "smsgw", "scheduler"):
        assert published_ports(base[name]) == [] and published_ports(https.get(name, "")) == []


def test_caddy_proxies_to_the_app_with_hsts_and_redacted_upload_links():
    caddyfile = read(INFRA / "Caddyfile")
    assert "{$SITE_ADDRESS}" in caddyfile and "reverse_proxy app:8000" in caddyfile
    assert re.search(r'Strict-Transport-Security\s+"max-age=\d{8,}', caddyfile)
    assert re.search(r"request>uri\s+regexp\s+\S*agent-upload", caddyfile)
    assert "request>headers>Referer delete" in caddyfile
    # Caddy redirects HTTP to HTTPS on its own for a host name; nothing may turn that off.
    assert "auto_https off" not in caddyfile and "disable_redirects" not in caddyfile


def test_app_trusts_forwarded_addresses_only_from_caddy():
    https = read(INFRA / "compose.https.yaml")
    caddy_address = re.search(r"ipv4_address:\s*([\d.]+)", https).group(1)
    assert re.search(r"FORWARDED_ALLOW_IPS:\s*" + re.escape(caddy_address) + r"\s*$", https, flags=re.M)
    subnet = re.search(r"subnet:\s*([\d.]+)\.0/24", https).group(1)
    assert caddy_address.startswith(subnet + ".")


def test_https_override_requires_a_public_https_url_and_explicit_sms_mode():
    https = read(INFRA / "compose.https.yaml")
    for variable in ("PUBLIC_BASE_URL", "SITE_ADDRESS", "SMS_SIMULATED", "CADDY_IMAGE"):
        assert re.search(r"\$\{" + variable + r":\?", https), variable
    # The app refuses to start in simulated mode without the cutoff (config.py).
    assert "SMS_SIMULATED_IMPORTED_BEFORE: ${SMS_SIMULATED_IMPORTED_BEFORE" in https


def compose_variables():
    found = set()
    for name in ("compose.yaml", "compose.https.yaml", "compose.eval.yaml"):
        found |= set(re.findall(r"\$\{([A-Z_][A-Z0-9_]*)", read(INFRA / name)))
    return found


def env_example():
    entries = {}
    for line in read(INFRA / ".env.example").splitlines():
        if line.strip() and not line.lstrip().startswith("#"):
            key, _, value = line.partition("=")
            entries[key.strip()] = value
    return entries


def test_env_example_lists_every_compose_variable_with_no_values():
    entries = env_example()
    assert compose_variables() <= set(entries)
    assert all(value == "" for value in entries.values())


def test_env_example_holds_no_secret_looking_text():
    text = read(INFRA / ".env.example")
    assert not re.search(r"=[ \t]*\S", text)
    assert ".env" in read(ROOT / ".gitignore").split()


def runbook():
    return read(ROOT / "docs" / "DEPLOYMENT.md")


def test_runbook_compose_commands_use_both_files_and_known_services():
    text = runbook()
    commands = re.findall(r"^\s*docker compose .*$", text, flags=re.M)
    assert commands
    known = set(services(read(INFRA / "compose.yaml"))) | set(services(read(INFRA / "compose.https.yaml")))
    for command in commands:
        assert COMPOSE_FILES in command, command
        sub = command.split(COMPOSE_FILES, 1)[1].split()
        # Volumes hold the system of record; no runbook command removes them.
        assert not (sub and sub[0] in ("down", "rm") and ({"-v", "--volumes"} & set(sub))), command
        for verb in ("exec", "logs", "restart"):
            if sub and sub[0] == verb:
                names = [word for word in sub[1:] if not word.startswith("-")]
                assert names and names[0] in known, command


def test_runbook_files_exist():
    for path in re.findall(r"(?:infrastructure|database)/[\w./-]+\.(?:yaml|sql|sh|example)", runbook()):
        assert (ROOT / path).exists(), path


def test_runbook_covers_every_required_topic():
    text = runbook().lower()
    for topic in ("provision", "firewall", "secrets", "first start", "006_application_no_unique.sql",
                  "tester officer", "backup", "restore drill", "update", "rollback", "reboot"):
        assert topic in text, topic


def test_backup_script_dumps_database_and_uploads_and_keeps_seven_days():
    script = read(INFRA / "backup.sh")
    assert script.startswith("#!/bin/sh") and "set -eu" in script and "umask 077" in script
    assert "pg_dump -Fc" in script and "tar -C /var/sewasetu -czf - uploads" in script
    assert COMPOSE_FILES in script
    # Old backups are pruned only by their own names, in the backup directory only.
    prune = [line for line in script.splitlines() if "-delete" in line]
    assert len(prune) == 1 and "-maxdepth 1" in prune[0] and "-mtime +6" in prune[0]
    for name in ("'db-*.dump'", "'uploads-*.tar.gz'", "'db-*.dump.age'", "'uploads-*.tar.gz.age'"):
        assert name in prune[0], name


def test_backups_can_be_encrypted_and_the_runbook_says_why():
    """Dumps hold the token-signing key, officer password hashes and personal data."""
    script = read(INFRA / "backup.sh")
    assert 'age -r "$BACKUP_AGE_RECIPIENT"' in script and "BACKUP_AGE_RECIPIENT:-" in script
    # No pipeline: POSIX sh has no pipefail, so a failed dump inside a pipe would look like success.
    assert not [line for line in script.splitlines() if "pg_dump" in line and "|" in line]
    text = runbook()
    assert "signing key" in text and "BACKUP_AGE_RECIPIENT" in text and "age -d" in text
    assert "Never copy unencrypted backups off the VM" in text


def test_restore_drill_counts_files_the_same_way_on_both_sides():
    text = runbook()
    assert "find /var/sewasetu/uploads -type f | wc -l" in text
    assert "ls /var/sewasetu/uploads | wc -l" not in text


def test_runbook_warns_about_the_fixed_compose_subnet():
    assert "172.31.0.0/16" in runbook() and "172.31.0.0/16" in read(INFRA / "compose.https.yaml")


def test_local_app_port_is_loopback_only_and_passes_the_sms_mode():
    app = services(read(INFRA / "compose.yaml"))["app"]
    # Both loopbacks: on Windows, localhost resolves to ::1 first.
    assert published_ports(app) == ["127.0.0.1:8000:8000", "[::1]:8000:8000"]
    # Off unless asked for; config.py refuses simulated mode without the cutoff.
    assert "SMS_SIMULATED: ${SMS_SIMULATED:-false}" in app
    assert "SMS_SIMULATED_IMPORTED_BEFORE: ${SMS_SIMULATED_IMPORTED_BEFORE:-}" in app


EVAL = "-p sewasetu-eval -f infrastructure/compose.yaml -f infrastructure/compose.eval.yaml"


def test_evaluation_stack_uses_its_own_project_and_a_marked_empty_database():
    text = read(INFRA / "compose.eval.yaml")
    # Without -p and COMPOSE_PROJECT_NAME, this name keeps it off the handout's volumes.
    assert re.search(r"^name: sewasetu-eval$", text, flags=re.M)
    blocks = services(text)
    names = set(re.findall(r"(?:POSTGRES_DB|PGDATABASE): (\S+)", text))
    assert len(names) == 1 and re.fullmatch(r"sewasetu_eval_[a-z0-9_]+", names.pop())
    for name in ("app", "scheduler"):
        assert "PGDATABASE:" in blocks[name], name
    assert "POSTGRES_DB:" in blocks["db"]
    # The seed's init-script slot is replaced by a file that loads nothing.
    mount = re.search(r"- (\S+):/docker-entrypoint-initdb\.d/02-seed\.sql:ro", blocks["db"])
    empty = (INFRA / mount.group(1)).read_text(encoding="utf-8")
    assert not re.search(r"\b(COPY|INSERT|UPDATE|DELETE|CREATE|DROP)\b", empty, flags=re.I)


def test_evaluation_stack_is_loopback_simulated_and_runs_no_scheduler():
    blocks = services(read(INFRA / "compose.eval.yaml"))
    assert published_ports(blocks["db"]) == ["127.0.0.1:55433:5432"]
    # The harness checks the "application received" SMS on the gateway (evaluations.model --sms-gateway-url).
    assert published_ports(blocks["smsgw"]) == ["127.0.0.1:8025:8025"]
    assert 'SMS_SIMULATED: "true"' in blocks["app"]
    assert 'SMS_SIMULATED_IMPORTED_BEFORE: "2026-10-01 00:00"' in blocks["app"]
    # Fixed, so a deployment infrastructure/.env cannot point the harness's issuer or blocks elsewhere.
    assert "PUBLIC_BASE_URL: http://localhost:8000" in blocks["app"]
    assert "MCP_ENABLED_BLOCKS: Sonari,Rajapara" in blocks["app"]
    # A daily run would deem-approve fixture cases (O3's 16-day-old case) mid-suite.
    assert re.search(r"\n    profiles: \[\S+\]", blocks["scheduler"])


def test_evaluation_stack_is_documented_with_its_project_name():
    text = read(ROOT / "docs" / "EVALUATION-STACK.md")
    commands = re.findall(r"^\s*docker compose .*$", text, flags=re.M)
    assert commands and all(EVAL in command for command in commands)
    assert not [c for c in commands if re.search(r"\b(down|rm)\b.*(-v|--volumes)\b", c)]
    assert "SEWASETU_EVAL_DATABASE_URL" in text and "127.0.0.1:55433" in text
