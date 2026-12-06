import sys
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import homelab


class CliTests(unittest.TestCase):
    def test_hostname(self):
        self.assertEqual(homelab.hostname("Jellyfin", "home.arpa"), "jellyfin.home.arpa")
        for bad in ("outside.com", "*.home.arpa", "../x", "-foo"):
            with self.assertRaises(ValueError):
                homelab.hostname(bad, "home.arpa")

    def test_backend(self):
        self.assertEqual(homelab.backend("192.168.1.20"), "192.168.1.20")
        self.assertEqual(homelab.backend("homepage"), "homepage")
        for bad in ("8.8.8.8", "example.com", "a;ls", "http://host"):
            with self.assertRaises(ValueError):
                homelab.backend(bad)

    def test_urls(self):
        self.assertEqual(homelab.https_urls(["https://dns.example/dns-query"]),
                         "https://dns.example/dns-query")
        for bad in ("http://example.com", "https://user:pass@example.com", "https://a,b"):
            with self.assertRaises(ValueError):
                homelab.https_urls([bad])

    @patch.object(homelab, "npm")
    @patch.object(homelab, "npm_token", return_value="token")
    @patch.object(homelab, "running", return_value=set())
    @patch.object(homelab, "config", return_value=({}, "192.168.1.20", "home.arpa"))
    def test_proxy_conflict(self, config, running, token, npm):
        from argparse import Namespace
        npm.return_value = [{"domain_names": ["app.home.arpa"], "forward_host": "other"}]
        with self.assertRaises(ValueError):
            homelab.add(Namespace(name="app", host=None, port=8080, scheme="http"))
        npm.assert_called_once()
