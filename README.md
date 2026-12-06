<h1 align="center">Homelab Network Stack</h1>

<p align="center"><strong>Self-hosted local DNS and reverse proxy, powered by Docker Compose.</strong></p>
<p align="center">Give your homelab services memorable domain names instead of IP addresses and ports.<br>Technitium DNS Server + Nginx Proxy Manager, in one lightweight stack.</p>

<p align="center">
  <a href="https://github.com/VitorMartinsAlves/homelab-network-stack/actions/workflows/ci.yml"><img src="https://github.com/VitorMartinsAlves/homelab-network-stack/actions/workflows/ci.yml/badge.svg?branch=main" alt="Build and validation status"></a>
  <img src="https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&amp;logoColor=white" alt="Docker Compose">
  <img src="https://img.shields.io/badge/Python-3.9%2B-3776AB?logo=python&amp;logoColor=white" alt="Python 3.9 or newer">
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-green.svg" alt="MIT license"></a>
  <a href="https://github.com/VitorMartinsAlves/homelab-network-stack/stargazers"><img src="https://img.shields.io/github/stars/VitorMartinsAlves/homelab-network-stack?style=flat" alt="GitHub stars"></a>
</p>

<p align="center">
  <a href="https://vitormartinsalves.github.io/homelab-network-stack/">Website (GitHub Pages)</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#how-it-works">Architecture</a> ·
  <a href="#create-local-domains">Local domains</a> ·
  <a href="#troubleshooting">Troubleshooting</a> ·
  <a href="ROADMAP.md">Roadmap</a> ·
  <a href="CONTRIBUTING.md">Contribute</a>
</p>

---

Stop bookmarking `192.168.1.50:8096`. Start opening `http://jellyfin.home.arpa`.

**Homelab Network Stack** is a Docker Compose project for running a local DNS server and a graphical reverse proxy on your own Linux server. It automatically provisions a private DNS zone and wildcard record, making it easy to give self-hosted services readable local domain names without buying a domain, publishing services on the internet, or setting up an external database.

| Before | After |
| --- | --- |
| `http://192.168.1.50:8096` | `http://jellyfin.home.arpa` |
| `http://192.168.1.50:8989` | `http://sonarr.home.arpa` |
| `http://192.168.1.50:9000` | `http://portainer.home.arpa` |

These are examples; the applications themselves are not installed by this stack.

## Why use this stack?

