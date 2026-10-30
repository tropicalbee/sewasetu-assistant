# Deployment runbook

| | |
|---|---|
| Scope | One Linux VM, Docker Compose, Caddy for HTTPS (decision D8; [trd.md](spec/trd.md) §8, NFR-1, NFR-4) |
| Files | [compose.yaml](../infrastructure/compose.yaml) + [compose.https.yaml](../infrastructure/compose.https.yaml), [Caddyfile](../infrastructure/Caddyfile), [.env.example](../infrastructure/.env.example), [backup.sh](../infrastructure/backup.sh) |
| Who runs it | The owner. Every command below runs on the VM, from the repository directory (`/opt/sewasetu` in the examples) |
| Status | Written 27 Oct 2026; **not yet executed on a VM**. On 31 Oct, `docker compose config --quiet` on both files exited 0 and `caddy validate` passed on the Caddyfile, both on the development PC; see [STATUS](STATUS.md) |

Every Compose command uses both files, in this order. A command without the
override would publish port 8000 on the VM's loopback only and start no TLS proxy.

## What runs where

| Service | Published on the host | Notes |
|---|---|---|
| `caddy` | 80, 443 | TLS certificates in volume `caddy_data`; HTTP redirects to HTTPS; HSTS; access log on stdout with `/agent-upload/` tickets and `Referer` removed |
| `app` | none | Portal, OAuth, `/mcp/citizen`, `/mcp/officer`, `/eval-dashboard`; trusts `X-Forwarded-For` only from Caddy (`172.31.240.10`) |
| `scheduler` | none | Deemed approval then housekeeping at start-up and daily at 02:00 IST; shares the uploads volume |
| `db` | none | PostgreSQL 15, volume `pgdata` |
| `smsgw` | none | Simulated SMS gateway, internal only |

## 1. Provision

1. Create the VM: Ubuntu LTS, 2 vCPU, 4 GB RAM, 40 GB disk (NFR-9).
2. Reserve a static IP for the VM first. With `sslip.io` a changed address changes
   the host name, and every sign-in token and submitted link goes wrong. Point the
   host name at it, or use `<address>.sslip.io`. Keep the host name lower-case and
   short: upload links carry it, and a long link wraps in a terminal.
3. Install Docker Engine and the Compose plugin from Docker's repository. Check
   that `docker compose version` reports 2.24.4 or later (the override uses
   `!reset`), and that Docker starts at boot:

   ```sh
   sudo systemctl enable docker
   ```

4. Clone `main` to `/opt/sewasetu` as the deployment user, who must be in the
   `docker` group. The repository is private, so give the VM a read-only deploy key:

   ```sh
   sudo mkdir -p /opt/sewasetu
   sudo chown "$USER" /opt/sewasetu
   ssh-keygen -t ed25519 -N "" -f ~/.ssh/sewasetu_deploy
   cat ~/.ssh/sewasetu_deploy.pub
   ```

   Add the printed key on GitHub under the repository's Settings, Deploy keys, with
   write access off. Then:

   ```sh
   GIT_SSH_COMMAND='ssh -i ~/.ssh/sewasetu_deploy' git clone --branch main git@github.com:tropicalbee/sewasetu-assistant.git /opt/sewasetu
   git -C /opt/sewasetu config core.sshCommand 'ssh -i ~/.ssh/sewasetu_deploy'
   ```

## 2. Firewall

Open only SSH from your own address, plus 80 and 443:

```sh
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow from <your-address> to any port 22 proto tcp
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
```

If your own address changes, SSH stops working. The provider's web console is the
way back in.

Docker writes its own firewall rules for published ports and bypasses `ufw` for
them, so the Compose files are the real control: only `caddy` publishes ports.
Apply the same rule set in the provider's network firewall if it has one.

The override fixes the Compose network to `172.31.240.0/24` so the app can trust
Caddy's address alone. AWS default VPCs use `172.31.0.0/16`; on such a VM, pick
another private range and change `subnet`, `ip_range`, `ipv4_address` and
`FORWARDED_ALLOW_IPS` in `compose.https.yaml` together.

Known gap: the Caddyfile filters upload tickets out of the access log only.
Caddy's error log can still record a request path (for example a 502 while the
app restarts); check `logs caddy` after updates until this is closed.

## 3. Secrets

```sh
cd /opt/sewasetu
cp infrastructure/.env.example infrastructure/.env
chmod 600 infrastructure/.env
openssl rand -hex 32   # use for SECRET_KEY
openssl rand -hex 24   # use for DB_PASSWORD
```

Fill in `infrastructure/.env`:

| Variable | Value |
|---|---|
| `DB_PASSWORD`, `SECRET_KEY` | The generated values. `SECRET_KEY` must stay the same across restarts |
| `ADMIN_PASSWORD` | A private passphrase of at least 16 characters for the department account; the app refuses a shorter one on HTTPS. Never given to testers. Wrap it in single quotes if it holds `$` or `#` |
| `SITE_ADDRESS` | Host name only, e.g. `203.0.113.10.sslip.io` |
| `PUBLIC_BASE_URL` | `https://` + `SITE_ADDRESS`, no trailing slash |
| `CADDY_IMAGE` | Pinned image, see below |
| `SMS_SIMULATED` | `true` on the test deployment (D1) |
| `SMS_SIMULATED_IMPORTED_BEFORE` | `2026-10-01 00:00` (the seed ends 30 Sep 2026) |
| `COMPOSE_PROJECT_NAME` | `sewasetu` (names the volumes and images used below) |

Pin Caddy by digest:

```sh
docker pull caddy:2
docker image inspect --format '{{index .RepoDigests 0}}' caddy:2
```

Set `CADDY_IMAGE` to the printed `caddy@sha256:...` value. The Caddyfile was
validated on 31 Oct against `sha256:36c24ad91a7ff7bc4c87fe22bfa8df3c4b18da0773d73fc12ee2c52b98c0bb7e`;
a different digest means a newer Caddy that has not been checked. The `.env` file
stays on the VM only; it is ignored by Git.

## 4. First start

Validate the merged configuration (prints nothing on success):

```sh
docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml config --quiet
```

Build and start. On a fresh `pgdata` volume, PostgreSQL loads `database/schema.sql`
and then the 100,000-row seed before reporting healthy; this takes a few minutes.

```sh
docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml up -d --build
docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml ps
```

Wait until `db` and `app` show `healthy` and the others `running`.

Apply migration 006. A fresh schema already contains the index, so this is a
no-op there; on a database created from the handout schema it adds the index:

```sh
docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml exec -T db sh -c 'psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < database/migrations/006_application_no_unique.sql
```

An existing handout database instead runs `001` to `006` in order with the same
command, one file at a time.

Check the scheduler's start-up run. The 700 seeded PENDING applications are past
15 days, so the first run marks them deemed approved (F9):

```sh
docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml logs scheduler
```

Expect `deemed_approval_completed count=700` and `housekeeping_completed`.

## 5. Tester officer

One named officer for testers, blocks Sonari and Rajapara (D2). The command
prompts for the password; it is never typed on the command line. Put the
credentials only in the submission form.

```sh
docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml exec app python -m sevasetu.auth.officers add tester.officer --name "Test Block Officer" --blocks Sonari,Rajapara
docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml exec app python -m sevasetu.auth.officers list
```

## 6. Smoke checks

From a machine outside the VM, with a checkout of the repository and Python 3.10
or later (standard library only, read-only):

```sh
python3 infrastructure/smoke.py https://<site>
```

It runs every check below and exits non-zero if any fails. The same checks by hand:

```sh
curl -sS https://<site>/healthz
curl -sSI http://<site>/ | head -n 3
curl -sSI https://<site>/ | grep -i strict-transport-security
curl -sS https://<site>/.well-known/oauth-authorization-server
curl -sS -o /dev/null -w '%{http_code}\n' -X POST https://<site>/mcp/citizen
curl -sS -o /dev/null -w '%{http_code}\n' -X POST https://<site>/mcp/officer
curl -sS -o /dev/null -w '%{http_code}\n' https://<site>/eval-dashboard
curl -sS --max-time 5 http://<site>:8000/healthz
```

Expected: `{"status": "ok"}`; a redirect to HTTPS; the HSTS header; the metadata
JSON with `https://<site>` as issuer; `401` from both MCP endpoints; `200` from
the dashboard; the last command fails to connect. Then confirm the access log
never holds an upload ticket (only `/agent-upload/REDACTED` may appear):

```sh
docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml logs caddy
```

These checks cannot prove everything. A wrong host name still returns `401` on the
MCP endpoints, and the dashboard returns `200` with no report. So also open
`/eval-dashboard` and read "37 of 39 runs passed (95%)", and complete one real
sign-in from an MCP client on each endpoint.

Then add a free external uptime check on `https://<site>/healthz`. Docker restarts a
crashed container but not an unhealthy one, and nothing else tells you the site is down.

## 7. Backups

Nightly database dump and upload archive, 7 days on the VM (NFR-4).

The dump holds the token-signing key (`oauth_keys`), officer password hashes,
recent OTP rows and every applicant's mobile and bank details; the archive holds
the age proofs. Anyone with a dump could sign assistant tokens. Encrypt them:

