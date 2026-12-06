"""Opt-in operations; keep Docker access on the host, never in the web panel."""
import argparse
import contextlib
import datetime
import fcntl
import getpass
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import stat
import subprocess
import sys
import tempfile


@contextlib.contextmanager
def exclusive(root):
    fd = os.open(root / ".homelab.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("Another homelab operation is running.") from exc
        yield
    finally:
        os.close(fd)


def state_dir(root):
    path = root / "state"
    path.mkdir(mode=0o755, exist_ok=True)
    if path.is_symlink() or not path.is_dir():
        raise ValueError("state must be a real directory.")
    return path


def atomic_write(path, value, mode=0o600):
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w") as stream:
            stream.write(value)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def env_value(path, key):
    for line in path.read_text().splitlines():
        if line.startswith(key + "="):
            return line.split("=", 1)[1]
    return ""


def set_env(path, values):
    if path.is_symlink() or not path.is_file() or stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise ValueError("Protect .env with chmod 600 before editing.")
    text = path.read_text()
    for key, value in values.items():
        if not re.fullmatch(r"[A-Z0-9_]+", key) or not re.fullmatch(r"[A-Za-z0-9_+./=:@-]+", value):
            raise ValueError("Unsafe environment value.")
        pattern = r"^" + re.escape(key) + r"=.*$"
        if re.search(pattern, text, flags=re.M):
            text = re.sub(pattern, lambda _: key + "=" + value, text, flags=re.M)
        else:
            text += "\n" + key + "=" + value + "\n"
    atomic_write(path, text)


def ensure_panel_password(path):
    if len(env_value(path, "PANEL_PASSWORD")) < 24:
        set_env(path, {"PANEL_PASSWORD": secrets.token_hex(24)})


def compose_health(output):
    """Read Compose JSON or JSON-lines without exporting arbitrary container metadata."""
    if not output.strip():
        return {}
    try:
        rows = json.loads(output)
    except json.JSONDecodeError:
        rows = [json.loads(line) for line in output.splitlines() if line.strip()]
    if isinstance(rows, dict):
        rows = [rows]
    if not isinstance(rows, list):
        raise ValueError("Unexpected Compose status format.")
    result = {}
    states = {"running", "exited", "created", "restarting", "paused", "dead", "removing"}
    health_states = {"healthy", "unhealthy", "starting"}
    for row in rows:
        state = row.get("State", "").lower()
        health = row.get("Health", "").lower()
        state = state if state in states else "unknown"
        health = health if health in health_states else "not-configured"
        service = row["Service"]
        # Be conservative if multiple replicas are reported.
        if service in result and result[service] != (state, health):
            result[service] = ("mixed", "unknown")
        else:
            result[service] = (state, health)
    return result


def snapshot(h):
    cfg, ip, zone = h.config()
    statuses = compose_health(h.dc("--profile", "*", "ps", "--all", "--format", "json", capture=True))
    items = []
    for name, service in cfg["services"].items():
        state, health = statuses.get(name, ("not-created", "not-configured"))
        ports = [{"host": p["host_ip"], "port": p["published"], "protocol": p["protocol"]}
                 for p in service.get("ports", [])]
        items.append({"name": name, "state": state, "health": health, "ports": ports})
    domains = []
    domains_available = False
    if statuses.get("proxy", ("", ""))[0] == "running":
        try:
            token = h.npm_token(cfg)
            for entry in h.npm(cfg, "nginx/proxy-hosts", token=token):
                domains.append({"names": entry["domain_names"], "scheme": entry["forward_scheme"],
                                "host": entry["forward_host"], "port": entry["forward_port"],
                                "tls": bool(entry.get("ssl_forced"))})
            domains_available = True
        except (OSError, ValueError, RuntimeError, KeyError, TypeError):
            # Do not export API errors, credentials, headers or tokens.
            domains = []
    data = {"schema": 2, "ip": ip, "zone": zone, "services": items,
            "domains": domains, "domains_available": domains_available,
            "updated": datetime.datetime.now(datetime.timezone.utc).isoformat()}
    atomic_write(state_dir(h.ROOT) / "status.json", json.dumps(data, indent=2), 0o644)
    print("Panel snapshot refreshed.")
    if not domains_available:
        print("Warning: proxy route information unavailable.", file=sys.stderr)


def discover(h, apply=False):
    cfg, ip, zone = h.config()
    ids = h.run("docker", "ps", "--filter", "label=homelab.enable=true", "--format", "{{.ID}}", capture=True).splitlines()
    entries = []
    for ident in ids:
        item = json.loads(h.run("docker", "inspect", ident, capture=True))[0]
        labels = item["Config"].get("Labels") or {}
        if labels.get("com.docker.compose.project") == h.PROJECT:
            continue
        name = h.hostname(labels["homelab.name"], zone)
        port = int(labels["homelab.port"])
        scheme = labels.get("homelab.scheme", "http")
        if scheme not in ("http", "https") or not 1 <= port <= 65535:
            raise ValueError("Invalid discovery labels.")
        # Only use a published TCP host port reachable on LAN_IP.
        published = item["NetworkSettings"].get("Ports") or {}
        if not any(str(p["HostPort"]) == str(port) and p["HostIp"] in ("0.0.0.0", ip)
                   for key, bindings in published.items() if key.endswith("/tcp") for p in bindings or []):
            raise ValueError("Container must publish the labeled host port on LAN_IP.")
        entries.append(argparse.Namespace(name=name, host=ip, port=port, scheme=scheme))
    apply_routes(h, cfg, entries, apply)


def restic_env(h):
    env = os.environ.copy()
    for key in ("RESTIC_REPOSITORY", "RESTIC_PASSWORD_FILE"):
        env[key] = env.get(key) or env_value(h.setup.ENV, key)
        if not env[key]:
            raise ValueError("Set " + key + " in .env or the environment.")
    path = Path(env["RESTIC_PASSWORD_FILE"]).expanduser().resolve()
    if not path.is_file() or stat.S_IMODE(path.stat().st_mode) & 0o077:
        raise ValueError("Restic password file must exist and be private (chmod 600).")
    env["RESTIC_PASSWORD_FILE"] = str(path)
    if not shutil.which("restic"):
        raise ValueError("Install Restic on the host first.")
    return env


def restic(h, args):
    env = restic_env(h)
    def run(*cmd):
        subprocess.run(["restic", *cmd], env=env, check=True, cwd=h.ROOT)
    if args.action == "init":
        run("init")
    elif args.action == "backup":
        path = h.backup()
        run("backup", str(path), "--tag", "homelab")
        run("check")
        if args.remove_local:
            shutil.rmtree(path)
    elif args.action == "check":
        run("check", *(["--read-data"] if args.read_data else []))
    elif args.action == "snapshots":
        run("snapshots", "--tag", "homelab")
    elif args.action == "restore":
        target = Path(args.target).expanduser().resolve()
        if target.exists() and (not target.is_dir() or any(target.iterdir())):
            raise ValueError("Restore target must be an empty directory.")
        target.mkdir(mode=0o700, parents=True, exist_ok=True)
        if stat.S_IMODE(target.stat().st_mode) & 0o077:
            raise ValueError("Restore directory must be private (chmod 700).")
        if args.snapshot == "latest":
            run("restore", "latest", "--tag", "homelab", "--target", str(target))
        else:
            run("restore", args.snapshot, "--target", str(target))


def image_lock(h):
    cfg, _, _ = h.config()
    names = h.running()
    locks = {}
    for service in sorted(names):
        if service == "panel":
            continue
        cid = h.dc("--profile", "*", "ps", "-q", service, capture=True).strip()
        data = json.loads(h.run("docker", "inspect", cid, capture=True))[0]
        image = json.loads(h.run("docker", "image", "inspect", data["Image"], capture=True))[0]
        digests = image.get("RepoDigests", [])
        if not digests:
            raise ValueError("No repository digest for " + service)
        locks[service] = {"image": digests[0]}
    if not locks:
        raise ValueError("No running image-backed services.")
    path = h.ROOT / "state"
    state_dir(h.ROOT)
    atomic_write(path / "images.lock.json", json.dumps({"services": locks}, indent=2))
    print("Image lock written. Apply with explicit Compose override; data rollback requires a backup.")


def pair(h):
    key = getpass.getpass("Beszel public KEY: ").strip()
    token = getpass.getpass("Beszel TOKEN: ").strip()
    set_env(h.setup.ENV, {"BESZEL_KEY": key, "BESZEL_TOKEN": token})
    h.enable(["metrics-agent"])


def export_config(h, path):
    cfg, _, zone = h.config()
    token = h.npm_token(cfg)
    records = []
    for entry in h.npm(cfg, "nginx/proxy-hosts", token=token):
        for name in entry["domain_names"]:
            if "*" not in name and name.endswith("." + zone):
                records.append({"name": name, "host": entry["forward_host"],
                                "port": entry["forward_port"], "scheme": entry["forward_scheme"]})
    path = Path(path).resolve()
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "w") as stream:
        json.dump({"version": 1, "services": records}, stream, indent=2)


