"""Tests for framework-independent security primitives."""
import hashlib
import unittest

from security.authz import (
    is_admin_role,
    is_staff_role,
    is_superadmin_role,
    normalize_role,
)
from security.passwords import hash_password, verify_password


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


if __name__ == "__main__":
    unittest.main()
