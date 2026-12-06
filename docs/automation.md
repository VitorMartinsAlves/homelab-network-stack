# Platform automation

The optional control panel runs at http://127.0.0.1:8088 on the server. For remote management, use an SSH tunnel: `ssh -L 8088:127.0.0.1:8088 user@server`. The panel requires the PANEL_USER and PANEL_PASSWORD from .env. It is read-only, consumes a sanitized JSON snapshot, and has no Docker socket or privileged API. Refresh data with `./homelab snapshot`. The frontend supports English, Portuguese and Spanish for main section labels.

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
./homelab restic check
./homelab restic snapshots
./homelab restic restore latest /path/to/empty/recovery
```

The command first creates a consistent local backup (brief outage), then uploads it into the encrypted Restic repository. --remove-local deletes the staging copy only after backup and repository check succeed. A failed run can leave a sensitive plaintext staging copy. Restic deduplication applies to the archived files, not necessarily optimally to changing compressed archives. Restore to a new directory, find its manifest, then use the existing trusted-restore command on a clean host.

Schedule using the provided systemd units: copy both files to /etc/systemd/system, edit WorkingDirectory and ExecStart for your checkout, then enable the timer. The default runs daily at 03:30 local time; review downtime and privileges before enabling. The CLI serializes operations with a non-blocking lock in the checkout. Direct Docker commands and other checkouts bypass this lock.

## Updates and rollback

`./homelab lock-images` records repository digests for running upstream images in state/images.lock.json. Use the override with `docker compose -f compose.yaml -f state/images.lock.json --profile ... up -d` after reviewing the manifest. Keep a matching backup; reverting images does not undo database migrations. Rollback is an explicit operator procedure, not automatic. Renovate configuration is supplied; enable the Renovate app for automated PRs. New optional image defaults are rolling until a digest is recorded.

## Remaining boundaries

Local certificate issuance/renewal, Kuma monitor provisioning and DNS cluster pairing still use upstream tools or UI; no unsupported private API is assumed. The panel does not modify DNS, proxy, certificates or containers. ARM64 deployment and automatic rollback are not certified by the current CI.
