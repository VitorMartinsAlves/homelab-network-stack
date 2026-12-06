#!/usr/bin/env python3
"""Manage the homelab stack. No Python packages required."""
import argparse
import contextlib
import datetime
import secrets
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from urllib.request import Request
from urllib.parse import urlsplit

import setup
import platform_ops

ROOT = setup.ROOT
PROJECT = "homelab-network-stack"
PROFILES = ("dashboard", "monitoring", "metrics", "metrics-agent", "pki", "panel", "speedtest", "latency", "logs")
MODULES = {"dashboard": "homepage", "monitoring": "kuma", "metrics": "beszel",
           "metrics-agent": "beszel-agent", "pki": "step-ca", "panel": "panel",
           "speedtest": "librespeed", "latency": "smokeping", "logs": "dozzle"}
HELPER = "alpine:3.22"
VOLUMES = ("dns_config", "proxy_data", "proxy_certs", "homepage_config",
           "kuma_data", "beszel_data", "beszel_agent_data", "step_data",
           "librespeed_data", "smokeping_config", "smokeping_data")


def run(*args, capture=False, input=None):
    return subprocess.run(args, cwd=ROOT, check=True, text=True,
                          input=input, capture_output=capture).stdout


def pull_helper(attempts=4):
    """Retry transient registry failures, but propagate the final error."""
    for attempt in range(attempts):
        try:
            run("docker", "pull", HELPER)
            return
        except subprocess.CalledProcessError:
            if attempt + 1 == attempts:
                raise
            print("Helper image pull failed; retrying.", file=sys.stderr)
            time.sleep(2 ** (attempt + 1))


def dc(*args, capture=False, input=None):
    return run("docker", "compose", "--project-name", PROJECT, "--env-file",
               str(setup.ENV), *args, capture=capture, input=input)


def config():
    setup.check_env()
    cfg = json.loads(dc("--profile", "*", "config", "--format", "json", capture=True))
    ip, zone = setup.validate_config(cfg)
    setup.check_local_ip(ip)
    used = set()
    for name, service in cfg["services"].items():
        for p in service.get("ports", []):
            expected_ip = "127.0.0.1" if name in ("panel", "dozzle") else ip
            if p.get("host_ip") != expected_ip:
                raise ValueError("All published ports must bind to LAN_IP.")
            key = (p["host_ip"], int(p["published"]), p["protocol"])
            if key in used or not 1 <= key[1] <= 65535:
                raise ValueError("Conflicting or invalid published port.")
            used.add(key)
    return cfg, ip, zone


def endpoint(cfg, service, target):
    port = next(p for p in cfg["services"][service]["ports"] if int(p["target"]) == target)
    return f"http://{port['host_ip']}:{port['published']}"


def running():
    return set(dc("--profile", "*", "ps", "--status", "running", "--services", capture=True).splitlines())


def enabled_profiles():
    active = running()
    return [p for p, service in MODULES.items() if service in active]


def profile_args(profiles):
    return [part for p in profiles for part in ("--profile", p)]


def install(args):
    if args.interactive:
        args.ip = args.ip or input("Server LAN IPv4: ").strip()
        args.domain = args.domain or input("DNS zone [home.arpa]: ").strip() or "home.arpa"
        args.email = args.email or input("Administrator email: ").strip()
    command = [sys.executable, str(ROOT / "scripts/setup.py")]
    for option in ("ip", "domain", "email"):
        value = getattr(args, option)
        if value:
            command.extend(["--" + option, value])
    subprocess.run(command, check=True, cwd=ROOT)
    if args.all:
        enable(["dashboard", "monitoring", "metrics", "pki", "panel", "speedtest", "latency"])
    elif args.profile:
        enable(args.profile)


def enable(profiles):
    if "pki" in profiles and not platform_ops.env_value(setup.ENV, "STEP_CA_INIT_PASSWORD"):
        if PROJECT + "_step_data" not in existing_volumes():
            platform_ops.set_env(setup.ENV, {"STEP_CA_INIT_PASSWORD": secrets.token_hex(24)})
        else:
            print("Existing CA preserved. Set its original admin provisioner password for TLS automation.")
    if "panel" in profiles:
        platform_ops.ensure_panel_password(setup.ENV)
        platform_ops.state_dir(ROOT)
    cfg, _, _ = config()
    for p in profiles:
        if p == "metrics-agent":
            env = cfg["services"]["beszel-agent"]["environment"]
            if not env.get("KEY") or not env.get("TOKEN"):
                raise ValueError("Set BESZEL_KEY and BESZEL_TOKEN from the Beszel hub first.")
            if "metrics" not in profiles and "beszel" not in running():
                raise ValueError("Enable the metrics profile first.")
    dc(*profile_args(profiles), "up", "-d", "--wait", "--wait-timeout", "240")
    print("Modules started. Finish first-run setup in their dashboards.")
    if "panel" in running():
        platform_ops.snapshot(sys.modules[__name__])
    if "homepage" in running():
        sync_homepage(cfg)