def import_config(h, path, apply):
    data = json.loads(Path(path).read_text())
    if data["version"] != 1 or not isinstance(data["services"], list):
        raise ValueError("Unsupported config format.")
    cfg, _, zone = h.config()
    entries = []
    for item in data["services"]:
        name = h.hostname(item["name"], zone)
        host = h.backend(item["host"])
        port, scheme = int(item["port"]), item["scheme"]
        if not 1 <= port <= 65535 or scheme not in ("http", "https"):
            raise ValueError("Invalid imported service.")
        entries.append(argparse.Namespace(name=name, host=host, port=port, scheme=scheme))
    apply_routes(h, cfg, entries, apply)


def apply_routes(h, cfg, entries, apply):
    """Reject known conflicts across the entire batch before any write."""
    unique = {}
    for entry in entries:
        desired = (entry.host, entry.port, entry.scheme)
        if entry.name in unique and unique[entry.name][0] != desired:
            raise ValueError("Conflicting batch route: " + entry.name)
        unique[entry.name] = (desired, entry)
    if apply and unique:
        token = h.npm_token(cfg)
        existing = h.npm(cfg, "nginx/proxy-hosts", token=token)
        for name, (desired, _) in unique.items():
            matches = [row for row in existing if name in row["domain_names"]]
            if matches and (len(matches) != 1 or (matches[0].get("forward_host"),
                    matches[0].get("forward_port"), matches[0].get("forward_scheme")) != desired):
                raise ValueError("Existing proxy host conflicts: " + name)
    for _, entry in unique.values():
        print(entry.name, "->", entry.host, entry.port)
        if apply:
            h.add(entry)