1. On your own machine, install [age](https://age-encryption.org) and run
   `age-keygen -o sewasetu-backup-key.txt`. Keep that file off the VM; it is the
   only way to read the backups.
2. On the VM, install age (`sudo apt install age`) and put the printed public key
   (`age1...`) in the cron line as `BACKUP_AGE_RECIPIENT`. Files then end in `.age`.

Once:

```sh
sudo mkdir -p /var/backups/sewasetu
sudo chown "$USER" /var/backups/sewasetu
BACKUP_AGE_RECIPIENT=<age1-public-key> sh infrastructure/backup.sh
crontab -e
```

and add the line from the top of [backup.sh](../infrastructure/backup.sh) with
your public key. Copy the files off the VM regularly, for example from your own
machine:

```sh
scp '<user>@<site>:/var/backups/sewasetu/*.age' ./sewasetu-backups/
```

Never copy unencrypted backups off the VM. If a backup is ever exposed, treat
the signing key as compromised; replacing it is not yet scripted, so ask for a
key-rotation procedure before relying on the deployment again.

### Restore drill (before release)

Restore the latest dump into a scratch database next to the live one and compare
row counts. Nothing touches the live database. For encrypted backups, decrypt
the two files on your machine and copy them to the VM as
`/var/backups/sewasetu/drill.dump` and `drill-uploads.tar.gz`:

```sh
age -d -i sewasetu-backup-key.txt -o drill.dump db-<stamp>.dump.age
age -d -i sewasetu-backup-key.txt -o drill-uploads.tar.gz uploads-<stamp>.tar.gz.age
```

Then, on the VM:

```sh
docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml exec -T db sh -c 'createdb -U "$POSTGRES_USER" sewasetu_restore_drill'
docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml exec -T db sh -c 'pg_restore --no-owner -U "$POSTGRES_USER" -d sewasetu_restore_drill' < /var/backups/sewasetu/drill.dump
docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml exec -T db sh -c 'for d in "$POSTGRES_DB" sewasetu_restore_drill; do psql -At -U "$POSTGRES_USER" -d "$d" -c "SELECT (SELECT count(*) FROM applications), (SELECT count(*) FROM audit_log), (SELECT count(*) FROM portal_users), (SELECT count(*) FROM officers)"; done'
tar -tzf /var/backups/sewasetu/drill-uploads.tar.gz | grep -c -v '/$'
docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml exec -T app sh -c 'find /var/sewasetu/uploads -type f | wc -l'
```

The two count lines must match (allowing for activity since the dump), as must
the two file counts. Record the outputs in [STATUS](STATUS.md). Then remove the
scratch database, and delete the decrypted drill copies from the VM and your machine:

```sh
docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml exec -T db sh -c 'dropdb -U "$POSTGRES_USER" sewasetu_restore_drill'
```

## 8. Update

Keep the running images for rollback, then update:

```sh
docker image tag sewasetu-app:latest sewasetu-app:rollback
docker image tag sewasetu-scheduler:latest sewasetu-scheduler:rollback
BACKUP_AGE_RECIPIENT=<age1-public-key> sh infrastructure/backup.sh
git pull
docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml up -d --build
docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml restart caddy
docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml ps
```

`app` must return to `healthy`. Repeat the smoke checks. New migrations, if any,
are applied with the command in section 4. `restart caddy` makes it read a changed
Caddyfile. A new dashboard report needs no rebuild: `git pull` is enough.

## 9. Rollback

```sh
docker image tag sewasetu-app:rollback sewasetu-app:latest
docker image tag sewasetu-scheduler:rollback sewasetu-scheduler:latest
docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml up -d --no-build
docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml ps
```

Migrations are additive, so the previous image runs on the newer schema. Restore
a database backup only if data was damaged, and only after a restore drill of
that file; it replaces every change since the dump.

### Restore for real

Owner-run only. It overwrites live data. Decrypt the two files as in the drill, put
them on the VM as `/var/backups/sewasetu/restore.dump` and `restore-uploads.tar.gz`, then:

```sh
docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml stop app scheduler
docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml exec -T db sh -c 'pg_restore --clean --if-exists --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB"' < /var/backups/sewasetu/restore.dump
docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml run --rm --no-deps -T app sh -c 'tar -C /var/sewasetu -xzf -' < /var/backups/sewasetu/restore-uploads.tar.gz
docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml start app scheduler
```

Then repeat the smoke checks and delete the decrypted copies.

## 10. Reboot check (NFR-1)

```sh
sudo reboot
```

After the VM is back, without any other command:

```sh
docker compose -f infrastructure/compose.yaml -f infrastructure/compose.https.yaml ps
curl -sS https://<site>/healthz
```

All services must be running again (`restart: unless-stopped`) and `app` healthy.

## Never

- Run `down -v`, `docker volume rm` or `docker system prune` on the VM: the
  volumes hold the system of record, the proofs and the certificates.
- Publish the database, the SMS gateway or port 8000.
- Commit `infrastructure/.env` or paste its values into an issue or chat.