- **Local DNS:** manage private names with Technitium DNS Server, using the residential DNS suffix `home.arpa` defined in [RFC 8375](https://www.rfc-editor.org/rfc/rfc8375).
- **Graphical reverse proxy:** route HTTP services with Nginx Proxy Manager instead of manually editing Nginx configuration files.
- **Wildcard provisioning:** create new subdomains without adding a DNS record for each application.
- **Repeatable installation:** one Python script, Docker Compose and a central `.env` file.
- **Persistent configuration:** DNS zones, proxy hosts and certificates survive container recreation.
- **No public exposure required:** bind to the server's LAN IPv4 address; no router port forwarding is necessary.
- **Extendable:** configure DNS blocklists, custom records or private HTTPS when needed.

Built for home servers, mini PCs, virtual machines and Linux-based homelabs.

## How it works

```mermaid
flowchart TD
    C["Laptop / Phone / Desktop"]
    D["Technitium DNS<br/>TCP + UDP 53"]
    P["Nginx Proxy Manager<br/>HTTP 80 / HTTPS 443"]
    J["Jellyfin :8096"]
    S["Sonarr :8989"]
    A["Other web applications"]
    C -->|"DNS query: jellyfin.home.arpa"| D
    D -->|"LAN IP address"| C
    C -->|"HTTP request with domain name"| P
    P --> J
    P --> S
    P --> A
```

DNS resolves local names to the server IP. The reverse proxy then uses the HTTP hostname to forward each request to the appropriate application. DNS does not remove port numbers on its own.

| Component | Role |
| --- | --- |
| [Technitium DNS Server](https://technitium.com/dns/) | DNS resolution, authoritative local zones and optional filtering |
| [Nginx Proxy Manager](https://nginxproxymanager.com/) | Graphical HTTP reverse proxy and certificate management |
| [Docker Compose](https://docs.docker.com/compose/) | Deployment, networking and persistent volumes |
| Python | Automated first-run configuration with standard-library modules only |

## Quick start

### Requirements

- Linux server with local Docker Engine and Docker Compose v2.24 or newer.
- Python 3.9 or newer; Git; optionally `dig` for DNS tests.
- Static or DHCP-reserved private IPv4 address.
- Available TCP ports 53, 80, 443, 81 and 15380, and UDP port 53. Dashboard ports are configurable.

If you already run a DNS server or reverse proxy, check for port conflicts and back up existing configurations before replacing anything.

### 1. Install

```bash
git clone https://github.com/VitorMartinsAlves/homelab-network-stack.git
cd homelab-network-stack

python3 scripts/setup.py --ip 192.168.1.50 --email admin@example.com
```

Replace `192.168.1.50` with your server's actual LAN IP and use your own administrator email.

The setup script creates a local `.env` file with randomly generated passwords, starts the services and provisions the DNS zone and wildcard. Existing configuration is preserved; edit `.env` explicitly if you need to change it.

### 2. Open the dashboards

| Dashboard | Example address | Credentials |
| --- | --- | --- |
| Technitium DNS | `http://192.168.1.50:15380` | `admin` and `DNS_PASSWORD` |
| Nginx Proxy Manager | `http://192.168.1.50:81` | `NPM_EMAIL` and `NPM_PASSWORD` |

Find the generated credentials in your local `.env`. Never commit or share this file. Run `chmod 600 .env` if you created it manually. If Nginx Proxy Manager displays an initial setup screen, complete it before exposing any services to other users.

### 3. Verify DNS

```bash
dig @192.168.1.50 jellyfin.home.arpa A +short
dig @192.168.1.50 jellyfin.home.arpa A +tcp +short
dig @192.168.1.50 example.org A
```

The first two commands should return your server IP. The third checks public DNS resolution.

### 4. Configure your clients

In your router's DHCP settings, distribute the server IP as the DNS resolver, or set DNS manually on a test device first. Reconnect clients and check the result with `nslookup jellyfin.home.arpa` or `getent hosts jellyfin.home.arpa`.

Do not change DHCP until the DNS tests pass. Do not add a public resolver as a secondary DNS if consistent local name resolution is required: some clients may use it instead of the local server.

## Create local domains

In Nginx Proxy Manager, open **Hosts → Proxy Hosts → Add Proxy Host**.

For Jellyfin, enter:

| Setting | Example |
| --- | --- |
| Domain Names | `jellyfin.home.arpa` |
| Scheme | `http` |
| Forward Hostname / IP | `192.168.1.50` |
| Forward Port | `8096` |
| Websockets Support | Enable if the application requires it |

Save the proxy host, then open `http://jellyfin.home.arpa` on a client using the local DNS.

Other popular self-hosted services:

| Service | Local domain | Typical backend port |
| --- | --- | --- |
| Jellyfin | `jellyfin.home.arpa` | 8096 |
| Sonarr | `sonarr.home.arpa` | 8989 |
| Radarr | `radarr.home.arpa` | 7878 |
| Prowlarr | `prowlarr.home.arpa` | 9696 |
| Seerr | `seerr.home.arpa` | 5055 |
| Deluge | `deluge.home.arpa` | 8112 |
| Portainer | `portainer.home.arpa` | 9000 (if enabled) |

Verify actual backend ports with `docker ps`. For HTTPS-only backends, use the correct scheme and certificate configuration. For containers sharing a Docker network with the proxy, their service names can be used instead of a published host port. Never use `localhost` to reach an application outside the proxy container.

## Optional modules

Keep the core stack lightweight or enable additional services as needed.

| Profile | Component | Purpose |
| --- | --- | --- |
| dashboard | Homepage | Central service dashboard and backend checks |
| monitoring | Uptime Kuma | Availability monitoring and notifications |
| metrics | Beszel | Host and infrastructure metrics |
| metrics-agent | Beszel agent | Pair with the hub for host metrics |
| pki | Step CA | Private certificate authority and ACME |

```bash
./homelab install --ip 192.168.1.50 --all
./homelab add jellyfin --port 8096
./homelab doctor
./homelab backup
```

Already installed? Run `./homelab enable dashboard monitoring metrics pki`. Pair the Beszel agent, configure Kuma monitors and finish certificate installation separately. The CLI creates proxy hosts, synchronizes Homepage, configures DNS filtering and encrypted upstream forwarding, and manages backups. See the [complete module guide](docs/modules.md) for details, recovery and network safety.

## Advanced automation

The optional control center offers authenticated read-only status, service inventory and local domains. Enable additional diagnostics and monitoring modules as needed.

```bash
./homelab install --interactive --all
./homelab enable logs
./homelab discover
./homelab export services.json
./homelab snapshot
```

See the [automation guide](docs/automation.md) for Restic encryption and scheduling, opt-in Docker discovery, image digest locking, route migration, Dozzle security and remaining manual operations. The control panel and Dozzle bind to localhost by design; use SSH port forwarding for remote access.

## Configuration

| Variable | Purpose |
| --- | --- |
| `LAN_IP` | Private IPv4 address of the Docker host |
| `LOCAL_DOMAIN` | DNS zone; defaults to `home.arpa` |
| `DNS_UI_PORT` | DNS management port; default 15380 |
| `NPM_UI_PORT` | Proxy management port; default 81 |
| `DNS_PASSWORD` | Initial DNS administrator password |
| `NPM_EMAIL` / `NPM_PASSWORD` | Initial proxy administrator credentials |
| `TZ` | Time zone |
| `TECHNITIUM_IMAGE` / `NPM_IMAGE` | Configurable image references |

See [`.env.example`](.env.example) for the exact image tags. The example defaults are illustrative, not required for your network.

Initialization credentials do not reset accounts in existing volumes. If you change the DNS administrator password in its dashboard, update the local `.env` before reapplying DNS configuration.

## Operations

```bash
docker compose ps
docker compose logs -f dns proxy
python3 scripts/setup.py --dns-only
python3 -m unittest discover -s tests -v
docker compose config --quiet
```

Back up the three persistent volumes (`dns_config`, `proxy_data`, `proxy_certs`, prefixed with the Compose project name) and `.env` before upgrades. Stop services for a consistent backup, store encrypted copies, then restart them. Review upstream release notes and image tags before running `docker compose pull` and `docker compose up -d`.

**Do not run `docker compose down -v` unless you intend to delete the stored configuration.**

## Troubleshooting

| Symptom | Check |
| --- | --- |
| Port 53 already in use | Inspect `sudo ss -lntup`; another DNS service may own the port. |
| DNS works with dig but not in browser | Client DNS, IPv6 DNS, browser secure DNS / DoH, or cached results. |
| Domain resolves but website fails | Proxy Host, backend scheme, address, port and Docker network reachability. |
| 502 Bad Gateway | Verify the application is running and reachable from the proxy. |
| Existing credentials do not work | Existing volumes retain their account settings; inspect the dashboard or recovery documentation. |
| DNS unavailable when server is down | Restore the previous DNS temporarily or deploy a second local resolver with the same zone. |

For detailed diagnostics and setup guidance, see [Local DNS and reverse proxy guide](docs/local-dns-guide.md).

## Security and limitations

This is intended for trusted private networks, not a public DNS resolver. Do not forward DNS or management ports from your router. Binding to a private IPv4 address does not prevent access from other routed networks; use appropriate firewall rules, including Docker-aware filtering.

The dashboards and provisioning API use HTTP by default. Restrict access and configure a trusted private CA if encrypted local access is required. Public certificate authorities such as Let's Encrypt cannot issue certificates for `home.arpa`.

A dedicated DNS-node Compose deployment and optional DHCP networking overlay are provided. DHCP scope migration, DNS clustering, client-side DoH/DoT, Kuma alerts, agent pairing and private certificate import/renewal require manual configuration. Ad-blocking and encrypted upstream forwarding are explicit CLI operations. Proxy host creation is available via the CLI. The stack is IPv4-oriented; configure IPv6 DNS distribution separately where needed.

See [SECURITY.md](SECURITY.md) for responsible disclosure.

## FAQ

**Can I use this instead of Pi-hole or AdGuard Home?**  
Technitium is a DNS server with authoritative zones and optional DNS filtering. This stack focuses on local domain names and reverse proxying, rather than enabling ad blocking by default. If filtering is your main goal, compare the tools' features and configure blocklists separately.

**Do I need a public domain or bridge mode on my router?**  
No. Local DNS and a LAN-accessible reverse proxy are sufficient.

**Can I use HTTPS?**  
Yes, with a private CA trusted by your clients, or a domain you own and appropriate DNS validation. Private CA setup is manual.

**Is it compatible with Proxmox, Debian or Ubuntu?**  
It targets Linux Docker hosts. A Linux VM with Docker on Proxmox is a possible deployment option; host-specific networking and permissions may need configuration.

## Contributing

Bug reports, reproducible deployment feedback, documentation improvements and pull requests are welcome. Read [CONTRIBUTING.md](CONTRIBUTING.md) and check the [issue tracker](https://github.com/VitorMartinsAlves/homelab-network-stack/issues).

If this project helps your homelab, consider starring it or sharing a real deployment example.

## License

The original orchestration code and documentation are available under the [MIT License](LICENSE). Technitium DNS Server, Nginx Proxy Manager and other upstream software retain their respective licenses. This project is independent and is not affiliated with those projects.