def register(sub):
    sub.add_parser("snapshot", help="Refresh read-only web panel.")
    p = sub.add_parser("discover")
    p.add_argument("--apply", action="store_true")
    p = sub.add_parser("export")
    p.add_argument("path")
    p = sub.add_parser("import")
    p.add_argument("path")
    p.add_argument("--apply", action="store_true")
    sub.add_parser("lock-images")
    sub.add_parser("pair-beszel")
    p = sub.add_parser("monitor-sync")
    p.add_argument("--apply", action="store_true")
    p = sub.add_parser("tls")
    p.add_argument("name")
    p.add_argument("--replace", action="store_true")
    sub.add_parser("tls-renew")
    p = sub.add_parser("rollback")
    p.add_argument("manifest")
    p.add_argument("--confirm", action="store_true", required=True)
    p = sub.add_parser("restic")
    actions = p.add_subparsers(dest="action", required=True)
    for action in ("init", "snapshots"):
        actions.add_parser(action)
    check = actions.add_parser("check")
    check.add_argument("--read-data", action="store_true", help="Read and verify all repository data.")
    b = actions.add_parser("backup")
    b.add_argument("--remove-local", action="store_true")
    b = actions.add_parser("restore")
    b.add_argument("snapshot")
    b.add_argument("target")


