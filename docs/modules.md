# Optional network modules

The base DNS and reverse proxy remain unchanged. Use Docker Compose profiles through the CLI.

```sh
./homelab install --ip 192.168.1.50 --all
./homelab status
./homelab doctor
```

For existing installations use `./homelab enable dashboard monitoring metrics pki`. Published ports bind to LAN_IP; the paired Beszel agent uses host networking with a Unix socket. Keep dashboards behind trusted network firewall rules. Optional images use upstream stable/rolling tags; pin verified releases/digests using .env before upgrading production.

| Profile | Component | Default port |
| --- | --- | --- |
| dashboard | Homepage | 3000 |
| monitoring | Uptime Kuma | 3001 |
| metrics | Beszel hub | 8090 |
| metrics-agent | Beszel agent | local Unix socket |
| pki | Smallstep step-ca | 9443 (HTTPS) |

Stop optional modules without deleting data with `./homelab disable dashboard monitoring`.

## Service registry

`./homelab add jellyfin --port 8096` creates an HTTP proxy host pointing at LAN_IP. Use `--host 192.168.1.60` or an attached Docker service name for other backends. Existing conflicting proxy hosts are rejected, not overwritten. The DNS wildcard already resolves the name. The NPM API is version-sensitive; use credentials from .env and update them there if changed.

`./homelab sync` regenerates Homepage services.yaml from NPM proxy hosts and running modules. This file is managed by the CLI; do not put manual entries there. Homepage siteMonitor checks backends, not end-to-end client DNS. Other Homepage configuration files are untouched. No Docker socket is mounted.

## Uptime Kuma

Open http://LAN_IP:3001, create your administrator, then add HTTP(s), TCP or DNS monitors for your services and configure notification providers. Use a resolver address and domain for DNS monitoring. Account creation, alert destinations and Kuma monitors require manual configuration; the CLI does not use undocumented Socket.IO APIs.

## Beszel

Open http://LAN_IP:8090, create an account, then use Add System. Use the socket address /beszel_socket/beszel.sock. Copy the public KEY and TOKEN to BESZEL_KEY and BESZEL_TOKEN in .env and run `./homelab enable metrics-agent`. The agent uses host networking for host network statistics; no Docker socket is mounted by default. For container metrics, explicitly opt in to the override:

```sh
docker compose -f compose.yaml -f compose.beszel-docker.yaml --profile metrics --profile metrics-agent up -d beszel-agent
```

Docker socket access is effectively privileged even with a read-only mount. Only enable on a trusted host. Reapply this override after a CLI update if needed. The agent is not enabled by --all until paired.

## Private HTTPS with step-ca

Open https://LAN_IP:9443 only from trusted clients. The module creates a persistent local CA and ACME provisioner. Its container healthcheck verifies HTTPS at localhost:9000 against the CA root, independently of LAN DNS. Existing CA volumes retain their original DNS names; do not delete them to repair a healthcheck. Export the public root with `./homelab ca-root > homelab-root.crt` and distribute it securely to clients after verifying its fingerprint. Never distribute CA private keys. Follow [Smallstep Docker guide](https://smallstep.com/docs/tutorials/docker-tls-certificate-authority/) to issue certificates with the step CLI or an ACME client. The ACME directory is https://ca.home.arpa:9443/acme/acme/directory (replace zone and port if changed). Import the resulting leaf certificate, key and intermediate chain into NPM as a custom certificate and select it for the proxy host. Renewal and reimport are manual; NPM's built-in Let's Encrypt workflow does not target this private CA. Keep root keys and CA backups protected.

## DNS filtering and encrypted upstream

```sh
./homelab dns-block --url https://raw.githubusercontent.com/StevenBlack/hosts/master/hosts
./homelab dns-forward --url https://cloudflare-dns.com/dns-query
# Explicit rollback:
./homelab dns-block --off
./homelab dns-forward --recursive
```

These commands replace the configured list/forwarder settings when URLs are supplied. Review existing settings first. Encrypted upstream DNS protects resolver-to-upstream traffic; LAN client DNS remains plain unless you configure DoH/DoT and certificates in Technitium. Check [Technitium documentation](https://technitium.com/dns/) for native client-side encrypted DNS.

## DHCP and redundancy

Technitium supports DHCP and clustering natively. Never start a second DHCP server on the same LAN. Docker's bridge mode does not reliably forward DHCP broadcasts. For DHCP, use the upstream host-networking deployment guidance, plan port changes (including the DNS dashboard on 5380), configure a scope and migration window, and disable the router's DHCP only when ready to migrate. The standard installer assumes bridged networking and is not compatible with this manual topology; use a dedicated DNS host if necessary.

For HA, deploy the standalone node on a second physical host or VM with its own LAN IP:

```sh
cp .env.dns-node.example .env.dns-node
chmod 600 .env.dns-node
# Edit NODE_IP, NODE_NAME and NODE_DNS_PASSWORD before running:
docker compose --env-file .env.dns-node -f compose.dns-node.yaml up -d
```

Configure clustering or primary/secondary zone transfers using the native UI and upstream documentation. The standalone node has an independent volume and Compose project; it does not automatically join the cluster. It is not managed by the main stack CLI or its backups. For dedicated-host DHCP mode, use both files:

```sh
docker compose --env-file .env.dns-node -f compose.dns-node.yaml -f compose.dns-node-dhcp.yaml up -d
```

The DHCP overlay changes networking only; it does **not** activate a DHCP scope. The dashboard moves to native port 5380. Host networking does not restrict listening to NODE_IP, so isolate the server and apply host firewall rules first. Configure scope and migration manually. Confirm both servers return identical local records and resolve public names before advertising both via DHCP. Two containers on the same machine do not provide host redundancy. Do not assume clustering replicates every setting: verify forwarding, filtering, zone data and failure scenarios.

## Backup and recovery

```sh
./homelab backup
./homelab restore /path/to/backup --trusted-backup
./homelab update
```

Backup stops the running project services temporarily and resumes them afterward; expect a DNS outage during backup. It copies .env and persistent project volumes and writes SHA-256 checksums. Backups contain passwords and CA keys and are **not encrypted**; store them on encrypted media, off-host. The transient Beszel socket volume is excluded. Restore accepts only trusted backups and requires a fresh checkout with no existing project volumes or .env. Checksums detect corruption, not malicious tampering. Do not restore archives from untrusted parties. After restore, verify LAN_IP and start the previous profiles. A failed restore may leave newly created volumes; inspect them before retrying.

## References

- https://gethomepage.dev/installation/docker/
- https://github.com/louislam/uptime-kuma
- https://beszel.dev/guide/hub-installation
- https://smallstep.com/docs/step-ca/
- https://github.com/TechnitiumSoftware/DnsServer
