# FuelTrack — Operations Runbook (pilot)

Audience: the GASCO IT administrator who runs the pilot server. Every command below runs on the
Linux VM in `/opt/fueltrack` unless stated. `C` is shorthand for the production compose command:

```bash
alias C='docker compose -f docker-compose.prod.yml --env-file .env.prod'
```

All of these procedures were rehearsed on a local production stack on 2026-12-01 (see
`TESTING_REPORT.md`, Phase 6). The parts marked **[IT]** depend on GASCO IT decisions that were
still open at that date.

---

## 1. Server requirements

| Item | Pilot sizing |
|---|---|
| OS | Ubuntu 22.04/24.04 LTS or RHEL 9 (any Linux with Docker Engine 24+ and Compose v2) |
| CPU / RAM | 2 vCPU / 4 GB (measured: 20 drivers submitting at once peaks well under this) |
| Disk | 40 GB system + **50 GB data** (photos: about 1.5 MB per fill × 2 photos × 40 fills/day × 84 days ≈ 10 GB) |
| Backup target | A second location off the VM (file share or backup system) for `/var/backups/fueltrack` |
| Time | NTP enabled. Fill times and the audit trail depend on the clock. |
| Ports | 443 (HTTPS) and 80 (redirect only) from the phone network path and office network **[IT]** |

Nothing else is installed on the host: Python, Node and PostgreSQL all run inside containers.

## 2. First installation

1. **Code.** Copy the release (git tag or archive) to `/opt/fueltrack`.
2. **Secrets.** `cp .env.prod.example .env.prod && chmod 600 .env.prod`, then fill in every empty
   value with `openssl rand -base64 36`. Keep a copy of `.env.prod` in the GASCO password vault.
3. **Certificate [IT].** Place `fullchain.pem` (certificate + intermediates) and `privkey.pem` in
   `deploy/tls/` (`chmod 600 deploy/tls/privkey.pem`). The certificate's name must match the
   address the phones use (for example `fueltrack.gasco.internal`).
   - If it comes from a **GASCO internal CA**, Android apps do not trust that CA by default
     (Android 7+ ignores user-installed CAs). Before building the APK, the CA certificate must be
     bundled in the app (`res/raw` + `network_security_config.xml`). This is a small mobile
     change, made once the CA is known.
   - With a public CA certificate, nothing extra is needed.
4. **Start.** `C up -d --build`.
   - The `migrate` service creates the schema as the owner and grants the API's
     least-privilege role.
   - `C ps` should show `db` and `api` as *healthy* and `web` as *Up*.
5. **First administrator.** `C run --rm migrate python -m scripts.create_admin --employee-no <no>
   --name-ar "<name>"` (prompts for the password; this account is the system administrator, who
   then creates the fleet admin and supervisor accounts in the web app).
6. **Security check.** Run §8 and expect `29/29 checks passed`.
7. **Backups.** Do §5.1, then take a manual backup and do one restore drill (§5.3) **before go-live**.
8. **Master data.** Import departments/areas, then vehicles, drivers and assignments, with the
   web wizard (`docs/IMPORT_GUIDE.md`). Always use the dry run first.
9. **Driver app.** Build the release APK with the real URL (`docs/MOBILE_RELEASE.md`):
   `--dart-define=API_BASE_URL=https://<server-name>`. Install it on the pilot phones, then run
   `docs/MOBILE_DEVICE_TEST.md` on one phone before handing the rest out.

## 3. Network path for the phones [IT]

The phones must reach `https://<server-name>`. In order of preference:

1. **Company VPN / MDM per-app VPN.** The server stays internal; only enrolled phones reach it.
2. **DMZ reverse proxy** with TLS, rate limiting and an allow-list in front of the VM.
3. **Private APN** from the mobile operator.

The nginx login limit (30 per minute per IP, burst 20) is sized for phones that share one VPN/NAT
address. **Do not expose the server directly to the internet** without option 2.

## 4. Daily operation

| Task | Command / where |
|---|---|
| Status | `C ps`, or `curl -sk https://localhost/api/v1/health` (`{"status":"ok",...,"database":"ok"}`) |
| Logs (JSON, one line per request) | `C logs --since 1h api`, `C logs web` |
| Log rotation | Automatic: 5 × 10 MB per container (compose `logging`), no host setup needed |
| Disk | `df -h /var/lib/docker /var/backups`. Investigate at 80 %. |
| Backups ran? | `systemctl list-timers fueltrack-backup*`, `journalctl -u fueltrack-backup -n 20` |

Suggested monitoring: an HTTP check of `/api/v1/health` every minute (alert on non-200), plus a
disk alert at 80 %.

## 5. Backups

What is backed up:

- the database (`pg_dump`, consistent while the system runs);
- all photo evidence (`/data/uploads`).

Both are encrypted with AES-256 (OpenSSL, PBKDF2) and checksummed. Nothing unencrypted is
written to disk.

### 5.1 Set up (once)

