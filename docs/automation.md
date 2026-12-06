# Platform automation

The optional control panel runs at http://127.0.0.1:8088 on the server. For remote management, use an SSH tunnel: `ssh -L 8088:127.0.0.1:8088 user@server`. The panel requires the PANEL_USER and PANEL_PASSWORD from .env. It is read-only, consumes a sanitized JSON snapshot, and has no Docker socket or privileged API. Refresh data with `./homelab snapshot`. The frontend supports English, Portuguese and Spanish for status and navigation labels. It displays configured services, container state, healthcheck status, and warnings when proxy data is unavailable or the snapshot is older than three minutes. The browser refreshes every 30 seconds; that does not run Docker commands.

### Automatic snapshot refresh

The optional systemd **user** timer calls the existing host CLI every minute. It requires the same trusted account that owns the checkout and already has Docker access. Do not grant Docker access to the panel container or install a root timer in a user-writable checkout. The sample assumes the repository lives at `~/homelab-network-stack`; adjust both paths in the service file if needed.

```sh
mkdir -p ~/.config/systemd/user
cp deploy/homelab-snapshot.{service,timer} ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now homelab-snapshot.timer
systemctl --user list-timers homelab-snapshot.timer
```

If the host CLI is locked during an update or backup, the refresh fails safely and the next timer cycle retries. User timers normally run while the user manager is active; persistent operation after logout may require an administrator to enable linger for that account. Snapshot data contains local infrastructure metadata, not credentials; restrict local access to the checkout if this metadata is sensitive. The panel is still read-only.

## Optional tools

```sh
./homelab enable panel speedtest latency
./homelab enable logs
```

LibreSpeed uses port 8765, SmokePing 8085, and Dozzle binds to localhost:8086. Dozzle is explicitly opt-in because Docker socket access effectively grants host privileges even with a read-only mount. Do not expose it to the LAN or internet; use an SSH tunnel. Configure SmokePing targets in its persistent configuration using the upstream guide. No external speed-test service is required.

## Discovery and migration

Label an existing Docker service with homelab.enable=true, homelab.name=app, homelab.port=8080 (published TCP port), optionally homelab.scheme=http. Preview `./homelab discover` and apply with `./homelab discover --apply`. Only explicitly labeled containers with a reachable published LAN port are eligible. The CLI never auto-exposes unlabeled containers.

```sh
./homelab export services.json
./homelab import services.json
./homelab import services.json --apply
./homelab pair-beszel
```

The export is a portable HTTP route manifest, not a full backup of certificates, access lists or advanced proxy settings. Import refuses conflicting routes; preview before applying. Beszel pairing still requires creating a system in its hub and entering its key/token at the hidden prompts.

## Encrypted incremental backup

Install Restic on the host. Set RESTIC_REPOSITORY and RESTIC_PASSWORD_FILE in .env. Create a password file with mode 600 and keep an offline copy of the recovery password. Use an independent disk or supported remote repository.

```sh
./homelab restic init
./homelab restic backup --remove-local
./homelab restic check --read-data
./homelab restic snapshots
./homelab restic restore latest /path/to/empty/recovery
```

The command first creates a consistent local backup (brief outage), then uploads it into the encrypted Restic repository. --remove-local deletes the staging copy only after backup and repository check succeed. A failed run can leave a sensitive plaintext staging copy. Restic deduplication applies to the archived files, not necessarily optimally to changing compressed archives. The full-data check reads and verifies repository contents and may be expensive for large repositories. Restore into a new or empty mode-0700 directory. The latest snapshot selection is restricted to the homelab tag; for a specific snapshot ID, verify its identity yourself. Find its manifest, run `./homelab backup-verify /path/to/backup`, then use the existing trusted-restore command on a clean host. The verifier requires the environment and all three core volume archives, rejects symlinks and mismatched SHA-256 checksums, and does not touch Docker. Checksums establish consistency, not authenticity; only restore trusted archives.

Schedule using the provided systemd units: copy both files to /etc/systemd/system, edit WorkingDirectory and ExecStart for your checkout, then enable the timer. The default runs daily at 03:30 local time; review downtime and privileges before enabling. The CLI serializes operations with a non-blocking lock in the checkout. Direct Docker commands and other checkouts bypass this lock.

## Updates and rollback

`./homelab lock-images` records repository digests for running upstream images in state/images.lock.json. Use the override with `docker compose -f compose.yaml -f state/images.lock.json --profile ... up -d` after reviewing the manifest. Keep a matching backup; reverting images does not undo database migrations. The explicit CLI rollback command is `./homelab rollback state/images.lock.json --confirm`; it backs up current data before applying the selected immutable images. It does not reverse database migrations. Renovate configuration is supplied; enable the Renovate app for automated PRs. New optional image defaults are rolling until a digest is recorded.

## Remaining boundaries

DNS cluster pairing still uses the native upstream UI. The panel does not modify DNS, proxy, certificates or containers. The CI matrix targets AMD64 and ARM64; consult its actual results for supported deployments.

## Private TLS and renewal

```sh
./homelab enable pki
./homelab add jellyfin --port 8096
./homelab tls jellyfin
./homelab tls-renew
```

The TLS command uses the default local Step CA JWK provisioner and imports a managed custom certificate into NPM. It requires the stack's original CA provisioning credentials and one domain per proxy host. Fresh deployments generate STEP_CA_INIT_PASSWORD. For an existing CA, set that variable to the original admin provisioner password from your secure records; changing it does not reset existing CA credentials. Never delete CA volumes to recover a password. After upload, the CLI waits up to 45 seconds for Nginx to serve the exact new leaf certificate, validating hostname and trust chain with the local CA. It refuses to replace an existing unmanaged certificate unless --replace is supplied. Install the public CA root on clients and use the provided hourly systemd timer to check certificates approaching expiration. The timer is opt-in; deploy the service and timer units as with backups. Do not expose the NPM management API to untrusted networks; private keys traverse the local HTTP admin endpoint. Custom CA installations may need manual certificate management.

## Automatic Kuma monitor creation

Install the pinned optional dependency in a dedicated virtual environment (Python 3.10+ recommended), then use that interpreter to run the CLI:

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements-automation.txt
./homelab monitor-sync
./homelab monitor-sync --apply
```

The CLI previews and creates missing monitors for enabled local proxy hosts, using their backend URLs. It does not modify existing conflicting monitors or disable certificate verification. The third-party Kuma 2.x API wrapper is version-sensitive; initialize the Kuma admin account first and provide credentials at the prompts. Configure notifications in Kuma itself.

Batch discovery and import validate all candidate routes and known existing conflicts before creating any route. Kuma synchronization similarly checks all existing monitor names before creating missing monitors. These are preflight checks, not transactions: concurrent external edits or API failures can still leave partial changes. Re-run after resolving the error; matching routes and monitors are idempotent.