def npm(cfg, path, method="GET", token=None, payload=None):
    headers = {"Accept": "application/json"}
    data = None
    if payload is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(payload).encode()
    if token:
        headers["Authorization"] = "Bearer " + token
    req = Request(endpoint(cfg, "proxy", 81) + "/api/" + path,
                  data=data, headers=headers, method=method)
    with setup.OPENER.open(req, timeout=20) as result:
        return json.load(result)


def npm_token(cfg):
    env = cfg["services"]["proxy"]["environment"]
    return npm(cfg, "tokens", "POST", payload={
        "identity": env["INITIAL_ADMIN_EMAIL"], "secret": env["INITIAL_ADMIN_PASSWORD"]
    })["token"]


def hostname(name, zone):
    name = name.lower().rstrip(".")
    if "." not in name:
        name += "." + zone
    if not name.endswith("." + zone) or len(name) > 253 or not all(
        re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", x)
        for x in name.split(".")
    ):
        raise ValueError("Name must be a valid hostname inside LOCAL_DOMAIN.")
    return name


def backend(value):
    try:
        return setup.validate_ip(value)
    except ValueError:
        if re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,62}", value):
            return value
        raise ValueError("Backend must be a private IPv4 or Docker service name.")


def add(args):
    cfg, ip, zone = config()
    name, host = hostname(args.name, zone), backend(args.host or ip)
    if not 1 <= args.port <= 65535:
        raise ValueError("Port out of range.")
    token = npm_token(cfg)
    hosts = npm(cfg, "nginx/proxy-hosts", token=token)
    matches = [h for h in hosts if name in h["domain_names"]]
    desired = {"forward_scheme": args.scheme, "forward_host": host, "forward_port": args.port}
    if matches:
        if len(matches) != 1 or not all(matches[0].get(k) == v for k, v in desired.items()):
            raise ValueError("Existing proxy host conflicts; change it explicitly in NPM.")
        print("Proxy host already exists.")
    else:
        npm(cfg, "nginx/proxy-hosts", "POST", token, {
            "domain_names": [name], **desired, "access_list_id": 0,
            "certificate_id": 0, "ssl_forced": False, "caching_enabled": False,
            "block_exploits": True, "allow_websocket_upgrade": True,
            "http2_support": False, "hsts_enabled": False,
            "hsts_subdomains": False, "advanced_config": "", "locations": [], "meta": {}
        })
    print("http://" + name)
    if "homepage" in running():
        sync_homepage(cfg, token)
    print("For alerts, add this URL in Uptime Kuma; Homepage includes a site monitor.")


def sync_homepage(cfg, token=None):
    if "homepage" not in running():
        raise ValueError("Enable dashboard first.")
    token = token or npm_token(cfg)
    active = running()
    links = []
    for service, target, label in (("dns", 5380, "Technitium"), ("proxy", 81, "Nginx Proxy Manager"),
                                   ("kuma", 3001, "Uptime Kuma"), ("beszel", 8090, "Beszel")):
        if service in active:
            links.append({label: {"href": endpoint(cfg, service, target)}})
    hosts = npm(cfg, "nginx/proxy-hosts", token=token)
    apps = []
    for h in hosts:
        if h.get("enabled", True):
            for domain in h["domain_names"]:
                if "*" in domain:
                    continue
                url = ("https://" if h.get("ssl_forced") else "http://") + domain
                # Use backend for checks; the dashboard container may not use LAN DNS.
                monitor = f"{h['forward_scheme']}://{h['forward_host']}:{h['forward_port']}"
                apps.append({domain: {"href": url, "siteMonitor": monitor}})
    document = json.dumps([{"Infrastructure": links}, {"Services": apps}], indent=2)
    # JSON is valid YAML. Preserve manually managed widgets/settings.
    dc("exec", "-T", "homepage", "sh", "-c",
       "cat > /app/config/services.yaml.tmp && mv /app/config/services.yaml.tmp /app/config/services.yaml",
       input=document)
    print("Homepage services.yaml synchronized from NPM.")