```bash
sudo mkdir -p /etc/fueltrack /var/backups/fueltrack
openssl rand -base64 48 | sudo tee /etc/fueltrack/backup.key >/dev/null
sudo chmod 600 /etc/fueltrack/backup.key
sudo cp deploy/systemd/fueltrack-backup.* /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now fueltrack-backup.timer
```

> **Store a copy of `backup.key` in the GASCO password vault, away from the server.** Without it
> the backups cannot be read. Without the vault copy, losing the VM means losing the backups too.

Copy `/var/backups/fueltrack` to the off-VM backup location nightly (GASCO backup agent or
`rsync`) **[IT]**. Retention on the VM is 30 days (`FUELTRACK_BACKUP_KEEP_DAYS`).

### 5.2 Manual backup

`sudo -E deploy/backup.sh` prints `backup <STAMP> written to ...`.

- A failed run prints `backup FAILED` and removes its partial files.
- Each backup consists of three files: `fueltrack-db-<STAMP>.dump.enc`,
  `fueltrack-uploads-<STAMP>.tar.enc` and `fueltrack-<STAMP>.sha256`.

### 5.3 Restore (and the monthly restore drill)

```bash
sudo -E deploy/restore.sh 20261201T020000Z
```

The script works in this order:

1. Verifies the checksums. It refuses to continue if they do not match.
2. Stops `web`.
3. Restores the database (`--clean`, single transaction).
4. Restores the photos.
5. Re-applies the database grants.
6. Starts `web` again.

After a restore, run §8 and spot-check a few recent transactions and their photos in the web app.

**Drill:** once a month, restore the latest backup onto a *separate* test stack. Set
`COMPOSE_PROJECT_NAME=fueltrack_drill` in a copy of `.env.prod` with different ports. Confirm
the record counts match production. Record the date in the pilot log.

## 6. Updating to a new release

1. `deploy/backup.sh` (always back up before an update).
2. Get the new release into `/opt/fueltrack` and set `FUELTRACK_VERSION=<new>` in `.env.prod`.
3. `C up -d --build`. `migrate` applies the database changes, then the API restarts.
4. Run §8.
5. If a new driver app is required, raise `FUELTRACK_MOBILE_MIN_VERSION` **only after** the new
   APK is on every phone. Older apps then show "update required".

**Rollback:**

- Set `FUELTRACK_VERSION` back to the previous tag and run `C up -d`.
- If the release changed the database, restore the backup from step 1 (§5.3).

## 7. Incidents

| Situation | Action |
|---|---|
| Driver phone lost or stolen | Web → Users → driver → Devices → **Revoke**. The phone is signed out at its next request, and its unsent fills stay on that phone. |
| User forgot password / locked out | Web → Users → **Reset password** (temporary password, change forced at sign-in), or **Unlock**. Locks also expire after 15 min. |
| Employee leaves | Web → Users → edit → status **Inactive** (never delete: the audit trail keeps their history). Reassign their vehicles. |
| Suspected account compromise | Reset that user's password. This revokes all their sessions immediately. |
| Suspected server compromise | Change `FUELTRACK_JWT_SECRET` and run `C up -d` (signs everyone out). Change DB passwords, check `audit_log`, and contact GASCO security. |
| Certificate renewal | Replace both files in `deploy/tls/`, then `C exec web nginx -s reload`. Phones need nothing, unless the CA changes. |
| API unhealthy | `C logs --tail 200 api`. Check the DB: `C ps db`. Restart: `C restart api`. |
| Disk full | Check `docker system df` and `/var/backups`. Never delete files in the `uploads` volume: they are evidence. |

## 8. Security check after every deployment

```bash
docker build -t fueltrack-checks --target dev ./backend   # once; has httpx
docker run --rm --network fueltrack_default -v "$PWD/deploy/checks:/c:ro" fueltrack-checks \
  python -I -W ignore /c/security_smoke.py https://web http://web <test-driver-no> <password>
```

Use a dedicated **test driver account** assigned to a test vehicle. The check creates one small
"partial" fill dated 2026-01-01 for it; reject that fill afterwards. Expected result:
`29/29 checks passed`.

The check covers:

- the HTTPS redirect, TLS ≥ 1.2, HSTS, CSP and security headers;
- that the API docs are hidden and anonymous requests get 401;
- that role limits hold and unknown IDs return 404;
- that disguised SVG/HTML uploads and oversized uploads are refused;
- that login rate limiting works and a forged `X-Forwarded-For` is ignored.

## 9. Where things are

| What | Where |
|---|---|
| Configuration and secrets | `/opt/fueltrack/.env.prod` (600) |
| Certificate | `/opt/fueltrack/deploy/tls/` |
| Database | Docker volume `fueltrack_db-data` |
| Photos | Docker volume `fueltrack_uploads` |
| Backups | `/var/backups/fueltrack` (+ off-VM copy) |
| Backup key | `/etc/fueltrack/backup.key` (+ password vault) |
| Audit trail | Table `audit_log` (append-only, enforced by a database trigger) |
