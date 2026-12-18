"""Tests for database pool configuration without opening a real connection."""
import unittest

from database.pool import build_database_pool


class FakeDriver:
    class cursors:
        DictCursor = object()


class FakePool:
    def __init__(self, **kwargs):
        self.kwargs = kwargs


class DatabasePoolConfigurationTests(unittest.TestCase):
    def test_uses_environment_overrides_and_dict_cursor(self):
        env = {
            "DB_HOST": "db.internal",
            "DB_PORT": "3307",
            "DB_USER": "resource_app",
            "DB_PASSWORD": "secret",
            "DB_NAME": "resource_test",
        }
        config, pool = build_database_pool(env, FakePool, FakeDriver)
        self.assertEqual(config["host"], "db.internal")
        self.assertEqual(config["port"], 3307)
        self.assertEqual(config["user"], "resource_app")
        self.assertEqual(config["password"], "secret")
        self.assertEqual(config["database"], "resource_test")
        self.assertIs(config["cursorclass"], FakeDriver.cursors.DictCursor)
        self.assertIsInstance(pool, FakePool)

    def test_preserves_pool_capacity_and_session_settings(self):
        _, pool = build_database_pool({}, FakePool, FakeDriver)
        options = pool.kwargs
        self.assertEqual(options["maxconnections"], 30)
        self.assertEqual(options["mincached"], 3)
        self.assertEqual(options["maxcached"], 8)
        self.assertTrue(options["blocking"])
        self.assertEqual(options["ping"], 1)
        self.assertEqual(
            options["setsession"],
            ["SET NAMES utf8mb4", "SET time_zone = '+08:00'"],
        )
        self.assertIs(options["creator"], FakeDriver)


if __name__ == "__main__":
    unittest.main(verbosity=2)
