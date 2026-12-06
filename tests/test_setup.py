import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("setup", Path(__file__).resolve().parents[1] / "scripts/setup.py")
setup = importlib.util.module_from_spec(spec)
spec.loader.exec_module(setup)


class SetupTests(unittest.TestCase):
    def test_lan_ip(self):
        self.assertEqual(setup.validate_ip("192.168.15.30"), "192.168.15.30")
        for ip in ("0.0.0.0", "8.8.8.8", "127.0.0.1", "::1"):
            with self.assertRaises(ValueError):
                setup.validate_ip(ip)

    def test_zone(self):
        self.assertEqual(setup.validate_zone("HOME.ARPA."), "home.arpa")
        for domain in ("example.com", "bad..home.arpa", "-bad.home.arpa"):
            with self.assertRaises(ValueError):
                setup.validate_zone(domain)

    @patch.object(setup, "api")
    def test_create_record(self, api):
        api.return_value = {"response": {"records": []}}
        setup.ensure_record("http://local", "token", "home.arpa", "*.home.arpa", "192.168.15.30")
        self.assertEqual(api.call_count, 2)
        self.assertEqual(api.call_args.kwargs["overwrite"], "false")

    @patch.object(setup, "api")
    def test_existing_record(self, api):
        api.return_value = {"response": {"records": [
            {"name": "*.home.arpa", "type": "A", "rData": {"ipAddress": "192.168.15.30"}}
        ]}}
        setup.ensure_record("http://local", "token", "home.arpa", "*.home.arpa", "192.168.15.30")
        self.assertEqual(api.call_count, 1)

    @patch.object(setup, "api")
    def test_conflict(self, api):
        api.return_value = {"response": {"records": [
            {"name": "*.home.arpa", "type": "A", "rData": {"ipAddress": "192.168.15.99"}}
        ]}}
        with self.assertRaises(RuntimeError):
            setup.ensure_record("http://local", "token", "home.arpa", "*.home.arpa", "192.168.15.30")
        self.assertEqual(api.call_count, 1)

    @patch.object(setup, "api")
    def test_other_address_family_conflict(self, api):
        api.return_value = {"response": {"records": [
            {"name": "*.home.arpa", "type": "AAAA", "rData": {"ipAddress": "fd00::1"}}
        ]}}
        with self.assertRaises(RuntimeError):
            setup.ensure_record("http://local", "token", "home.arpa", "*.home.arpa", "192.168.15.30")
        api.assert_called_once_with("http://local", "zones/records/get", "token",
                                    domain="home.arpa", zone="home.arpa", listZone="true")

    def test_validate_config(self):
        def port(target, published=None, protocol="tcp"):
            return {"target": target, "published": str(published or target),
                    "protocol": protocol, "host_ip": "192.168.15.30"}
        config = {"services": {
            "dns": {"environment": {"DNS_SERVER_DOMAIN": "dns.home.arpa",
                                    "DNS_SERVER_ADMIN_PASSWORD": "a" * 24},
                    "ports": [port(53), port(53, protocol="udp"), port(5380, 15380)]},
            "proxy": {"environment": {"INITIAL_ADMIN_EMAIL": "admin@example.com",
                                      "INITIAL_ADMIN_PASSWORD": "b" * 24},
                      "ports": [port(80), port(443), port(81)]}}}
        self.assertEqual(setup.validate_config(config), ("192.168.15.30", "home.arpa"))
        config["services"]["proxy"]["ports"][2]["published"] = "15380"
        with self.assertRaises(ValueError):
            setup.validate_config(config)
        config["services"]["proxy"]["ports"][2]["published"] = "81"
        config["services"]["dns"]["ports"][0]["host_ip"] = "0.0.0.0"
        with self.assertRaises(ValueError):
            setup.validate_config(config)
