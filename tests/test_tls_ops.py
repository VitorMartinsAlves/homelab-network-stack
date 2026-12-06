import sys
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import tls_ops


class TLSReadinessTests(unittest.TestCase):
    @patch.object(tls_ops.ssl, "PEM_cert_to_DER_cert", return_value=b"new")
    @patch.object(tls_ops.ssl, "create_default_context")
    @patch.object(tls_ops.socket, "create_connection")
    @patch.object(tls_ops.time, "sleep")
    def test_waits_for_new_certificate(self, sleep, socket, context, der):
        tls = context.return_value.wrap_socket.return_value.__enter__.return_value
        tls.getpeercert.side_effect = [b"old", b"new"]
        tls_ops.verify_served_certificate(
            "192.168.1.50", "app.home.arpa", "root",
            "-----BEGIN CERTIFICATE-----\nleaf\n-----END CERTIFICATE-----")
        self.assertEqual(socket.call_count, 2)
        context.assert_called_once_with(cadata="root")
        self.assertEqual(context.return_value.wrap_socket.call_args.kwargs["server_hostname"], "app.home.arpa")
        sleep.assert_called_once()

    @patch.object(tls_ops.ssl, "PEM_cert_to_DER_cert", return_value=b"new")
    @patch.object(tls_ops.ssl, "create_default_context")
    @patch.object(tls_ops.socket, "create_connection", side_effect=OSError("unavailable"))
    def test_failure_is_not_suppressed(self, socket, context, der):
        with self.assertRaisesRegex(RuntimeError, "did not serve"):
            tls_ops.verify_served_certificate(
                "192.168.1.50", "app.home.arpa", "root",
                "-----BEGIN CERTIFICATE-----\nleaf\n-----END CERTIFICATE-----", timeout=0)
