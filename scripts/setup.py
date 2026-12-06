#!/usr/bin/env python3
"""Provisionamento local sem dependências Python externas."""
import argparse
import ipaddress
import json
import os
from pathlib import Path
import re
import secrets
import socket
import stat
import subprocess
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener, ProxyHandler

ROOT = Path(__file__).resolve().parents[1]
ENV = ROOT / ".env"
class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


OPENER = build_opener(ProxyHandler({}), NoRedirect())



def compose(*args, capture=False):
    return subprocess.run(
        ["docker", "compose", "--project-name", "homelab-network-stack", "--env-file", str(ENV), *args], cwd=ROOT, check=True,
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
    if len(zone) > 249 or not all(
        re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
        for label in zone.split(".")
    ) or not (zone == "home.arpa" or zone.endswith(".home.arpa")):
        raise ValueError("Use home.arpa ou um subdomínio de home.arpa.")
    return zone


def init_env(ip, zone, email):
    if ENV.exists() or ENV.is_symlink():
        check_env()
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
        "PANEL_PASSWORD": secrets.token_hex(24),
        "STEP_CA_INIT_PASSWORD": secrets.token_hex(24),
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


def check_env():
    if ENV.is_symlink() or not ENV.is_file():
        raise ValueError(".env deve ser um arquivo regular, não um link simbólico.")
    if stat.S_IMODE(ENV.stat().st_mode) & 0o077:
        raise ValueError("Proteja as credenciais: chmod 600 .env")


def validate_config(config):
    services = config["services"]
    dns, proxy = services["dns"], services["proxy"]
    env = dns["environment"]
    domain = env["DNS_SERVER_DOMAIN"]
    if not domain.startswith("dns.") or domain != "dns." + validate_zone(domain[4:]):
        raise ValueError("LOCAL_DOMAIN deve estar em minúsculas, sem ponto final.")
    expected = {"dns": {(53, "tcp"), (53, "udp"), (5380, "tcp")},
                "proxy": {(80, "tcp"), (443, "tcp"), (81, "tcp")}}
    bindings = set()
    ip = None
    for service, required in expected.items():
        ports = services[service]["ports"]
        if len(ports) != len(required) or {(int(p["target"]), p["protocol"]) for p in ports} != required:
            raise ValueError(f"Mapeamento de portas inesperado: {service}.")
        for port in ports:
            host = validate_ip(port.get("host_ip", "0.0.0.0"))
            published = int(port["published"])
            target = int(port["target"])
            if not 1 <= published <= 65535:
                raise ValueError("Porta publicada inválida.")
            if target in (53, 80, 443) and published != target:
                raise ValueError("As portas públicas 53, 80 e 443 devem permanecer padrão.")
            if ip is not None and host != ip:
                raise ValueError("Todos os serviços devem usar o mesmo LAN_IP.")
            ip = host
            binding = (host, published, port["protocol"])
            if binding in bindings:
                raise ValueError("Portas publicadas em conflito.")
            bindings.add(binding)
    for password in (env["DNS_SERVER_ADMIN_PASSWORD"], proxy["environment"]["INITIAL_ADMIN_PASSWORD"]):
        if len(password) < 16 or password.lower() in {"admin", "changeme", "password"}:
            raise ValueError("Use senhas de pelo menos 16 caracteres.")
    if not re.fullmatch(r"[A-Za-z0-9._+%-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}", proxy["environment"]["INITIAL_ADMIN_EMAIL"]):
        raise ValueError("NPM_EMAIL inválido.")
    return ip, domain[4:]


def check_local_ip(ip):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.bind((ip, 0))
    except OSError as exc:
        raise ValueError(f"LAN_IP {ip} não está atribuído ao host Docker.") from exc


def api(base, path, token=None, **params):
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    if token:
        headers["Authorization"] = "Bearer " + token
    req = Request(base + "/api/" + path, urlencode(params).encode(), headers)
    with OPENER.open(req, timeout=5) as response:
        result = json.load(response)
    if not isinstance(result, dict) or result.get("status") != "ok":
        # Não exponha mensagens remotas que possam incluir credenciais.
        raise RuntimeError(f"Technitium: falha em {path}; confira as credenciais e os logs locais.")
    return result


def ensure_record(base, token, zone, name, ip):
    records = api(base, "zones/records/get", token, domain=zone, zone=zone, listZone="true")["response"]["records"]
    existing = [r for r in records if r["name"].lower().rstrip(".") == name
                and r["type"] in ("A", "AAAA", "CNAME", "DNAME", "NS", "APP", "ANAME")]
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
        except HTTPError as exc:
            if exc.code not in (502, 503, 504):
                raise
            if time.monotonic() >= deadline:
                raise RuntimeError("API DNS indisponível; veja docker compose logs dns.") from exc
            time.sleep(2)
        except (URLError, TimeoutError, ConnectionError, json.JSONDecodeError):
            if time.monotonic() >= deadline:
                raise RuntimeError("DNS não ficou disponível em 90 segundos; veja docker compose logs dns.")
            time.sleep(2)
    token = api(base, "user/login", user="admin", **{"pass": env["DNS_SERVER_ADMIN_PASSWORD"]})["token"]
    if not isinstance(token, str) or not token:
        raise RuntimeError("Technitium não retornou um token de sessão válido.")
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
        except (RuntimeError, OSError, ValueError):
            print("Aviso: não foi possível encerrar a sessão DNS.", file=sys.stderr)
    print(f"DNS: {base} | domínio: {zone}")
    proxy = config["services"]["proxy"]
    ui = next(p for p in proxy["ports"] if p["target"] == 81)
    print(f"Nginx Proxy Manager: http://{ip}:{ui['published']}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ip")
    parser.add_argument("--domain")
    parser.add_argument("--email")
    parser.add_argument("--dns-only", action="store_true", help="Reaplica somente a zona DNS.")
    args = parser.parse_args()
    if args.dns_only and not ENV.exists():
        raise ValueError("Execute primeiro a instalação normal.")
    if not args.dns_only:
        init_env(args.ip or "192.168.15.30", args.domain or "home.arpa",
                 args.email or "admin@example.com")
    check_env()
    config = json.loads(compose("config", "--format", "json", capture=True).stdout)
    ip, zone = validate_config(config)
    email = config["services"]["proxy"]["environment"]["INITIAL_ADMIN_EMAIL"]
    if ((args.ip is not None and validate_ip(args.ip) != ip)
            or (args.domain is not None and validate_zone(args.domain) != zone)
            or (args.email is not None and args.email != email)):
        raise ValueError("Argumentos não correspondem ao .env efetivo; edite-o explicitamente.")
    check_local_ip(ip)
    if not args.dns_only:
        compose("up", "-d", "--wait", "--wait-timeout", "180")
    configure_dns(config)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, OSError, KeyError, TypeError, StopIteration, subprocess.CalledProcessError) as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        sys.exit(1)
