import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import homelab


class BackupManifestTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name)
        self.manifest = {}
        for name in (".env", "dns_config.tar.gz", "proxy_data.tar.gz", "proxy_certs.tar.gz"):
            data = name.encode()
            (self.path / name).write_bytes(data)
            self.manifest[name] = hashlib.sha256(data).hexdigest()
        self.write_manifest()

    def write_manifest(self):
        (self.path / "manifest.json").write_text(json.dumps(self.manifest))

    def test_valid(self):
        self.assertEqual(homelab.verify_backup(self.path), self.manifest)

    def test_missing_core_volume(self):
        del self.manifest["dns_config.tar.gz"]
        self.write_manifest()
        with self.assertRaisesRegex(ValueError, "incomplete"):
            homelab.verify_backup(self.path)

    def test_tampered_file(self):
        (self.path / "proxy_data.tar.gz").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "checksum"):
            homelab.verify_backup(self.path)

    def test_symlink_artifact(self):
        item = self.path / "proxy_data.tar.gz"
        item.unlink()
        item.symlink_to(self.path / ".env")
        with self.assertRaisesRegex(ValueError, "checksum"):
            homelab.verify_backup(self.path)

    def test_restore_checks_before_docker_mutation(self):
        (self.path / "manifest.json").unlink()
        with patch.object(homelab, "run") as docker:
            with self.assertRaisesRegex(ValueError, "incomplete"):
                homelab.restore(self.path)
            docker.assert_not_called()
