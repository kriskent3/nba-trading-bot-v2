import unittest
import os
import tempfile
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from kalshi_connector import KalshiClient

class TestKalshiConnectorSecurity(unittest.TestCase):
    def setUp(self):
        # Generate a temporary private key for testing
        self.private_key = rsa.generate_private_key(
            public_exponent=65537,
            key_size=2048
        )
        self.pem = self.private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.PKCS8,
            encryption_algorithm=serialization.NoEncryption()
        ).decode('utf-8')

        # Clear environment variables
        self.old_env = os.environ.copy()
        for key in ["KALSHI_KEY_ID", "KALSHI_PRIVATE_KEY", "KALSHI_PRIVATE_KEY_PATH"]:
            if key in os.environ:
                del os.environ[key]

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.old_env)

    def test_fail_loud_no_credentials(self):
        """Should raise ValueError if no credentials provided in live mode."""
        with self.assertRaises(ValueError) as cm:
            KalshiClient(mock_mode=False)
        self.assertIn("KALSHI_KEY_ID not found", str(cm.exception))

    def test_fail_loud_no_key(self):
        """Should raise ValueError if key id is provided but no key content/path."""
        os.environ["KALSHI_KEY_ID"] = "test_key_id"
        with self.assertRaises(ValueError) as cm:
            KalshiClient(mock_mode=False)
        self.assertIn("No Kalshi private key provided", str(cm.exception))

    def test_load_from_content(self):
        """Should successfully load private key from environment variable content."""
        os.environ["KALSHI_KEY_ID"] = "test_key_id"
        os.environ["KALSHI_PRIVATE_KEY"] = self.pem

        client = KalshiClient(mock_mode=False)
        self.assertFalse(client.mock_mode)
        self.assertTrue(hasattr(client, 'private_key'))
        self.assertEqual(client.key_id, "test_key_id")

    def test_load_from_path(self):
        """Should successfully load private key from a file path."""
        with tempfile.NamedTemporaryFile(delete=False) as tf:
            tf.write(self.pem.encode('utf-8'))
            temp_path = tf.name

        try:
            os.environ["KALSHI_KEY_ID"] = "test_key_id"
            os.environ["KALSHI_PRIVATE_KEY_PATH"] = temp_path

            client = KalshiClient(mock_mode=False)
            self.assertFalse(client.mock_mode)
            self.assertTrue(hasattr(client, 'private_key'))
        finally:
            if os.path.exists(temp_path):
                os.remove(temp_path)

    def test_mock_mode_still_works(self):
        """Mock mode should still initialize without real credentials."""
        client = KalshiClient(mock_mode=True)
        self.assertTrue(client.mock_mode)
        self.assertTrue(hasattr(client, 'private_key'))

if __name__ == '__main__':
    unittest.main()