@contextlib.contextmanager
def dns_session(cfg):
    base = endpoint(cfg, "dns", 5380)
    token = setup.api(base, "user/login", user="admin", **{
        "pass": cfg["services"]["dns"]["environment"]["DNS_SERVER_ADMIN_PASSWORD"]})["token"]
    try:
        yield base, token
    finally:
        try:
            setup.api(base, "user/logout", token)
        except (OSError, RuntimeError, ValueError):
            print("Warning: DNS logout failed.", file=sys.stderr)


def https_urls(values):
    for value in values:
        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or "," in value:
            raise ValueError("Use HTTPS URLs without credentials or commas.")
    return ",".join(values)


def dns_block(args):
    cfg, _, _ = config()
    with dns_session(cfg) as (base, token):
        params = {"enableBlocking": "false" if args.off else "true"}
        if args.url:
            params["blockListUrls"] = https_urls(args.url)
        setup.api(base, "settings/set", token, **params)
    print("Blocking settings applied; allow time for list downloads.")


def dns_forward(args):
    cfg, _, _ = config()
    if args.recursive:
        params = {"forwarders": "", "forwarderProtocol": "Udp"}
    else:
        params = {"forwarders": https_urls(args.url), "forwarderProtocol": "Https"}
    with dns_session(cfg) as (base, token):
        setup.api(base, "settings/set", token, **params)
    print("DNS forwarding updated. Verify public resolution before changing client DNS.")


def doctor():
    cfg, ip, zone = config()
    dc("--profile", "*", "ps")
    if not shutil.which("dig"):
        raise ValueError("Install dig (dnsutils/bind-tools) for DNS diagnostics.")
    for mode in ("+notcp", "+tcp"):
        answer = run("dig", "@" + ip, "diagnostic." + zone, "A", mode, "+short",
                     "+time=3", "+tries=1", capture=True).strip()
        if answer != ip:
            raise ValueError(f"Unexpected DNS result over {mode}: {answer!r}")
    for service, target in (("dns", 5380), ("proxy", 81)):
        with setup.OPENER.open(endpoint(cfg, service, target), timeout=10) as response:
            print(service, response.status)
    print("Local DNS (UDP/TCP) and management endpoints reachable.")


def checksum(path):
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def existing_volumes():
    return set(run("docker", "volume", "ls", "--filter", "label=com.docker.compose.project=" + PROJECT,
                   "--format", "{{.Name}}", capture=True).splitlines())


def backup():
    config()
    active = running()
    existing = existing_volumes()
    required = {PROJECT + "_" + name for name in ("dns_config", "proxy_data", "proxy_certs")}
    if not required <= existing:
        raise ValueError("Core volumes are missing; refusing to create an incomplete backup.")
    pull_helper()
    path = ROOT / "backups" / datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    path.mkdir(mode=0o700, parents=True)
    os.chmod(path, 0o700)
    shutil.copyfile(setup.ENV, path / ".env")
    os.chmod(path / ".env", 0o600)
    try:
        if active:
            dc("--profile", "*", "stop", *sorted(active))
        for volume in VOLUMES:
            full = PROJECT + "_" + volume
            if full not in existing:
                continue
            run("docker", "run", "--rm", "--network", "none",
                "-v", full + ":/source:ro", "-v", str(path) + ":/backup",
                HELPER, "tar", "-czf", "/backup/" + volume + ".tar.gz", "-C", "/source", ".")
        manifest = {p.name: checksum(p) for p in path.iterdir() if p.is_file()}
        platform_ops.atomic_write(path / "manifest.json", json.dumps(manifest, indent=2) + "\n")
    finally:
        if active:
            dc("--profile", "*", "start", *sorted(active))
    print("Sensitive backup (not encrypted):", path)
    return path


def verify_backup(path):
    """Verify the complete manifest without mutating Docker or local configuration."""
    path = Path(path).resolve()
    index = path / "manifest.json"
    if index.is_symlink() or not index.is_file():
        raise ValueError("Backup is incomplete: missing regular manifest.json.")
    manifest = json.loads(index.read_text())
    allowed = {v + ".tar.gz" for v in VOLUMES} | {".env"}
    required = {".env", "dns_config.tar.gz", "proxy_data.tar.gz", "proxy_certs.tar.gz"}
    if not isinstance(manifest, dict) or not required <= set(manifest) or not set(manifest) <= allowed:
        raise ValueError("Invalid or incomplete backup manifest.")
    for name, expected in manifest.items():
        item = path / name
        if (not isinstance(expected, str) or not re.fullmatch(r"[a-f0-9]{64}", expected)
                or item.is_symlink() or not item.is_file() or checksum(item) != expected):
            raise ValueError("Backup checksum mismatch: " + name)
    return manifest


