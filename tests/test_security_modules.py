"""Tests for framework-independent security primitives."""
import hashlib
import unittest
from unittest.mock import patch

from security.authz import (
    is_admin_role,
    is_staff_role,
    is_superadmin_role,
    normalize_role,
)
from security.passwords import hash_password, verify_password
from security.url_validation import img_proxy_url_ok


class RolePolicyTests(unittest.TestCase):
    def test_normalizes_known_roles(self):
        self.assertEqual(normalize_role(" SuperAdmin "), "superadmin")
        self.assertEqual(normalize_role("ROOT"), "superadmin")
        self.assertEqual(normalize_role("ADMIN"), "admin")
        self.assertEqual(normalize_role(None), "user")
        self.assertEqual(normalize_role("unknown"), "user")

    def test_staff_and_admin_are_distinct(self):
        self.assertTrue(is_staff_role("admin"))
        self.assertTrue(is_staff_role("superadmin"))
        self.assertFalse(is_staff_role("user"))
        self.assertTrue(is_admin_role("admin"))
        self.assertFalse(is_admin_role("superadmin"))
        self.assertTrue(is_superadmin_role("root"))
        self.assertFalse(is_superadmin_role("admin"))


class PasswordPolicyTests(unittest.TestCase):
    def test_bcrypt_round_trip(self):
        encoded = hash_password("a-long-test-password")
        self.assertTrue(encoded.startswith(("$2b$", "$2a$")))
        self.assertTrue(verify_password("a-long-test-password", encoded))
        self.assertFalse(verify_password("wrong-password", encoded))

    def test_legacy_sha256_compatibility(self):
        legacy = hashlib.sha256(b"legacy-password").hexdigest()
        self.assertTrue(verify_password("legacy-password", legacy))
        self.assertFalse(verify_password("incorrect", legacy))

    def test_rejects_empty_malformed_and_unknown_hashes(self):
        for value in ("", "not-a-hash", "a" * 63, "$2b$invalid"):
            self.assertFalse(verify_password("anything", value))



class ImageProxyUrlValidationTests(unittest.TestCase):
    @patch("security.url_validation.socket.getaddrinfo")
    def test_accepts_allowed_public_host(self, resolve):
        resolve.return_value = [(None, None, None, None, ("8.8.8.8", 443))]
        self.assertEqual(
            img_proxy_url_ok("https://image.tmdb.org/t/p/poster.jpg"),
            (True, ""),
        )

    def test_rejects_host_confusion_and_non_https(self):
        cases = (
            ("https://evil.com/?x=image.tmdb.org", "host"),
            ("https://tmdb.org.evil.com/image.jpg", "host"),
            ("https://image.tmdb.org@evil.com/image.jpg", "userinfo"),
            ("http://image.tmdb.org/image.jpg", "scheme"),
            ("https://image.tmdb.org:bad/image.jpg", "unparsable"),
            ("https://[invalid/image.jpg", "unparsable"),
            ("", "empty"),
        )
        for url, reason in cases:
            with self.subTest(url=url):
                self.assertEqual(img_proxy_url_ok(url), (False, reason))

    @patch("security.url_validation.socket.getaddrinfo")
    def test_rejects_private_dns_target(self, resolve):
        resolve.return_value = [(None, None, None, None, ("127.0.0.1", 443))]
        self.assertEqual(
            img_proxy_url_ok("https://image.tmdb.org/image.jpg"),
            (False, "private-ip"),
        )

    @patch("security.url_validation.socket.getaddrinfo", side_effect=OSError("DNS failed"))
    def test_rejects_dns_failure(self, resolve):
        self.assertEqual(
            img_proxy_url_ok("https://image.tmdb.org/image.jpg"),
            (False, "dns"),
        )


if __name__ == "__main__":
    unittest.main()
