import unittest
from unittest.mock import Mock

from repositories.settings import SettingsRepository
from services.settings_service import SettingsService


class SettingsRepositoryTests(unittest.TestCase):
    def test_reads_setting_and_always_closes_connection(self):
        cursor = Mock()
        cursor.fetchone.return_value = {"value": "db-value"}
        connection = Mock()
        connection.cursor.return_value = cursor
        repository = SettingsRepository(lambda: connection)

        self.assertEqual(repository.get_value("SITE_NAME"), "db-value")
        cursor.execute.assert_called_once_with(
            "SELECT `value` FROM settings WHERE `key`=%s", ("site_name",)
        )
        connection.close.assert_called_once()


class SettingsServiceTests(unittest.TestCase):
    def test_environment_value_has_priority(self):
        repository = Mock()
        service = SettingsService(repository, {"SITE_NAME": "env-value"})
        self.assertEqual(service.get("site_name", "default"), "env-value")
        repository.get_value.assert_not_called()

    def test_database_value_is_used_as_fallback(self):
        repository = Mock()
        repository.get_value.return_value = "db-value"
        service = SettingsService(repository, {})
        self.assertEqual(service.get("site_name"), "db-value")

    def test_default_survives_repository_failure(self):
        repository = Mock()
        repository.get_value.side_effect = RuntimeError("database unavailable")
        service = SettingsService(repository, {})
        self.assertEqual(service.get("site_name", "fallback"), "fallback")

    def test_tmdb_key_is_required(self):
        service = SettingsService(Mock(get_value=Mock(return_value=None)), {})
        with self.assertRaisesRegex(RuntimeError, "TMDB API Key 未配置"):
            service.get_tmdb_api_key()


if __name__ == "__main__":
    unittest.main()
