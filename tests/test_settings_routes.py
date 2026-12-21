import unittest
from unittest.mock import Mock
from flask import Flask, jsonify, session

from repositories.settings import SettingsRepository
from routes.settings import register_settings_routes
from services.settings_service import SettingsService


class Cursor:
    def __init__(self):
        self.calls = []
        self.rows = [{
            "key": "tmdb_api_key", "value": "secret-value-1234",
            "description": "", "updated_at": "2026-12-19 10:00:00",
        }, {
            "key": "site_name", "value": "VaultDrive",
            "description": "", "updated_at": None,
        }]
        self.existing = {"site_name"}

    def execute(self, sql, params=None):
        self.calls.append((sql, params))
        self.last_sql = sql
        self.last_params = params

    def fetchall(self):
        return [dict(row) for row in self.rows]

    def fetchone(self):
        if "SELECT `key` FROM settings" in getattr(self, "last_sql", ""):
            key = self.last_params[0] if self.last_params else None
            return {"key": key} if key in self.existing else None
        return None


class Connection:
    def __init__(self):
        self.cur = Cursor()
        self.closed = False
        self.commits = 0

    def cursor(self):
        return self.cur

    def close(self):
        self.closed = True

    def commit(self):
        self.commits += 1


def admin_required(fn):
    def wrapper(*args, **kwargs):
        if not session.get("is_admin"):
            return jsonify({"error": "未登录，请先登录后台"}), 401
        return fn(*args, **kwargs)
    wrapper.__name__ = fn.__name__
    return wrapper


def mask_secret(value):
    text = str(value)
    return text[:6] + "…" + text[-4:]


class SettingsRepositoryAdminTests(unittest.TestCase):
    def test_list_all_closes_connection(self):
        db = Connection()
        items = SettingsRepository(lambda: db).list_all()
        self.assertEqual(items[0]["key"], "tmdb_api_key")
        self.assertTrue(db.closed)

    def test_upsert_many_commits_and_closes(self):
        db = Connection()
        updated = SettingsRepository(lambda: db).upsert_many(
            [("site_name", "New")], admin_pass="admin-secret")
        self.assertEqual(updated, 2)
        self.assertEqual(db.commits, 1)
        self.assertTrue(db.closed)
        self.assertTrue(any("UPDATE settings SET value=%s WHERE `key`=%s" in sql for sql, _ in db.cur.calls))


class SettingsAdminServiceTests(unittest.TestCase):
    def test_secret_values_are_masked_for_admin_listing(self):
        repository = Mock()
        repository.list_all.return_value = [{
            "key": "tmdb_api_key", "value": "secret-value-1234",
            "description": "", "updated_at": "now",
        }]
        service = SettingsService(repository, {}, mask_secret=mask_secret)
        payload = service.list_admin_settings()
        item = payload["items"][0]
        self.assertEqual(item["value"], "")
        self.assertTrue(item["has_value"])
        self.assertEqual(item["value_masked"], "secret…1234")

    def test_empty_secret_updates_are_skipped(self):
        repository = Mock()
        repository.upsert_many.return_value = 1
        service = SettingsService(repository, {})
        service.update_admin_settings({
            "settings": [
                {"key": "tmdb_api_key", "value": ""},
                {"key": "telegram_bot_username", "value": "@bot"},
            ]
        })
        repository.upsert_many.assert_called_once_with(
            [("telegram_bot_username", "bot")], admin_pass=None)


class SettingsRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.secret_key = "test"
        self.db = Connection()
        self.cleared = []
        service = SettingsService(
            SettingsRepository(lambda: self.db), {}, mask_secret=mask_secret)
        register_settings_routes(
            self.app,
            service=service,
            admin_required=admin_required,
            ensure_telegram_settings_keys=lambda: None,
            telegram_login_status=lambda: {"enabled": False, "bot_username": "vaultdrive_bot"},
            clear_api_memory_cache=lambda: self.cleared.append(True),
        )
        self.client = self.app.test_client()

    def test_admin_settings_require_login_and_mask_secrets(self):
        denied = self.client.get("/api/admin/settings")
        self.assertEqual(denied.status_code, 401)
        with self.client.session_transaction() as sess:
            sess["is_admin"] = True
        response = self.client.get("/api/admin/settings")
        payload = response.get_json()
        secret = [item for item in payload["items"] if item["key"] == "tmdb_api_key"][0]
        self.assertEqual(secret["value"], "")
        self.assertEqual(payload["telegram_login"]["bot_username"], "vaultdrive_bot")
        self.assertTrue(self.db.closed)

    def test_settings_update_clears_memory_cache(self):
        with self.client.session_transaction() as sess:
            sess["is_admin"] = True
        response = self.client.post("/api/admin/settings", json={"site_name": "NewName"})
        self.assertEqual(response.get_json()["ok"], True)
        self.assertGreaterEqual(response.get_json()["updated"], 1)
        self.assertEqual(self.cleared, [True])
        self.assertEqual(self.db.commits, 1)

    def test_endpoint_names_remain_stable(self):
        self.assertIn("api_admin_settings", self.app.view_functions)
        self.assertIn("api_admin_settings_update", self.app.view_functions)


if __name__ == "__main__":
    unittest.main()
