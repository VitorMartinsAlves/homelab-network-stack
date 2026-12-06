import sys
import tempfile
import unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import platform_ops

class OperationsTests(unittest.TestCase):
    def test_lock(self):
        with tempfile.TemporaryDirectory() as root:
            with platform_ops.exclusive(Path(root)):
                with self.assertRaises(RuntimeError):
                    with platform_ops.exclusive(Path(root)):
                        pass
    def test_password(self):
        with tempfile.TemporaryDirectory() as root:
            p = Path(root) / ".env"
            p.write_text("PANEL_PASSWORD=\nOTHER=value\n")
            p.chmod(0o600)
            platform_ops.ensure_panel_password(p)
            first = p.read_text()
            self.assertIn("OTHER=value", first)
            self.assertEqual(len(platform_ops.env_value(p, "PANEL_PASSWORD")), 48)
            platform_ops.ensure_panel_password(p)
            self.assertEqual(first, p.read_text())
            with self.assertRaises(ValueError):
                platform_ops.set_env(p, {"BAD": "a\nb"})


class ResticRecoveryTests(unittest.TestCase):
    def test_latest_filters_homelab_tag(self):
        from argparse import Namespace
        from unittest.mock import MagicMock, patch
        h = MagicMock()
        with tempfile.TemporaryDirectory() as root:
            h.ROOT = Path(root)
            target = h.ROOT / "recovery"
            with patch.object(platform_ops, "restic_env", return_value={}), patch.object(platform_ops.subprocess, "run") as run:
                platform_ops.restic(h, Namespace(action="restore", snapshot="latest", target=str(target)))
                run.assert_called_once_with(["restic", "restore", "latest", "--tag", "homelab", "--target", str(target)], env={}, check=True, cwd=h.ROOT)

    def test_refuses_nonprivate_restore_directory(self):
        from argparse import Namespace
        from unittest.mock import MagicMock, patch
        h = MagicMock()
        with tempfile.TemporaryDirectory() as root:
            h.ROOT = Path(root)
            target = h.ROOT / "public"
            target.mkdir()
            target.chmod(0o755)
            with patch.object(platform_ops, "restic_env", return_value={}), patch.object(platform_ops.subprocess, "run") as run:
                with self.assertRaisesRegex(ValueError, "private"):
                    platform_ops.restic(h, Namespace(action="restore", snapshot="latest", target=str(target)))
                run.assert_not_called()

    def test_full_data_check(self):
        from argparse import Namespace
        from unittest.mock import MagicMock, patch
        h = MagicMock()
        with patch.object(platform_ops, "restic_env", return_value={}), patch.object(platform_ops.subprocess, "run") as run:
            platform_ops.restic(h, Namespace(action="check", read_data=True))
            run.assert_called_once_with(["restic", "check", "--read-data"], env={}, check=True, cwd=h.ROOT)


class SnapshotTests(unittest.TestCase):
    def test_compose_json_formats(self):
        import json
        rows = [{"Service": "dns", "State": "running", "Health": "healthy",
                 "Command": "sensitive command"},
                {"Service": "proxy", "State": "exited", "Health": ""}]
        expected = {"dns": ("running", "healthy"), "proxy": ("exited", "not-configured")}
        self.assertEqual(platform_ops.compose_health(json.dumps(rows)), expected)
        self.assertEqual(platform_ops.compose_health("\n".join(map(json.dumps, rows))), expected)
        self.assertEqual(platform_ops.compose_health(""), {})

    def test_mixed_replicas_and_unknown_state(self):
        import json
        rows = [{"Service": "dns", "State": "running", "Health": "healthy"},
                {"Service": "dns", "State": "exited", "Health": ""},
                {"Service": "proxy", "State": "secret", "Health": "secret"}]
        self.assertEqual(platform_ops.compose_health(json.dumps(rows)),
                         {"dns": ("mixed", "unknown"), "proxy": ("unknown", "not-configured")})

    def test_snapshot_when_proxy_unavailable(self):
        import json
        from unittest.mock import MagicMock
        h = MagicMock()
        h.config.return_value = ({"services": {"dns": {}, "proxy": {}, "panel": {}}},
                                 "10.0.0.1", "home.arpa")
        h.dc.return_value = json.dumps([{"Service": "dns", "State": "running", "Health": "healthy"},
                                        {"Service": "proxy", "State": "running", "Health": "unhealthy"}])
        h.npm_token.side_effect = OSError("sensitive credential")
        with tempfile.TemporaryDirectory() as root:
            h.ROOT = Path(root)
            platform_ops.snapshot(h)
            output = (h.ROOT / "state/status.json").read_text()
            data = json.loads(output)
            self.assertFalse(data["domains_available"])
            self.assertEqual(data["domains"], [])
            self.assertEqual(data["services"][2]["state"], "not-created")
            self.assertNotIn("sensitive credential", output)
