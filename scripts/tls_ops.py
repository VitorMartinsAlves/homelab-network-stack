"""Issue private certificates via the local Step CA, upload to NPM, renew explicitly."""
import datetime
import json
import re
import secrets
import socket
import ssl
import time
from urllib.request import Request



def upload(h, cfg, token, ident, cert, key):
    boundary = secrets.token_hex(24)
    parts = []
    chain = re.findall(r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", cert, re.S)
    if len(chain) < 2:
        raise ValueError("Expected a leaf and intermediate certificate.")
    fields = (("certificate", "cert.pem", chain[0] + "\n"),
              ("intermediate_certificate", "chain.pem", "\n".join(chain[1:]) + "\n"),
              ("certificate_key", "key.pem", key))
    for field, filename, contents in fields:
        parts.append(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{field}\"; filename=\"{filename}\"\r\nContent-Type: application/x-pem-file\r\n\r\n".encode()
                     + contents.encode() + b"\r\n")
    body = b"".join(parts) + f"--{boundary}--\r\n".encode()
    req = Request(h.endpoint(cfg, "proxy", 81) + f"/api/nginx/certificates/{ident}/upload",
                  data=body, headers={"Authorization": "Bearer " + token,
                                      "Content-Type": "multipart/form-data; boundary=" + boundary})
    with h.setup.OPENER.open(req, timeout=30) as res:
        return json.load(res)


def verify_served_certificate(ip, domain, root, leaf, timeout=45):
    """Wait for Nginx reload and verify SNI, trust chain and the exact new leaf."""
    ctx = ssl.create_default_context(cadata=root)
    match = re.search(r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", leaf, re.S)
    if not match:
        raise ValueError("Expected a PEM leaf certificate.")
    expected = ssl.PEM_cert_to_DER_cert(match.group(0))
    deadline = time.monotonic() + timeout
    while True:
        try:
            with socket.create_connection((ip, 443), timeout=3) as connection:
                with ctx.wrap_socket(connection, server_hostname=domain) as tls:
                    if tls.getpeercert(binary_form=True) == expected:
                        return
                    raise RuntimeError("Proxy still serves a different certificate.")
        except (OSError, RuntimeError) as exc:
            if time.monotonic() >= deadline:
                raise RuntimeError(f"Proxy did not serve the new verified certificate for {domain}: {exc}") from exc
            time.sleep(1)


def issue(h, name, replace=False):
    cfg, ip, zone = h.config()
    domain = h.hostname(name, zone)
    if "step-ca" not in h.running():
        raise ValueError("Enable pki first.")
    token = h.npm_token(cfg)
    matches = [e for e in h.npm(cfg, "nginx/proxy-hosts", token=token)
               if domain in e["domain_names"]]
    if len(matches) != 1 or matches[0]["domain_names"] != [domain]:
        raise ValueError("Create a single-domain proxy host first.")
    host = matches[0]
    cert_name = "homelab:" + domain
    certs = [e for e in h.npm(cfg, "nginx/certificates", token=token)
             if e.get("nice_name") == cert_name and e.get("provider") == "other"]
    if len(certs) > 1:
        raise ValueError("Duplicate managed certificates; review in NPM.")
    current = int(host.get("certificate_id") or 0)
    if current and (not certs or current != certs[0]["id"]) and not replace:
        raise ValueError("Existing non-managed certificate; use --replace explicitly.")
    password = cfg["services"]["step-ca"]["environment"].get("DOCKER_STEPCA_INIT_PASSWORD")
    if not password:
        raise ValueError("Set STEP_CA_INIT_PASSWORD to the original CA admin provisioner password in .env.")
    tmp = "/tmp/homelab-" + secrets.token_hex(12)
    h.dc("exec", "-T", "step-ca", "mkdir", "-m", "700", tmp)
    try:
        h.dc("exec", "-T", "step-ca", "sh", "-c",
             'umask 077; cat > "$1"', "sh", tmp + "/password", input=password + "\n")
        h.dc("exec", "-T", "step-ca", "step", "ca", "certificate", domain,
             tmp + "/cert.pem", tmp + "/key.pem", "--ca-url", "https://localhost:9000",
             "--root", "/home/step/certs/root_ca.crt", "--provisioner", "admin",
             "--provisioner-password-file", tmp + "/password")
        cert = h.dc("exec", "-T", "step-ca", "cat", tmp + "/cert.pem", capture=True)
        if cert.count("-----BEGIN CERTIFICATE-----") == 1:
            cert += "\n" + h.dc("exec", "-T", "step-ca", "cat", "/home/step/certs/intermediate_ca.crt", capture=True)
        key = h.dc("exec", "-T", "step-ca", "cat", tmp + "/key.pem", capture=True)
        if not cert.startswith("-----BEGIN CERTIFICATE-----") or "PRIVATE KEY-----" not in key:
            raise ValueError("CA did not produce a valid PEM pair.")
        if certs:
            ident = certs[0]["id"]
        else:
            ident = h.npm(cfg, "nginx/certificates", "POST", token,
                          {"provider": "other", "nice_name": cert_name,
                           "domain_names": [domain]})["id"]
        upload(h, cfg, token, ident, cert, key)
        h.npm(cfg, f"nginx/proxy-hosts/{host['id']}", "PUT", token,
              {"certificate_id": ident, "ssl_forced": True})
        root = h.dc("exec", "-T", "step-ca", "cat", "/home/step/certs/root_ca.crt", capture=True)
        verify_served_certificate(ip, domain, root, cert)
        print("Private TLS configured and verified:", domain)
    finally:
        h.dc("exec", "-T", "step-ca", "rm", "-rf", tmp)


def renew_all(h):
    cfg, _, zone = h.config()
    token = h.npm_token(cfg)
    for cert in h.npm(cfg, "nginx/certificates", token=token):
        name = cert.get("nice_name", "")
        if cert.get("provider") != "other" or not name.startswith("homelab:"):
            continue
        domain = h.hostname(name.removeprefix("homelab:"), zone)
        expires = cert.get("expires_on")
        if expires:
            try:
                end = datetime.datetime.fromisoformat(expires.replace("Z", "+00:00"))
                if end.tzinfo is None:
                    end = end.replace(tzinfo=datetime.timezone.utc)
                if end - datetime.datetime.now(datetime.timezone.utc) > datetime.timedelta(hours=8):
                    continue
            except ValueError:
                pass
        issue(h, domain)
