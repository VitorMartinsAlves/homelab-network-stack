#!/usr/bin/env python3
"""Provisionamento local sem dependências Python externas."""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, build_opener, ProxyHandler

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".env"
OPENER = build_opener(ProxyHandler({}))


def compose(*args, capture=False):
    return subprocess.run(
        ["docker", "compose", *args], cwd=ROOT, check=True,
        capture_output=capture, text=True,
    )


def validate_ip(value):
    ip = ipaddress.IPv4Address(value)
    if not any(ip in ipaddress.IPv4Network(net) for net in
               ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
        raise ValueError("LAN_IP deve ser um IPv4 privado RFC 1918.")
    return str(ip)


def validate_zone(value):
    zone = value.lower().rstrip(".")
    if len(zone) > 253 or not all(
        re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
        for label in zone.split(".")
    ) or not (zone == "home.arpa" or zone.endswith(".home.arpa")):
        raise ValueError("Use home.arpa ou um subdomínio de home.arpa.")
    return zone


def init_env(ip, zone, email):
    if ENV.exists():
        print(".env existente preservado; seus valores serão usados.")
        return
    ip = validate_ip(ip)
    zone = validate_zone(zone)
    if not re.fullmatch(r"[A-Za-z0-9._+%-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", email):
        raise ValueError("Informe um e-mail válido.")
    values = {
        "LAN_IP": ip, "LOCAL_DOMAIN": zone, "NPM_EMAIL": email,
        "DNS_PASSWORD": secrets.token_hex(24),
        "NPM_PASSWORD": secrets.token_hex(24),
    }
    lines = (ROOT / ".env.example").read_text().splitlines()
    content = "\n".join(
        f"{line.split('=', 1)[0]}={values[line.split('=', 1)[0]]}"
        if line.split("=", 1)[0] in values else line for line in lines
    ) + "\n"
    fd = os.open(ENV, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as stream:
        stream.write(content)
    print(".env criado com senhas aleatórias; consulte-o localmente.")


def api(base, path, token=None, **params):
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = Request(base + "/api/" + path, urlencode(params).encode(), headers)
    with OPENER.open(req, timeout=5) as response:
        result = json.load(response)
    if result.get("status") != "ok":
        raise RuntimeError(f"Technitium: {path}: {result.get('errorMessage', result.get('status'))}")
    return result


def ensure_record(base, token, zone, name, ip):
    records = api(base, "zones/records/get", token, domain=name, zone=zone)["response"]["records"]
    existing = [r for r in records if r["name"].lower().rstrip(".") == name
                and r["type"] in ("A", "CNAME")]
    if existing:
        if all(r["type"] == "A" and not r.get("disabled", False)
               and r["rData"]["ipAddress"] == ip for r in existing):
            print(f"{name}: já configurado.")
            return
        raise RuntimeError(f"Registro conflitante: {name}. Revise no painel; nada será sobrescrito.")
    api(base, "zones/records/add", token, domain=name, zone=zone,
        type="A", ipAddress=ip, ttl=300, overwrite="false")
    print(f"{name} -> {ip}")


def configure_dns(config):
    dns = config["services"]["dns"]
    env = dns["environment"]
    zone = validate_zone(env["DNS_SERVER_DOMAIN"].removeprefix("dns."))
    port = next(p for p in dns["ports"] if p["target"] == 5380)
    ip = validate_ip(port["host_ip"])
    base = f"http://{ip}:{port['published']}"
    deadline = time.monotonic() + 90
    while True:
        try:
            api(base, "status")
            break
        except (URLError, TimeoutError, ConnectionError):
            if time.monotonic() >= deadline:
                raise RuntimeError("DNS não ficou disponível em 90 segundos; veja docker compose logs dns.")
            time.sleep(2)
    token = api(base, "user/login", user="admin", **{"pass": env["DNS_SERVER_ADMIN_PASSWORD"]})["token"]
    try:
        zones = api(base, "zones/list", token)["response"]["zones"]
        existing = next((z for z in zones if z["name"].lower().rstrip(".") == zone), None)
        if existing is None:
            api(base, "zones/create", token, zone=zone, type="Primary")
        elif existing["type"] != "Primary" or existing.get("disabled") or existing.get("internal"):
            raise RuntimeError("Zona existente não é uma zona primária ativa editável.")
        ensure_record(base, token, zone, "dns." + zone, ip)
        ensure_record(base, token, zone, "*." + zone, ip)
    finally:
        try:
            api(base, "user/logout", token)
        except (RuntimeError, OSError):
            print("Aviso: não foi possível encerrar a sessão DNS.", file=sys.stderr)
    print(f"DNS: {base} | domínio: {zone}")
    proxy = config["services"]["proxy"]
    ui = next(p for p in proxy["ports"] if p["target"] == 81)
    print(f"Nginx Proxy Manager: http://{ip}:{ui['published']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ip", default="192.168.15.30")
    parser.add_argument("--domain", default="home.arpa")
    parser.add_argument("--email", default="admin@example.com")
    parser.add_argument("--dns-only", action="store_true", help="Reaplica somente a zona DNS.")
    args = parser.parse_args()
    if args.dns_only and not ENV.exists():
        raise ValueError("Execute primeiro a instalação normal.")
    if not args.dns_only:
        init_env(args.ip, args.domain, args.email)
    config = json.loads(compose("config", "--format", "json", capture=True).stdout)
    if not args.dns_only:
        compose("up", "-d")
    configure_dns(config)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, OSError, KeyError, subprocess.CalledProcessError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        sys.exit(1)