def restore(path):
    # Recovery is intentionally non-destructive; never overwrite a populated volume.
    path = Path(path).resolve()
    manifest = verify_backup(path)
    if setup.ENV.exists() or setup.ENV.is_symlink() or existing_volumes():
        raise ValueError("Restore requires a fresh checkout with no .env or project volumes.")
    pull_helper()
    for name in sorted(set(manifest) - {".env"}):
        volume = name.removesuffix(".tar.gz")
        full = PROJECT + "_" + volume
        # Require a new volume; Docker volume create is otherwise idempotent.
        if full in run("docker", "volume", "ls", "--format", "{{.Name}}", capture=True).splitlines():
            raise ValueError("Volume already exists: " + full)
        run("docker", "volume", "create", "--label", "com.docker.compose.project=" + PROJECT,
            "--label", "com.docker.compose.volume=" + volume, full)
        run("docker", "run", "--rm", "--network", "none", "-v", full + ":/target",
            "-v", str(path) + ":/backup:ro", HELPER,
            "tar", "-xzf", "/backup/" + name, "-C", "/target")
    fd = os.open(setup.ENV, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write((path / ".env").read_bytes())
    print("Restored. Review LAN_IP and run ./homelab install, then enable prior modules.")


def ca_root():
    config()
    if "step-ca" not in running():
        raise ValueError("Enable pki first.")
    output = dc("exec", "-T", "step-ca", "cat", "/home/step/certs/root_ca.crt", capture=True)
    print(output, end="")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("install")
    for opt in ("ip", "domain", "email"):
        p.add_argument("--" + opt)
    p.add_argument("--interactive", action="store_true")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--all", action="store_true")
    group.add_argument("--profile", choices=PROFILES, action="append")
    p = sub.add_parser("enable")
    p.add_argument("profiles", choices=PROFILES, nargs="+")
    p = sub.add_parser("disable")
    p.add_argument("profiles", choices=PROFILES, nargs="+")
    p = sub.add_parser("add")
    p.add_argument("name")
    p.add_argument("--host")
    p.add_argument("--port", type=int, required=True)
    p.add_argument("--scheme", choices=("http", "https"), default="http")
    p = sub.add_parser("dns-block")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--off", action="store_true")
    group.add_argument("--url", action="append")
    p = sub.add_parser("dns-forward")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--recursive", action="store_true")
    group.add_argument("--url", action="append")
    p = sub.add_parser("backup-verify")
    p.add_argument("path")
    p = sub.add_parser("restore")
    p.add_argument("path")
    p.add_argument("--trusted-backup", action="store_true", required=True)
    platform_ops.register(sub)
    for cmd in ("status", "doctor", "sync", "backup", "update", "ca-root"):
        sub.add_parser(cmd)
    args = parser.parse_args()
    cmd = args.command
    if cmd == "install":
        install(args)
    elif cmd == "enable":
        enable(args.profiles)
    elif cmd == "disable":
        config()
        selected = set(args.profiles)
        if "metrics" in selected and "beszel-agent" in running():
            selected.add("metrics-agent")
        active = running()
        services = [MODULES[p] for p in sorted(selected) if MODULES[p] in active]
        if services:
            dc("--profile", "*", "stop", *services)
        if "homepage" in running():
            sync_homepage(config()[0])
        print("Selected modules stopped; persistent data preserved.")
    elif cmd == "add":
        add(args)
    elif cmd == "dns-block":
        dns_block(args)
    elif cmd == "dns-forward":
        dns_forward(args)
    elif cmd == "backup-verify":
        manifest = verify_backup(args.path)
        print(f"Verified {len(manifest)} backup artifacts.")
    elif cmd == "restore":
        restore(args.path)
    elif cmd == "status":
        config()
        dc("--profile", "*", "ps")
    elif cmd == "doctor":
        doctor()
    elif cmd == "sync":
        sync_homepage(config()[0])
    elif cmd == "backup":
        backup()
    elif cmd == "update":
        profiles = enabled_profiles()
        backup()
        dc(*profile_args(profiles), "pull")
        dc(*profile_args(profiles), "up", "-d", "--wait", "--wait-timeout", "240")
    elif cmd == "ca-root":
        ca_root()
    else:
        platform_ops.dispatch(sys.modules[__name__], args)
    if cmd in {"add", "disable", "sync", "dns-block", "dns-forward", "update", "tls", "tls-renew", "rollback"} and "panel" in running():
        platform_ops.snapshot(sys.modules[__name__])


if __name__ == "__main__":
    try:
        with platform_ops.exclusive(ROOT):
            main()
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, StopIteration,
            subprocess.CalledProcessError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
