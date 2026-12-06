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
