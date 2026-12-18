"""Tests for stable Redis cache key generation."""
import unittest

from utils.cache_keys import make_cache_key


class CacheKeyTests(unittest.TestCase):
    def test_key_is_stable_and_namespaced(self):
        first = make_cache_key("resources", "query", 1)
        second = make_cache_key("resources", "query", 1)
        self.assertEqual(first, second)
        self.assertTrue(first.startswith("res_web:resources:"))

    def test_different_parts_produce_different_keys(self):
        self.assertNotEqual(
            make_cache_key("resources", "query", 1),
            make_cache_key("resources", "query", 2),
        )

    def test_empty_parts_use_default_namespace(self):
        self.assertTrue(make_cache_key().startswith("res_web:k:"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