def dispatch(h, args):
    cmd = args.command
    if cmd == "snapshot":
        snapshot(h)
    elif cmd == "discover":
        discover(h, args.apply)
    elif cmd == "export":
        export_config(h, args.path)
    elif cmd == "import":
        import_config(h, args.path, args.apply)
    elif cmd == "lock-images":
        image_lock(h)
    elif cmd == "pair-beszel":
        pair(h)
    elif cmd == "restic":
        restic(h, args)
    elif cmd == "monitor-sync":
        monitor_sync(h, args.apply)
    elif cmd == "tls":
        import tls_ops
        tls_ops.issue(h, args.name, args.replace)
    elif cmd == "tls-renew":
        import tls_ops
        tls_ops.renew_all(h)
    elif cmd == "rollback":
        rollback(h, args.manifest)


def monitor_sync(h, apply):
    cfg, ip, zone = h.config()
    token = h.npm_token(cfg)
    items = {}
    for entry in h.npm(cfg, "nginx/proxy-hosts", token=token):
        if not entry.get("enabled", True):
            continue
        for name in entry["domain_names"]:
            if "*" not in name and name.endswith("." + zone):
                # Monitor backend availability without requiring LAN DNS or CA trust inside Kuma.
                items["homelab:" + name] = (
                    entry["forward_scheme"] + "://" + entry["forward_host"]
                    + ":" + str(entry["forward_port"])
                )
    for name, url in items.items():
        print(name, url)
    if not apply:
        return
    if "kuma" not in h.running():
        raise ValueError("Enable monitoring first.")
    try:
        from uptime_kuma_api import UptimeKumaApi, MonitorType
    except ImportError as exc:
        raise ValueError("Install optional dependencies: python -m pip install -r requirements-automation.txt in a virtualenv.") from exc
    username = os.environ.get("KUMA_USERNAME") or input("Kuma username: ").strip()
    password = os.environ.get("KUMA_PASSWORD") or getpass.getpass("Kuma password: ")
    with UptimeKumaApi(h.endpoint(cfg, "kuma", 3001)) as api:
        api.login(username, password)
        pending = pending_monitors(items, api.get_monitors())
        for name, url in pending:
            api.add_monitor(type=MonitorType.HTTP, name=name, url=url, interval=60,
                            ignoreTls=False)


def pending_monitors(items, existing):
    pending = []
    for name, url in items.items():
        matches = [m for m in existing if m["name"] == name]
        if matches:
            if len(matches) != 1 or matches[0].get("url") != url:
                raise ValueError("Existing monitor conflicts: " + name)
        else:
            pending.append((name, url))
    return pending


def rollback(h, manifest):
    data = json.loads(Path(manifest).read_text())
    if set(data) != {"services"} or not isinstance(data["services"], dict):
        raise ValueError("Invalid image manifest.")
    allowed = set(h.MODULES.values()) | {"dns", "proxy"}
    active = h.running()
    if not data["services"] or not set(data["services"]) <= allowed - {"panel"}:
        raise ValueError("Unexpected services in image manifest.")
    for service, entry in data["services"].items():
        if set(entry) != {"image"} or not re.fullmatch(r"[A-Za-z0-9._:/-]+@sha256:[a-f0-9]{64}", entry["image"]):
            raise ValueError("Only immutable image digests are allowed.")
        if service not in active:
            raise ValueError("Enable target service before rolling back: " + service)
    print("Backing up current data. Image rollback cannot reverse database migrations.")
    h.backup()
    path = state_dir(h.ROOT) / "rollback.compose.json"
    atomic_write(path, json.dumps(data))
    h.dc(*h.profile_args(h.enabled_profiles()), "-f", str(h.ROOT / "compose.yaml"),
         "-f", str(path), "up", "-d", "--wait", "--wait-timeout", "240",
         *sorted(data["services"]))
