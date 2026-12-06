"""Local read-only admin dashboard. No Docker access, subprocesses or writes."""
import base64
import hmac
import json
import os
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

USER = os.environ.get("PANEL_USER", "admin")
PASSWORD = os.environ.get("PANEL_PASSWORD", "")
EXPECTED = "Basic " + base64.b64encode((USER + ":" + PASSWORD).encode()).decode()
PAGE = Path(__file__).with_name("index.html").read_bytes()


def authorized(value):
    return len(PASSWORD) >= 24 and hmac.compare_digest(value.encode(), EXPECTED.encode())


class Handler(BaseHTTPRequestHandler):
    def reply(self, status, body, kind, auth=False):
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        if auth:
            self.send_header("WWW-Authenticate", 'Basic realm="Homelab local panel"')
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if not authorized(self.headers.get("Authorization", "")):
            return self.reply(401, b"Authentication required", "text/plain", True)
        if self.path == "/":
            return self.reply(200, PAGE, "text/html; charset=utf-8")
        if self.path == "/api/status":
            path = Path("/state/status.json")
            try:
                with path.open("rb") as stream:
                    body = stream.read(1024 * 1024 + 1)
                if len(body) > 1024 * 1024:
                    raise ValueError("Snapshot too large")
                json.loads(body)
            except (OSError, ValueError):
                return self.reply(503, b'{"error":"Run ./homelab snapshot"}', "application/json")
            return self.reply(200, body, "application/json")
        return self.reply(404, b"Not found", "text/plain")


if __name__ == "__main__":
    if len(PASSWORD) < 24:
        raise SystemExit("PANEL_PASSWORD must contain at least 24 characters")
    ThreadingHTTPServer(("0.0.0.0", 8088), Handler).serve_forever()
