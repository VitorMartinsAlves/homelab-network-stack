# How to set up local DNS and custom domain names with Docker

This guide explains the difference between DNS and a reverse proxy and how to diagnose a local domain that does not resolve. It uses Homelab Network Stack, Technitium DNS and Nginx Proxy Manager. See the [installation guide](../README.md#quick-start) before proceeding.

## Choose a private DNS namespace

Use home.arpa for home networks, as defined in [RFC 8375](https://www.rfc-editor.org/rfc/rfc8375). Avoid inventing public top-level domains or using .local for unicast DNS, because .local is intended for multicast DNS. A wildcard A record can direct web subdomains to the reverse proxy, while explicit A records can point other names at different machines.

## Diagnose DNS before HTTP

Replace 192.168.1.50 in every command with your actual server IP.

```bash
dig @192.168.1.50 jellyfin.home.arpa A
dig @192.168.1.50 jellyfin.home.arpa A +tcp
dig jellyfin.home.arpa A
```

If the first two queries succeed but the third fails, check which resolver the client is using. On Linux with systemd-resolved, try `resolvectl status`. On Windows, use `ipconfig /all` and `nslookup jellyfin.home.arpa`. Reconnect the network after DHCP changes. Check browser DNS-over-HTTPS and IPv6 resolver advertisements.

If the direct queries fail, inspect the container and host listener:

```bash
docker compose ps
docker compose logs --tail=100 dns
sudo ss -lntup
```

Check port 53 over TCP and UDP and ensure the firewall permits trusted clients. Review the primary zone and wildcard in Technitium. Do not disable the host resolver or firewall blindly.

## Diagnose the reverse proxy independently

```bash
curl -v --resolve jellyfin.home.arpa:80:192.168.1.50 http://jellyfin.home.arpa/
curl -v http://192.168.1.50:8096/
```

The first request bypasses DNS but retains the expected HTTP hostname. The second checks the example Jellyfin backend. A successful host-side backend request does not guarantee that the proxy container can reach it; inspect Docker network membership and firewall rules if you get a 502 response.

## Keep your network recoverable

Test on one device before changing the router. Record previous DNS settings. If the resolver becomes unavailable, restore them or use a second local resolver serving the same zone. A public secondary resolver is not a reliable fallback for private names.

## HTTPS and remote access

Local names do not require internet exposure. For HTTPS, import a certificate signed by a private CA and trust that CA on each client, or use a domain you own with DNS validation. Never disable TLS verification as a permanent workaround. Keep admin panels and DNS away from public networks.

[Back to Homelab Network Stack](../README.md)
