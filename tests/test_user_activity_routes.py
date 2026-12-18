import unittest
from datetime import datetime
from flask import Flask

from routes.user_activity import register_user_activity_routes
from repositories.search_history import SearchHistoryRepository
from services.user_activity_service import UserActivityService


class Cursor:
    def __init__(self, rows=None):
        self.rows = rows or []
        self.calls = []

    def execute(self, sql, params=None):
        self.calls.append((sql, params))

    def fetchall(self):
        return self.rows


class Database:
    def __init__(self, rows=None):
        self.cur = Cursor(rows)
        self.closed = False
        self.commits = 0

    def cursor(self):
        return self.cur

    def commit(self):
        self.commits += 1

    def close(self):
        self.closed = True


class CSRF:
    @staticmethod
    def exempt(fn):
        return fn


class UserActivityRouteTests(unittest.TestCase):
    def setUp(self):
        self.app = Flask(__name__)
        self.app.secret_key = "test"
        self.db = Database([{
            "keyword": "action", "cnt": 3,
            "last_at": datetime(2026, 12, 18, 10, 30),
        }])
        register_user_activity_routes(
            self.app, service=UserActivityService(SearchHistoryRepository(lambda: self.db)), csrf=CSRF()
        )
        self.client = self.app.test_client()

    def login(self, uid=17):
        with self.client.session_transaction() as sess:
            sess["user_id"] = uid

    def test_list_requires_login_and_scopes_by_user(self):
        response = self.client.get("/api/search_history")
        self.assertEqual(response.status_code, 401)
        self.login(17)
        response = self.client.get("/api/search_history")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()["items"][0]["last_at"], "2026-12-18 10:30:00")
        self.assertEqual(self.db.cur.calls[0][1], (17,))
        self.assertIn("LIMIT 30", self.db.cur.calls[0][0])
        self.assertTrue(self.db.closed)

    def test_add_preserves_legacy_anonymous_and_empty_behavior(self):
        anonymous = self.client.post("/api/search_history", json={"keyword": "x"})
        self.assertEqual(anonymous.status_code, 200)
        self.assertEqual(anonymous.get_json(), {"ok": False})
        self.login(21)
        empty = self.client.post("/api/search_history", json={"keyword": "  "})
        self.assertEqual(empty.get_json(), {"ok": False})
        self.db = Database()
        response = self.client.post("/api/search_history", json={"keyword": "  drama  "})
        self.assertEqual(response.get_json(), {"ok": True})
        self.assertEqual(self.db.cur.calls[0][1], (21, "drama"))
        self.assertEqual(self.db.commits, 1)
        self.assertTrue(self.db.closed)

    def test_clear_requires_login_and_deletes_only_current_user(self):
        denied = self.client.delete("/api/search_history")
        self.assertEqual(denied.status_code, 401)
        self.login(33)
        response = self.client.delete("/api/search_history")
        self.assertEqual(response.get_json(), {"ok": True})
        self.assertEqual(self.db.cur.calls[0][1], (33,))
        self.assertEqual(self.db.commits, 1)
        self.assertTrue(self.db.closed)


if __name__ == "__main__":
    unittest.main()
